"""Disposable stopped-world birth reservation.

Unlike the detached reservation journal, this path binds a real local
WorldStore head under the supervisor/world/engine locks. It retains a
blocking ownership seal. No native birth, funding, unseal or network API.
"""
from pathlib import Path
import hashlib
import json
from . import shared_world_fence as fence, shared_offline_apply as offline
from . import shared_birth_reservation as birth, shared_identity as keys
from . import shared_eligibility as eligibility
from .shared_contract import identity
from .shared_transfer_plan import hash_snapshot
from .shared_transaction import canonical

TABLE = fence.BIRTH_TABLE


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


def require_unarchived_child(store, value):
    # A pruned lineage is still a previously allocated identity. Check the
    # local durable archive across epochs on BOTH independently fenced peers,
    # before signing a reservation and again when consuming its evidence.
    child=value["body"]["childUUID"]
    if store.db.execute("SELECT 1 FROM lineage_archive WHERE uuid=? LIMIT 1",(child,)).fetchone():
        raise ValueError("shared birth archived offspring identity conflict")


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
            fence.require_no_apply(store.db)
            if fence.read(store.db) is not None:
                raise ValueError("shared maintenance reservation active")
            local_mother = own == body["mother"]
            a, b = (current, target) if local_mother else (source, current)
            preview = eligibility.offspring_preview(a, b, body["mother"]["uuid"], body["father"]["uuid"], repo,
                source_owner=body["mother"]["owner"], target_owner=body["father"]["owner"],
                source_epoch=body["mother"]["epoch"], target_epoch=body["father"]["epoch"],
                request_id=body["requestId"], now=now)
            if not preview["candidate"] or preview["proposal"] != value:
                raise ValueError("shared birth fence plan mismatch")
            require_unarchived_child(store,value)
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
                _evidence(store, scope, body["requestId"], key, pins)
            else:
                if table_exists or store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (fence.BIRTH_PEER_TABLE,)).fetchone():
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


def _evidence(store, scope, request, key, pins):
    from .shared_contract import hex64
    if not hex64(request):
        raise ValueError("shared birth fenced request")
    owner = identity(keys.public_key(key))
    fence.require_no_apply(store.db)
    if fence.read(store.db) is not None:
        raise ValueError("shared maintenance reservation active")
    seal = offline.seal_read(store.root)
    if not store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        raise ValueError("shared birth fenced row missing")
    rows = store.db.execute("SELECT request,proposal,proof FROM " + TABLE + " LIMIT 2").fetchall()
    if len(rows) != 1 or rows[0][0] != request:
        raise ValueError("shared birth fenced row missing or conflicting")
    value = birth.checked(json.loads(rows[0][1]))
    if canonical(value) != rows[0][1] or value["body"]["requestId"] != request:
        raise ValueError("shared birth fenced payload mismatch")
    body = value["body"]
    own, other = ((body["mother"], body["father"]) if body["mother"]["owner"] == owner
                  else (body["father"], body["mother"]))
    epoch = fence.maintenance_epoch(scope, owner)
    if own["owner"] != owner or own["epoch"] != epoch:
        raise ValueError("shared birth fenced epoch")
    expected = {"version":1,"kind":"shared_birth_fenced_v1","owner":owner,
                "id":request,"head":own["revision"],"digest":own["headDigest"],
                "proposalDigest":value["digest"],"epoch":epoch}
    if seal != expected:
        raise ValueError("shared birth fence seal conflict")
    current = store.load()
    if (not current or current["recovered"] is not False
            or current["snapshotId"] != own["revision"] or current["headSnapshotId"] != own["revision"]
            or hash_snapshot(current["data"]) != own["headDigest"]):
        raise ValueError("shared birth fence head")
    raw, digest = store.db.execute("SELECT payload,digest FROM snapshots WHERE id=?", (own["revision"],)).fetchone()
    if hashlib.sha256(raw).hexdigest() != digest or digest != own["headDigest"]:
        raise ValueError("shared birth fence payload")
    require_unarchived_child(store,value)
    verify(value, owner, rows[0][2], pins)
    # Separate table preserves compatibility with already-staged B25 rows.
    table = fence.BIRTH_PEER_TABLE
    remote = None
    if store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
        receipts = store.db.execute("SELECT request,proof FROM " + table + " LIMIT 2").fetchall()
        if len(receipts) != 1 or receipts[0][0] != request:
            raise ValueError("shared birth peer evidence mismatch")
        remote = receipts[0][1]
        verify(value, other["owner"], remote, pins)
    return value, owner, other["owner"], rows[0][2], remote


def _status(value, local, remote):
    return {"requestId":value["body"]["requestId"],"proposalDigest":value["digest"],
            "state":"dual_fenced" if remote is not None else "local_fenced",
            "proof":local,"peerProof":remote,"quarantined":True,
            "birthAllowed":False,"ecologyWrites":False,"resumeAllowed":False}


def inspect(master, request, key, pins, *, confirm):
    """Read durable evidence even after snapshot freshness expires."""
    offline.require_confirmation(confirm)
    def run(store, scope):
        value, _, _, local, remote = _evidence(store, scope, request, key, pins)
        return _status(value, local, remote)
    return fence.with_stopped_active(master, run)


def acknowledge(master, request, key, pins, peer_proof, *, confirm):
    """Persist the peer's independently fenced receipt, never execute birth."""
    offline.require_confirmation(confirm)
    def run(store, scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            value, _, peer, local, remote = _evidence(store, scope, request, key, pins)
            verify(value, peer, peer_proof, pins)
            if remote is not None:
                if remote != peer_proof:
                    raise ValueError("shared birth peer receipt conflict")
            else:
                store.db.execute("CREATE TABLE shared_birth_fenced_peer_v1(request TEXT PRIMARY KEY,proof TEXT NOT NULL)")
                store.db.execute("INSERT INTO shared_birth_fenced_peer_v1 VALUES(?,?)",(request,peer_proof))
            return _status(value, local, peer_proof)
    return fence.with_stopped_active(master, run)
