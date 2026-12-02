"""Disposable stopped-world birth reservation.

Unlike the detached reservation journal, this path binds a real local
WorldStore head under the supervisor/world/engine locks. It retains a
blocking ownership seal. No native birth, funding, unseal or network API.
"""
from pathlib import Path
import hashlib
from . import shared_world_fence as fence, shared_offline_apply as offline
from . import shared_birth_reservation as birth, shared_identity as keys
from . import shared_eligibility as eligibility
from .shared_contract import identity
from .shared_transfer_plan import hash_snapshot
from .shared_transaction import canonical

TABLE = "shared_birth_fenced_v1"


def transcript(value, owner):
    # A detached journal proof must never be mistaken for a fenced head.
    return birth.transcript(value, owner).replace(
        b"NeonOcean-SHARED-BIRTH-RESERVE-V1\n",
        b"NeonOcean-SHARED-BIRTH-FENCED-V1\n", 1)


def verify(value, owner, proof, pins):
    pub = pins.get(owner)
    if (not isinstance(pub, bytes) or identity(pub) != owner
            or not isinstance(proof, str) or not birth.SIG.fullmatch(proof)
            or not keys.verify(pub, transcript(value, owner), bytes.fromhex(proof))):
        raise ValueError("shared birth fenced proof")


def stage(master, source, target, value, key, pins, repo, *, confirm, now=None):
    offline.require_confirmation(confirm)
    value = birth.checked(value)
    body = value["body"]
    owner = identity(keys.public_key(key))
    own, other = ((body["mother"], body["father"]) if body["mother"]["owner"] == owner
                  else (body["father"], body["mother"]))
    if own["owner"] != owner:
        raise ValueError("shared birth fence owner")
    for endpoint in (own, other):
        pub = pins.get(endpoint["owner"])
        if not isinstance(pub, bytes) or identity(pub) != endpoint["owner"]:
            raise ValueError("shared birth fence pin")
    # Canonical source is mother, target is father. These are candidate
    # snapshots, never authority to replace any local world.
    def run(store, scope):
        epoch = fence.maintenance_epoch(scope, owner)
        if epoch != own["epoch"]:
            raise ValueError("shared birth fence epoch")
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            current = store.load()
            if (not current or current["recovered"] is not False
                    or current["snapshotId"] != own["revision"]
                    or current["headSnapshotId"] != own["revision"]
                    or hash_snapshot(current["data"]) != own["headDigest"]):
                raise ValueError("shared birth fence head")
            raw, digest = store.db.execute("SELECT payload,digest FROM snapshots WHERE id=?",
                                           (own["revision"],)).fetchone()
            if hashlib.sha256(raw).hexdigest() != digest or digest != own["headDigest"]:
                raise ValueError("shared birth fence payload")
            fence.require_unreserved(store.db)
            local_mother = own == body["mother"]
            a, b = (current, target) if local_mother else (source, current)
            preview = eligibility.offspring_preview(a, b, body["mother"]["uuid"], body["father"]["uuid"], repo,
                source_owner=body["mother"]["owner"], target_owner=body["father"]["owner"],
                source_epoch=body["mother"]["epoch"], target_epoch=body["father"]["epoch"],
                request_id=body["requestId"], now=now)
            if not preview["candidate"] or preview["proposal"] != value:
                raise ValueError("shared birth fence plan mismatch")
            marker = {"version": 1, "kind": "shared_birth_fenced_v1", "owner": owner,
                      "id": body["requestId"], "head": own["revision"], "digest": own["headDigest"],
                      "proposalDigest": value["digest"], "epoch": epoch}
            path = Path(store.root) / fence.SEAL
            table_exists = store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone()
            if path.exists() or path.is_symlink():
                if offline.seal_read(store.root) != marker:
                    raise ValueError("shared birth fence seal conflict")
                if not table_exists:
                    raise ValueError("shared birth fenced row missing")
                rows = store.db.execute("SELECT request,proposal,proof FROM " + TABLE + " LIMIT 2").fetchall()
                if len(rows) != 1 or rows[0][:2] != (body["requestId"], canonical(value)):
                    raise ValueError("shared birth fenced row missing or conflicting")
                proof = rows[0][2]
                verify(value, owner, proof, pins)
            else:
                if table_exists and store.db.execute("SELECT 1 FROM " + TABLE + " LIMIT 1").fetchone():
                    raise ValueError("shared birth fence row without seal")
                # Seal before signing: any interruption keeps startup closed.
                offline.seal_create(store.root, marker)
                proof = keys.sign(key, transcript(value, owner)).hex()
                verify(value, owner, proof, pins)
                store.db.execute("CREATE TABLE IF NOT EXISTS " + TABLE +
                                 "(request TEXT PRIMARY KEY,proposal BLOB NOT NULL,proof TEXT NOT NULL)")
                store.db.execute("INSERT INTO " + TABLE + " VALUES(?,?,?)",
                                 (body["requestId"], canonical(value), proof))
        return {"requestId": body["requestId"], "proof": proof, "quarantined": True,
                "birthAllowed": False, "ecologyWrites": False, "resumeAllowed": False}
    return fence.with_stopped_active(master, run)
