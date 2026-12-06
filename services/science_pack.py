"""Signed SciencePack validation and generation.

SciencePack is separate from NeonPack: it carries citation-backed knowledge
only and can never directly install a creature or alter a world snapshot.
"""

from __future__ import annotations

import hashlib
import fcntl
import io
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Mapping

from .neonpack import atomic_json, canonical, strict_json, verify_signature, version

SCHEMA_VERSION = 1
MAX_PACK = 512 * 1024
MAX_JSON = 256 * 1024
MAX_ENTRIES = 512
MAX_RETAINED = 4
LICENSES = frozenset(("CC0-1.0", "CC-BY-4.0", "Public-Domain"))
KINDS = frozenset(("taxonomy", "distribution", "environment", "life_history", "physiology", "diet", "behavior", "education"))
SPECIES_ID_RE = re.compile(r"[a-z][a-z0-9_]{0,47}\Z")


class SciencePackError(ValueError):
    pass


def require(value: bool, message: str) -> None:
    if not value:
        raise SciencePackError(message)


def _text(value: Any, label: str, limit: int = 4096) -> str:
    require(isinstance(value, str) and 0 < len(value) <= limit and value == value.strip(), label)
    require(all(ord(ch) >= 32 or ch in "\n\t" for ch in value), label)
    return value


def validate_knowledge(value: Any) -> dict[str, Any]:
    require(isinstance(value, dict) and set(value) == {"schemaVersion", "entries"} and value["schemaVersion"] == SCHEMA_VERSION, "knowledge envelope")
    entries = value["entries"]
    require(isinstance(entries, list) and len(entries) <= MAX_ENTRIES, "knowledge entries")
    seen = set()
    for row in entries:
        require(isinstance(row, dict) and set(row) == {"id", "speciesId", "kind", "summary", "sources", "license", "approximation"}, "knowledge row")
        ident = _text(row["id"], "knowledge id", 128)
        require(ident not in seen, "knowledge duplicate")
        seen.add(ident)
        species_id = _text(row["speciesId"], "knowledge species", 48)
        require(SPECIES_ID_RE.fullmatch(species_id) is not None, "knowledge species")
        require(row["kind"] in KINDS, "knowledge kind")
        _text(row["summary"], "knowledge summary", 2048)
        sources = row["sources"]
        require(isinstance(sources, list) and 1 <= len(sources) <= 16 and all(isinstance(x, str) and x.startswith("https://") and len(x) <= 512 for x in sources), "knowledge sources")
        require(row["license"] in LICENSES, "knowledge license")
        require(type(row["approximation"]) is bool, "knowledge approximation")
    return value


def _safe_zip_entry(info: zipfile.ZipInfo) -> None:
    mode = (info.external_attr >> 16) & 0o170000
    require(not info.is_dir() and mode in (0, 0o100000), "unsafe SciencePack entry")
    require(not (info.flag_bits & 1) and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED), "unsafe SciencePack compression")
    require(0 < info.file_size <= MAX_JSON, "SciencePack entry size")


def verify_pack(path: str | Path, public_key: str | Path, *, active_version: str | None = None) -> dict[str, Any]:
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= MAX_PACK, "SciencePack size")
    raw_archive = path.read_bytes()
    digest = hashlib.sha256(raw_archive).hexdigest()
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw_archive))
    except (OSError, zipfile.BadZipFile) as exc:
        raise SciencePackError("SciencePack archive") from exc
    with archive:
        infos = archive.infolist()
        require(len(infos) == 3 and {info.filename for info in infos} == {"manifest.json", "knowledge.json", "signature.bin"}, "SciencePack entries")
        for info in infos:
            _safe_zip_entry(info)
        manifest_raw = archive.read("manifest.json")
        knowledge_raw = archive.read("knowledge.json")
        signature = archive.read("signature.bin")
    require(len(manifest_raw) <= MAX_JSON and len(knowledge_raw) <= MAX_JSON and len(signature) == 64, "SciencePack payload")
    try:
        signer = verify_signature(manifest_raw, signature, public_key)
        manifest = strict_json(manifest_raw)
        knowledge = strict_json(knowledge_raw)
    except (ValueError, SciencePackError) as exc:
        raise SciencePackError(str(exc)) from exc
    require(isinstance(manifest, dict) and set(manifest) == {"schemaVersion", "packageType", "packageVersion", "minEngineVersion", "dependencies", "files", "knowledgeVersion"}, "SciencePack manifest")
    require(manifest["schemaVersion"] == SCHEMA_VERSION and manifest["packageType"] == "science", "SciencePack type")
    package_version = version(manifest["packageVersion"])
    require(version(manifest["minEngineVersion"]) <= (2, 0, 0), "SciencePack engine")
    if active_version is not None:
        require(version(active_version) <= package_version, "SciencePack rollback")
    require(manifest["knowledgeVersion"] == manifest["packageVersion"], "SciencePack knowledge version")
    deps = manifest["dependencies"]
    require(isinstance(deps, dict) and len(deps) <= 32 and all(isinstance(key, str) and isinstance(value, str) for key, value in deps.items()), "SciencePack dependencies")
    require(manifest["files"] == {"knowledge.json": hashlib.sha256(knowledge_raw).hexdigest()}, "SciencePack knowledge digest")
    knowledge = validate_knowledge(knowledge)
    return {"version": SCHEMA_VERSION, "packageType": "science", "packageVersion": manifest["packageVersion"], "knowledgeVersion": manifest["knowledgeVersion"], "entryCount": len(knowledge["entries"]), "sha256": digest, "signerFingerprint": signer, "dependencies": deps, "ecologyWrites": False}


def create_pack(path: str | Path, knowledge: Mapping[str, Any], package_version: str, min_engine_version: str, private_key: str | Path) -> dict[str, Any]:
    path = Path(path)
    require(not path.exists() and not path.is_symlink(), "SciencePack destination")
    version(package_version)
    require(version(min_engine_version) <= (2, 0, 0), "SciencePack engine")
    knowledge = validate_knowledge(dict(knowledge))
    knowledge_raw = canonical(knowledge)
    manifest = {"schemaVersion": SCHEMA_VERSION, "packageType": "science", "packageVersion": package_version, "minEngineVersion": min_engine_version, "dependencies": {}, "files": {"knowledge.json": hashlib.sha256(knowledge_raw).hexdigest()}, "knowledgeVersion": package_version}
    manifest_raw = canonical(manifest)
    with tempfile.TemporaryDirectory(prefix="neonocean-science-pack-") as tmp:
        message = Path(tmp) / "manifest.json"
        signature = Path(tmp) / "signature.bin"
        message.write_bytes(manifest_raw)
        result = subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(private_key), "-rawin", "-in", str(message), "-out", str(signature)], capture_output=True, timeout=10, check=False)
        require(result.returncode == 0 and signature.is_file(), "SciencePack signing")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temporary = tempfile.mkstemp(prefix=".science-pack-", suffix=".pending", dir=path.parent)
        os.close(fd)
        temporary_path = Path(temporary)
        try:
            with zipfile.ZipFile(temporary_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("manifest.json", manifest_raw)
                archive.writestr("knowledge.json", knowledge_raw)
                archive.writestr("signature.bin", signature.read_bytes())
            with temporary_path.open("rb") as archive_file:
                os.fsync(archive_file.fileno())
            os.replace(temporary_path, path)
            directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()
    return {"version": SCHEMA_VERSION, "packageType": "science", "packageVersion": package_version, "entryCount": len(knowledge["entries"]), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "ecologyWrites": False}


def _owner(owner: Any) -> None:
    require(isinstance(owner, str) and 0 < len(owner) <= 128 and owner == owner.strip(), "SciencePack owner")


def _record(value: Any) -> dict[str, Any]:
    require(isinstance(value, dict) and set(value) == {"packageVersion", "knowledgeVersion", "entryCount", "sha256", "signerFingerprint", "path", "installedAt"}, "SciencePack registry record")
    version(value["packageVersion"])
    require(value["knowledgeVersion"] == value["packageVersion"], "SciencePack registry knowledge version")
    require(type(value["entryCount"]) is int and 0 <= value["entryCount"] <= MAX_ENTRIES, "SciencePack registry entries")
    for key in ("sha256", "signerFingerprint"):
        require(isinstance(value[key], str) and len(value[key]) == 64 and all(ch in "0123456789abcdef" for ch in value[key]), "SciencePack registry digest")
    require(isinstance(value["path"], str) and value["path"].startswith("science-packs/") and ".." not in Path(value["path"]).parts, "SciencePack registry path")
    require(type(value["installedAt"]) in (int, float) and value["installedAt"] > 0, "SciencePack registry time")
    return value


class SciencePackRegistry:
    """Crash-safe local activation registry for signed knowledge packs.

    The registry is intentionally separate from the ecology/world registry.  A
    verified pack can become the active science projection atomically, while
    rollback is an explicit local operator action and never writes a world.
    """

    def __init__(self, root: str | Path, clock=time.time):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / "science-pack-v1.json"
        self.lock_path = self.root / "science-pack.lock"
        self.pack_root = self.root / "science-packs"
        self.clock = clock

    def _ensure_pack_root(self, *, create: bool = False) -> None:
        """Reject a redirected pack directory before reading or installing.

        SciencePack archives are trusted knowledge input.  A symlinked
        directory would let an apparently local activation read or write an
        unrelated tree, so the registry fails closed instead of following it.
        """
        require(not self.pack_root.is_symlink(), "SciencePack pack root")
        if self.pack_root.exists() and not self.pack_root.is_dir():
            raise SciencePackError("SciencePack pack root")
        if create:
            self.pack_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.pack_root.exists() and self.pack_root.stat().st_mode & 0o077:
            raise SciencePackError("SciencePack pack permissions")

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {"schemaVersion": SCHEMA_VERSION, "revision": 0, "active": None, "retained": []}

    def read(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        require(not self.path.is_symlink() and self.path.stat().st_size <= MAX_JSON, "SciencePack registry size")
        state = strict_json(self.path.read_bytes())
        require(isinstance(state, dict) and set(state) == {"schemaVersion", "revision", "active", "retained"}, "SciencePack registry schema")
        require(state["schemaVersion"] == SCHEMA_VERSION and type(state["revision"]) is int and state["revision"] >= 0, "SciencePack registry revision")
        require(state["active"] is None or isinstance(state["active"], str), "SciencePack registry active")
        require(isinstance(state["retained"], list) and len(state["retained"]) <= MAX_RETAINED, "SciencePack registry retention")
        records = {_record(item)["sha256"]: item for item in state["retained"]}
        require(len(records) == len(state["retained"]), "SciencePack registry duplicate")
        if state["active"] is not None:
            require(state["active"] in records, "SciencePack active record")
        return state

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _save(self, state: dict[str, Any]) -> None:
        state["revision"] += 1
        require(len(canonical(state)) <= MAX_JSON, "SciencePack registry capacity")
        atomic_json(self.path, state)

    def status(self) -> dict[str, Any]:
        self._ensure_pack_root(create=False)
        state = self.read()
        records = {item["sha256"]: item for item in state["retained"]}
        active = records.get(state["active"]) if state["active"] else None
        return {
            "version": SCHEMA_VERSION,
            "state": "active" if active else "uninstalled",
            "revision": state["revision"],
            "active": dict(active) if active else None,
            "retained": [dict(item) for item in state["retained"]],
            "ecologyWrites": False,
        }

    def knowledge(self, *, species_id: str | None = None, kind: str | None = None, limit: int = 128) -> dict[str, Any]:
        """Read the active, digest-pinned knowledge projection.

        Activation already verified the Ed25519 signature.  Reads still
        recheck the retained archive digest and the bounded JSON envelope so a
        partial replacement or filesystem corruption cannot become knowledge.
        """
        require(species_id is None or isinstance(species_id, str) and SPECIES_ID_RE.fullmatch(species_id) is not None, "SciencePack species filter")
        require(kind is None or kind in KINDS, "SciencePack kind filter")
        require(type(limit) is int and 1 <= limit <= MAX_ENTRIES, "SciencePack knowledge limit")
        self._ensure_pack_root(create=False)
        state = self.read()
        record = next((row for row in state["retained"] if row["sha256"] == state["active"]), None) if state["active"] else None
        if record is None:
            return {"version": SCHEMA_VERSION, "state": "uninstalled", "packageVersion": None, "entries": [], "ecologyWrites": False}
        archive_path = self.root / record["path"]
        require(archive_path.is_file() and not archive_path.is_symlink() and archive_path.stat().st_size <= MAX_PACK, "SciencePack active archive")
        raw_archive = archive_path.read_bytes()
        require(hashlib.sha256(raw_archive).hexdigest() == record["sha256"], "SciencePack active digest")
        try:
            archive = zipfile.ZipFile(io.BytesIO(raw_archive))
        except (OSError, zipfile.BadZipFile) as exc:
            raise SciencePackError("SciencePack active archive") from exc
        with archive:
            infos = archive.infolist()
            require(len(infos) == 3 and {info.filename for info in infos} == {"manifest.json", "knowledge.json", "signature.bin"}, "SciencePack active entries")
            for info in infos:
                _safe_zip_entry(info)
            manifest = strict_json(archive.read("manifest.json"))
            knowledge = validate_knowledge(strict_json(archive.read("knowledge.json")))
        require(isinstance(manifest, dict) and manifest.get("packageType") == "science" and manifest.get("packageVersion") == record["packageVersion"], "SciencePack active manifest")
        rows = [row for row in knowledge["entries"] if (species_id is None or row["speciesId"] == species_id) and (kind is None or row["kind"] == kind)]
        return {"version": SCHEMA_VERSION, "state": "active", "packageVersion": record["packageVersion"], "entries": rows[:limit], "total": len(rows), "ecologyWrites": False}

    def install(self, path: str | Path, public_key: str | Path, *, owner: Any, expected_revision: int) -> dict[str, Any]:
        _owner(owner)
        source = Path(path)
        with self.locked():
            self._ensure_pack_root(create=False)
            state = self.read()
            require(type(expected_revision) is int and expected_revision == state["revision"], "SciencePack registry revision conflict")
            active = next((row for row in state["retained"] if row["sha256"] == state["active"]), None) if state["active"] else None
            verified = verify_pack(source, public_key, active_version=active["packageVersion"] if active else None)
            existing = next((row for row in state["retained"] if row["sha256"] == verified["sha256"]), None)
            if existing is not None and state["active"] == existing["sha256"]:
                return {**self.status(), "request": "install", "owner": owner, "idempotent": True}
            if existing is None:
                require(len(state["retained"]) < MAX_RETAINED, "SciencePack retention capacity")
                self._ensure_pack_root(create=True)
                destination = self.pack_root / (verified["sha256"] + ".sciencepack")
                fd, temporary = tempfile.mkstemp(prefix=".science-pack-", suffix=".pending", dir=self.pack_root)
                os.close(fd)
                temporary_path = Path(temporary)
                try:
                    with source.open("rb") as src, temporary_path.open("wb") as dst:
                        shutil.copyfileobj(src, dst, length=1024 * 1024)
                        dst.flush()
                        os.fsync(dst.fileno())
                    os.replace(temporary_path, destination)
                    directory_fd = os.open(self.pack_root, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                    try:
                        os.fsync(directory_fd)
                    finally:
                        os.close(directory_fd)
                finally:
                    if temporary_path.exists():
                        temporary_path.unlink()
                existing = {
                    "packageVersion": verified["packageVersion"],
                    "knowledgeVersion": verified["knowledgeVersion"],
                    "entryCount": verified["entryCount"],
                    "sha256": verified["sha256"],
                    "signerFingerprint": verified["signerFingerprint"],
                    "path": "science-packs/" + destination.name,
                    "installedAt": float(self.clock()),
                }
                state["retained"] = [*state["retained"], existing]
            state["active"] = existing["sha256"]
            self._save(state)
            return {**self.status(), "request": "install", "owner": owner}

    def rollback(self, sha256: str, *, owner: Any, expected_revision: int) -> dict[str, Any]:
        _owner(owner)
        require(isinstance(sha256, str) and len(sha256) == 64 and all(ch in "0123456789abcdef" for ch in sha256), "SciencePack rollback digest")
        with self.locked():
            state = self.read()
            require(type(expected_revision) is int and expected_revision == state["revision"], "SciencePack registry revision conflict")
            record = next((row for row in state["retained"] if row["sha256"] == sha256), None)
            require(record is not None, "SciencePack rollback target")
            target = self.root / record["path"]
            require(target.is_file() and not target.is_symlink() and hashlib.sha256(target.read_bytes()).hexdigest() == sha256, "SciencePack rollback archive")
            state["active"] = sha256
            self._save(state)
            return {**self.status(), "request": "rollback", "owner": owner}

