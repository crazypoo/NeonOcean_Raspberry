"""Offline signed birth reservation evidence. No native resource or world writes.

Each owner retains a local reservation before exchanging its receipt.
There is deliberately no release, commit, timeout, or birth executor.
The supplied head must eventually come from a fenced native authority.
"""
import json
import os
import re
import sqlite3
import stat
from . import shared_birth_identity as birth, shared_identity as keys
from .shared_contract import identity

MAX_PENDING = 32
SIG = re.compile(r"[0-9a-f]{128}\Z")


def checked(value):
    if not isinstance(value, dict) or set(value) != {"body", "digest", "birthAllowed", "ecologyWrites"}:
        raise ValueError("shared birth proposal envelope")
    body = value["body"]
    if not isinstance(body, dict):
        raise ValueError("shared birth proposal body")
    expected = birth.proposal(body.get("requestId"), body.get("mother"), body.get("father"))
    if birth.canonical(value) != birth.canonical(expected):
        raise ValueError("shared birth proposal mismatch")
    return expected


def transcript(value, owner):
    value = checked(value)
    if owner not in (value["body"]["mother"]["owner"], value["body"]["father"]["owner"]):
        raise ValueError("shared birth reservation owner")
    return b"NeonOcean-SHARED-BIRTH-RESERVE-V1\n" + owner.encode("ascii") + b"\n" + value["digest"].encode("ascii")


def verify(value, owner, signature, pins):
    pub = pins.get(owner)
    if (not isinstance(signature, str) or not SIG.fullmatch(signature)
            or not isinstance(pub, bytes) or len(pub) != 32 or identity(pub) != owner
            or not keys.verify(pub, transcript(value, owner), bytes.fromhex(signature))):
        raise ValueError("shared birth reservation proof")


class Reservations:
    def __init__(self, root, key, pins):
        self.root = keys.private_dir(root)
        self.key = key
        self.local = identity(keys.public_key(key))
        self.pins = dict(pins)
        if len(self.pins) > 5 or self.pins.get(self.local) != keys.public_key(key):
            raise ValueError("shared birth local trust")
        path = self.root / "shared-birth-reservations-v1.sqlite3"
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_nlink != 1:
                raise ValueError("shared birth reservation path")
        finally:
            os.close(fd)
        self.db = sqlite3.connect(path, timeout=2, isolation_level=None)
        try:
            if self.db.execute("PRAGMA journal_mode=DELETE").fetchone()[0].lower() != "delete":
                raise ValueError("shared birth reservation durability")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("""CREATE TABLE IF NOT EXISTS reservations(
                request TEXT PRIMARY KEY, body BLOB NOT NULL, local_proof TEXT NOT NULL, remote_proof TEXT)""")
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def _roles(self, value):
        body = value["body"]
        if body["mother"]["owner"] == self.local:
            return body["mother"], body["father"]
        if body["father"]["owner"] == self.local:
            return body["father"], body["mother"]
        raise ValueError("shared birth foreign reservation")

    def _audit(self):
        rows = self.db.execute("SELECT request,body,local_proof,remote_proof FROM reservations LIMIT ?", (MAX_PENDING + 1,)).fetchall()
        if len(rows) > MAX_PENDING:
            raise ValueError("shared birth reservation capacity")
        result = {}
        subjects = set()
        for request, raw, local_proof, remote_proof in rows:
            value = checked(json.loads(raw))
            own, other = self._roles(value)
            if request != value["body"]["requestId"] or raw != birth.canonical(value):
                raise ValueError("shared birth persisted proposal")
            verify(value, self.local, local_proof, self.pins)
            if remote_proof is not None:
                verify(value, other["owner"], remote_proof, self.pins)
            ids = {own["uuid"], other["uuid"], value["body"]["childUUID"]}
            if len(ids) != 3 or subjects & ids:
                raise ValueError("shared birth duplicate reservation")
            subjects.update(ids)
            result[request] = (value, local_proof, remote_proof)
        return result, subjects

    def reserve(self, value, *, local_head):
        value = checked(value)
        own, other = self._roles(value)
        if birth.parent(local_head) != own:
            raise ValueError("shared birth local head mismatch")
        if other["owner"] not in self.pins:
            raise ValueError("shared birth unpinned peer")
        request = value["body"]["requestId"]
        self.db.execute("BEGIN IMMEDIATE")
        try:
            rows, subjects = self._audit()
            if request in rows:
                previous, proof, _ = rows[request]
                if previous != value:
                    raise ValueError("shared birth request conflict")
            else:
                ids = {own["uuid"], other["uuid"], value["body"]["childUUID"]}
                if len(rows) >= MAX_PENDING or len(ids) != 3 or subjects & ids:
                    raise ValueError("shared birth subject reserved")
                proof = keys.sign(self.key, transcript(value, self.local)).hex()
                verify(value, self.local, proof, self.pins)
                self.db.execute("INSERT INTO reservations VALUES(?,?,?,NULL)",
                                (request, birth.canonical(value), proof))
            self.db.commit()
            return proof
        except BaseException:
            self.db.rollback()
            raise

    def acknowledge(self, value, remote_proof):
        value = checked(value)
        _, other = self._roles(value)
        verify(value, other["owner"], remote_proof, self.pins)
        request = value["body"]["requestId"]
        self.db.execute("BEGIN IMMEDIATE")
        try:
            rows, _ = self._audit()
            if request not in rows or rows[request][0] != value:
                raise ValueError("shared birth unknown reservation")
            previous = rows[request][2]
            if previous is not None and previous != remote_proof:
                raise ValueError("shared birth receipt conflict")
            if previous is None:
                self.db.execute("UPDATE reservations SET remote_proof=? WHERE request=?", (remote_proof, request))
            self.db.commit()
            return {"state": "dual_reserved", "birthAllowed": False, "ecologyWrites": False}
        except BaseException:
            self.db.rollback()
            raise

    def status(self):
        rows, _ = self._audit()
        return [{"requestId": request, "state": "dual_reserved" if row[2] is not None else "local_reserved",
                 "birthAllowed": False, "ecologyWrites": False} for request, row in sorted(rows.items())]
