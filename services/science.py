"""Local, licence-aware science evidence and candidate store.

Science is deliberately a sidecar authority.  It may retain source metadata,
evidence and reviewed candidates, but it cannot mutate a world snapshot or
install a species.  A later NeonPack/SciencePack activation transaction must
consume an explicitly reviewed candidate.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Mapping

from .neonpack import canonical

SCHEMA_VERSION = 1
DB_NAME = "science.sqlite3"
MAX_SOURCE_ID = 64
MAX_SPECIES_ID = 48
MAX_TEXT = 4096
MAX_METADATA = 8192
MAX_PAYLOAD = 16384
MAX_EVIDENCE = 4096
MAX_CANDIDATES = 1024
MAX_REQUESTS = 4096

ALLOWED_LICENSES = frozenset(("CC0-1.0", "CC-BY-4.0", "Public-Domain"))
ACCESS_MODES = frozenset(("query_only", "cache_redistribute"))
EVIDENCE_KINDS = frozenset(
    (
        "taxonomy",
        "distribution",
        "environment",
        "life_history",
        "physiology",
        "diet",
        "behavior",
        "education",
    )
)
DECISIONS = frozenset(("approved", "rejected"))
ID_RE = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
SPECIES_RE = re.compile(r"[a-z][a-z0-9_]{0,47}\Z")
HEX64_RE = re.compile(r"[0-9a-f]{64}\Z")


def _text(value: Any, label: str, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or not value or len(value) > limit:
        raise ValueError("science " + label)
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in value):
        raise ValueError("science " + label)
    return value


def _source_id(value: Any) -> str:
    if not isinstance(value, str) or not ID_RE.fullmatch(value) or len(value) > MAX_SOURCE_ID:
        raise ValueError("science source id")
    return value


def _species_id(value: Any) -> str:
    if not isinstance(value, str) or not SPECIES_RE.fullmatch(value):
        raise ValueError("science species id")
    return value


def _request_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("science request id")
    try:
        parsed = str(uuid.UUID(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("science request id") from exc
    if parsed != value.lower():
        raise ValueError("science request id")
    return parsed


def _license(value: Any) -> str:
    if value not in ALLOWED_LICENSES:
        raise ValueError("science licence")
    return value


def _url(value: Any) -> str:
    if not isinstance(value, str) or not value.startswith("https://") or len(value) > 512:
        raise ValueError("science source url")
    if any(ord(ch) < 33 or ch in "\"<>" for ch in value):
        raise ValueError("science source url")
    return value


def _digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _json(value: Any, label: str, limit: int) -> str:
    try:
        raw = canonical(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("science " + label) from exc
    if len(raw) > limit:
        raise ValueError("science " + label)
    return raw.decode("utf-8")


def _metadata(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("science metadata")
    _json(value, "metadata", MAX_METADATA)
    return value


def _confidence(value: Any) -> float:
    if type(value) not in (int, float) or not 0.0 <= float(value) <= 1.0:
        raise ValueError("science confidence")
    return float(value)


class Science:
    """SQLite-backed science sidecar with request/revision idempotency."""

    def __init__(self, root: str | Path, clock=time.time):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / DB_NAME
        self.clock = clock

    def _db(self, create: bool = True) -> sqlite3.Connection | None:
        if self.path.is_symlink():
            raise ValueError("science database")
        if not create and not self.path.exists():
            return None
        if create:
            db = sqlite3.connect(self.path)
        else:
            db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        from .sqlite_budget import configure
        configure(db, readonly=not create)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=2000")
        if not create:
            return db
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS science_meta(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS science_sources(
                source_id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                license TEXT NOT NULL,
                access_mode TEXT NOT NULL,
                version TEXT NOT NULL,
                withdrawn INTEGER NOT NULL CHECK(withdrawn IN (0,1)),
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS science_evidence(
                evidence_id TEXT PRIMARY KEY,
                source_id TEXT NOT NULL REFERENCES science_sources(source_id),
                species_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                statement TEXT NOT NULL,
                confidence REAL NOT NULL,
                metadata TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS science_candidates(
                candidate_id TEXT PRIMARY KEY,
                species_id TEXT NOT NULL,
                evidence_ids TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
                decision_reason TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS science_requests(
                request_id TEXT PRIMARY KEY,
                digest TEXT NOT NULL,
                response TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS science_evidence_species ON science_evidence(species_id, kind);
            CREATE INDEX IF NOT EXISTS science_candidates_species ON science_candidates(species_id, status);
            """
        )
        if db.execute("SELECT 1 FROM science_meta WHERE key='schemaVersion'").fetchone() is None:
            db.execute("INSERT INTO science_meta(key,value) VALUES('schemaVersion',?)", (str(SCHEMA_VERSION),))
            db.execute("INSERT INTO science_meta(key,value) VALUES('revision','0')")
            db.commit()
        return db

    @staticmethod
    def _revision(db: sqlite3.Connection) -> int:
        row = db.execute("SELECT value FROM science_meta WHERE key='revision'").fetchone()
        if row is None:
            raise ValueError("science revision")
        value = int(row[0])
        if not 0 <= value < 2_147_483_647:
            raise ValueError("science revision")
        return value

    @staticmethod
    def _set_revision(db: sqlite3.Connection, value: int) -> None:
        db.execute("UPDATE science_meta SET value=? WHERE key='revision'", (str(value),))

    @staticmethod
    def _owner(owner: Any) -> str:
        if not isinstance(owner, str) or not owner or len(owner) > 128:
            raise ValueError("science owner required")
        return owner

    def status(self) -> dict[str, Any]:
        from .science_pack import SciencePackRegistry
        from .science_auto import ScienceAuto
        pack_status = SciencePackRegistry(self.root).status()
        auto_status = ScienceAuto(self.root).status()
        db = self._db(create=False)
        if db is None:
            return {
                "version": SCHEMA_VERSION, "available": True, "revision": 0,
                "sources": 0, "activeSources": 0, "evidence": 0,
                "candidates": 0, "pendingCandidates": 0, "approvedCandidates": 0,
                "sciencePack": pack_status,
                "scienceAuto": auto_status,
                "ecologyWrites": False, "networkFetch": bool(auto_status.get("networkFetch")),
            }
        try:
            revision = self._revision(db)
            sources = int(db.execute("SELECT COUNT(*) FROM science_sources").fetchone()[0])
            active_sources = int(db.execute("SELECT COUNT(*) FROM science_sources WHERE withdrawn=0").fetchone()[0])
            evidence = int(db.execute("SELECT COUNT(*) FROM science_evidence").fetchone()[0])
            candidates = int(db.execute("SELECT COUNT(*) FROM science_candidates").fetchone()[0])
            pending = int(db.execute("SELECT COUNT(*) FROM science_candidates WHERE status='pending'").fetchone()[0])
            approved = int(db.execute("SELECT COUNT(*) FROM science_candidates WHERE status='approved'").fetchone()[0])
            return {
                "version": SCHEMA_VERSION,
                "available": True,
                "revision": revision,
                "sources": sources,
                "activeSources": active_sources,
                "evidence": evidence,
                "candidates": candidates,
                "pendingCandidates": pending,
                "approvedCandidates": approved,
                "sciencePack": pack_status,
                "scienceAuto": auto_status,
                "ecologyWrites": False,
                "networkFetch": bool(auto_status.get("networkFetch")),
            }
        finally:
            db.close()

    def _request(self, db: sqlite3.Connection, request_id: str, digest: str) -> dict[str, Any] | None:
        row = db.execute("SELECT digest,response FROM science_requests WHERE request_id=?", (request_id,)).fetchone()
        if row is None:
            return None
        if row[0] != digest:
            raise ValueError("science request conflict")
        return json.loads(row[1])

    def _finish(self, db: sqlite3.Connection, request_id: str, digest: str, result: dict[str, Any]) -> dict[str, Any]:
        db.execute(
            "INSERT INTO science_requests(request_id,digest,response,created_at) VALUES(?,?,?,?)",
            (request_id, digest, _json(result, "response", MAX_METADATA), float(self.clock())),
        )
        db.execute(
            "DELETE FROM science_requests WHERE request_id NOT IN (SELECT request_id FROM science_requests ORDER BY created_at DESC LIMIT ?)",
            (MAX_REQUESTS,),
        )
        return result

    def _mutate(self, command: Mapping[str, Any], owner: Any, action) -> dict[str, Any]:
        self._owner(owner)
        request_id = _request_id(command.get("requestId"))
        revision = command.get("revision")
        if type(revision) is not int or revision < 0:
            raise ValueError("science revision")
        digest = _digest({k: command[k] for k in sorted(command) if k != "revision"})
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")
            replay = self._request(db, request_id, digest)
            if replay is not None:
                db.commit()
                return replay
            current = self._revision(db)
            if revision != current:
                raise ValueError("science revision conflict")
            result = action(db, command)
            next_revision = current + 1
            self._set_revision(db, next_revision)
            result = {**result, "version": SCHEMA_VERSION, "revision": next_revision, "ecologyWrites": False}
            self._finish(db, request_id, digest, result)
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _source_row(self, db: sqlite3.Connection, source_id: str) -> sqlite3.Row:
        row = db.execute("SELECT * FROM science_sources WHERE source_id=?", (source_id,)).fetchone()
        if row is None or row["withdrawn"]:
            raise ValueError("science source unavailable")
        return row

    def _register_source(self, db: sqlite3.Connection, command: Mapping[str, Any]) -> dict[str, Any]:
        fields = {"op", "sourceId", "url", "license", "accessMode", "version", "requestId", "revision"}
        if set(command) != fields or command["op"] != "science_source_register":
            raise ValueError("science source fields")
        source_id = _source_id(command["sourceId"])
        url = _url(command["url"])
        license_name = _license(command["license"])
        access = command["accessMode"]
        if access not in ACCESS_MODES:
            raise ValueError("science access mode")
        version = _text(command["version"], "source version", 64)
        now = float(self.clock())
        existing = db.execute("SELECT * FROM science_sources WHERE source_id=?", (source_id,)).fetchone()
        if existing is not None and (existing["url"], existing["license"], existing["access_mode"]) != (url, license_name, access):
            raise ValueError("science source identity conflict")
        db.execute(
            "INSERT INTO science_sources(source_id,url,license,access_mode,version,withdrawn,created_at,updated_at) VALUES(?,?,?,?,?,0,?,?) "
            "ON CONFLICT(source_id) DO UPDATE SET version=excluded.version,withdrawn=0,updated_at=excluded.updated_at",
            (source_id, url, license_name, access, version, now, now),
        )
        return {"op": "science_source_register", "sourceId": source_id, "license": license_name, "accessMode": access}

    def _revoke_source(self, db: sqlite3.Connection, command: Mapping[str, Any]) -> dict[str, Any]:
        fields = {"op", "sourceId", "reason", "requestId", "revision"}
        if set(command) != fields or command["op"] != "science_source_revoke":
            raise ValueError("science source revoke fields")
        source_id = _source_id(command["sourceId"])
        _text(command["reason"], "withdrawal reason", 512)
        if db.execute("SELECT 1 FROM science_sources WHERE source_id=?", (source_id,)).fetchone() is None:
            raise ValueError("science source unavailable")
        db.execute("UPDATE science_sources SET withdrawn=1,updated_at=? WHERE source_id=?", (float(self.clock()), source_id))
        return {"op": "science_source_revoke", "sourceId": source_id, "withdrawn": True}

    def _stage_evidence(self, db: sqlite3.Connection, command: Mapping[str, Any]) -> dict[str, Any]:
        fields = {"op", "sourceId", "speciesId", "kind", "statement", "confidence", "metadata", "requestId", "revision"}
        if set(command) != fields or command["op"] != "science_evidence_stage":
            raise ValueError("science evidence fields")
        source_id = _source_id(command["sourceId"])
        self._source_row(db, source_id)
        species_id = _species_id(command["speciesId"])
        kind = command["kind"]
        if kind not in EVIDENCE_KINDS:
            raise ValueError("science evidence kind")
        statement = _text(command["statement"], "statement")
        confidence = _confidence(command["confidence"])
        metadata = _metadata(command["metadata"])
        evidence_id = _digest({"sourceId": source_id, "speciesId": species_id, "kind": kind, "statement": statement, "metadata": metadata})
        db.execute(
            "INSERT OR IGNORE INTO science_evidence(evidence_id,source_id,species_id,kind,statement,confidence,metadata,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (evidence_id, source_id, species_id, kind, statement, confidence, _json(metadata, "metadata", MAX_METADATA), float(self.clock())),
        )
        return {"op": "science_evidence_stage", "evidenceId": evidence_id, "speciesId": species_id}

    def _stage_candidate(self, db: sqlite3.Connection, command: Mapping[str, Any]) -> dict[str, Any]:
        fields = {"op", "candidateId", "speciesId", "evidenceIds", "payload", "requestId", "revision"}
        if set(command) != fields or command["op"] != "science_candidate_stage":
            raise ValueError("science candidate fields")
        candidate_id = _request_id(command["candidateId"])
        species_id = _species_id(command["speciesId"])
        evidence_ids = command["evidenceIds"]
        if not isinstance(evidence_ids, list) or not 1 <= len(evidence_ids) <= 32 or any(not isinstance(x, str) or not HEX64_RE.fullmatch(x) for x in evidence_ids) or len(set(evidence_ids)) != len(evidence_ids):
            raise ValueError("science evidence ids")
        payload = command["payload"]
        if not isinstance(payload, dict) or payload.get("ecologyWrites", False) is True:
            raise ValueError("science candidate payload")
        _json(payload, "candidate payload", MAX_PAYLOAD)
        for evidence_id in evidence_ids:
            row = db.execute("SELECT species_id FROM science_evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
            if row is None or row[0] != species_id:
                raise ValueError("science evidence unavailable")
        if db.execute("SELECT COUNT(*) FROM science_candidates").fetchone()[0] >= MAX_CANDIDATES:
            raise ValueError("science candidate capacity")
        now = float(self.clock())
        db.execute(
            "INSERT INTO science_candidates(candidate_id,species_id,evidence_ids,payload,status,decision_reason,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (candidate_id, species_id, _json(evidence_ids, "evidence ids", MAX_METADATA), _json(payload, "candidate payload", MAX_PAYLOAD), "pending", None, now, now),
        )
        return {"op": "science_candidate_stage", "candidateId": candidate_id, "speciesId": species_id, "status": "pending"}

    def _review_candidate(self, db: sqlite3.Connection, command: Mapping[str, Any]) -> dict[str, Any]:
        fields = {"op", "candidateId", "decision", "reason", "requestId", "revision"}
        if set(command) != fields or command["op"] != "science_candidate_review":
            raise ValueError("science review fields")
        candidate_id = _request_id(command["candidateId"])
        decision = command["decision"]
        if decision not in DECISIONS:
            raise ValueError("science review decision")
        reason = _text(command["reason"], "review reason", 512)
        row = db.execute("SELECT status FROM science_candidates WHERE candidate_id=?", (candidate_id,)).fetchone()
        if row is None:
            raise ValueError("science candidate unavailable")
        if row[0] != "pending":
            raise ValueError("science candidate already reviewed")
        db.execute("UPDATE science_candidates SET status=?,decision_reason=?,updated_at=? WHERE candidate_id=?", (decision, reason, float(self.clock()), candidate_id))
        return {"op": "science_candidate_review", "candidateId": candidate_id, "status": decision}

    def command(self, command: Mapping[str, Any], owner: Any = None) -> dict[str, Any]:
        if not isinstance(command, Mapping):
            raise ValueError("science command")
        op = command.get("op")
        if op == "science_status":
            if set(command) != {"op"}:
                raise ValueError("science status fields")
            return self.status()
        if op == "science_knowledge":
            allowed = {"op", "speciesId", "kind", "limit"}
            if not isinstance(command, Mapping) or not set(command) <= allowed or "op" not in command:
                raise ValueError("science knowledge query fields")
            species_id = _species_id(command["speciesId"]) if "speciesId" in command else None
            kind = command.get("kind")
            if kind is not None and kind not in EVIDENCE_KINDS:
                raise ValueError("science knowledge kind")
            limit = command.get("limit", 128)
            from .science_pack import SciencePackRegistry
            return SciencePackRegistry(self.root).knowledge(species_id=species_id, kind=kind, limit=limit)
        if op == "science_sources":
            if set(command) != {"op"}:
                raise ValueError("science source query fields")
            db = self._db(create=False)
            if db is None:
                return {"version": SCHEMA_VERSION, "sources": [], "ecologyWrites": False}
            try:
                rows = db.execute("SELECT source_id,url,license,access_mode,version,withdrawn,updated_at FROM science_sources ORDER BY source_id").fetchall()
                return {"version": SCHEMA_VERSION, "sources": [dict(row) for row in rows], "ecologyWrites": False}
            finally:
                db.close()
        if op in ("science_evidence", "science_candidates"):
            allowed = {"op", "speciesId", "status"}
            if set(command) - allowed or not isinstance(command.get("speciesId", ""), str):
                raise ValueError("science query fields")
            species = command.get("speciesId")
            if species:
                _species_id(species)
            status = command.get("status")
            db = self._db(create=False)
            if db is None:
                return {"version": SCHEMA_VERSION, ("evidence" if op == "science_evidence" else "candidates"): [], "ecologyWrites": False}
            try:
                if op == "science_evidence":
                    clauses, args = [], []
                    if species:
                        clauses.append("species_id=?"); args.append(species)
                    where = " WHERE " + " AND ".join(clauses) if clauses else ""
                    rows = db.execute("SELECT evidence_id,source_id,species_id,kind,statement,confidence,metadata,created_at FROM science_evidence" + where + " ORDER BY created_at DESC LIMIT 256", args).fetchall()
                    values = []
                    for row in rows:
                        value = dict(row); value["metadata"] = json.loads(value["metadata"]); values.append(value)
                    return {"version": SCHEMA_VERSION, "evidence": values, "ecologyWrites": False}
                if status is not None and status not in ("pending", "approved", "rejected"):
                    raise ValueError("science candidate status")
                clauses, args = [], []
                if species:
                    clauses.append("species_id=?"); args.append(species)
                if status:
                    clauses.append("status=?"); args.append(status)
                where = " WHERE " + " AND ".join(clauses) if clauses else ""
                rows = db.execute("SELECT candidate_id,species_id,evidence_ids,payload,status,decision_reason,created_at,updated_at FROM science_candidates" + where + " ORDER BY updated_at DESC LIMIT 256", args).fetchall()
                values = []
                for row in rows:
                    value = dict(row); value["evidenceIds"] = json.loads(value.pop("evidence_ids")); value["payload"] = json.loads(value["payload"]); values.append(value)
                return {"version": SCHEMA_VERSION, "candidates": values, "ecologyWrites": False}
            finally:
                db.close()
        actions = {
            "science_source_register": self._register_source,
            "science_source_revoke": self._revoke_source,
            "science_evidence_stage": self._stage_evidence,
            "science_candidate_stage": self._stage_candidate,
            "science_candidate_review": self._review_candidate,
        }
        action = actions.get(op)
        if action is None:
            raise ValueError("science operation")
        return self._mutate(command, owner, action)

