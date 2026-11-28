"""Resumable single-phone OTA state machine; verify/install on a worker."""
import logging
import fcntl
import os
import struct
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .neonpack import MAX_PACK, PackError, Registry, atomic_json, strict_json, verify_pack, sync_dir

VERSION = 1
BEGIN, DATA, QUERY, VERIFY, INSTALL, CANCEL, SELECT, ACK = 16, 17, 18, 19, 20, 21, 22, 144
EMPTY, RECEIVING, VERIFYING, VERIFIED, INSTALLING, INSTALLED, FAILED, CANCELLED = range(8)
OK, INVALID, BUSY, OFFSET, STATE, ERROR, FEEDING = range(7)
HEADER = struct.Struct("<BBI")
BEGIN_FRAME = struct.Struct("<BBII")
SELECT_FRAME = struct.Struct("<BBIHHH")
ACK_FRAME = struct.Struct("<BBIBBII")
MAX_FRAME = 180


class OTA:
    def __init__(self, root, public_key):
        self.root = Path(root)
        self.registry = Registry(self.root)
        self.public_key = Path(public_key)
        self.transfer_lock = (self.root / "transfer.lock").open("a")
        try:
            fcntl.flock(self.transfer_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.transfer_lock.close()
            raise
        self.meta = self.root / "transfer.json"
        self.part = self.root / "transfer.part"
        self.state = strict_json(self.meta.read_bytes()) if self.meta.exists() else {}
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        # A crashed verify/install is retryable. Registry commit itself is atomic.
        if self.state.get("phase") == VERIFYING:
            self.state["phase"] = RECEIVING
            self.save()
        elif self.state.get("phase") == INSTALLING:
            self.state["phase"] = VERIFIED
            self.save()

    def save(self):
        atomic_json(self.meta, self.state)

    def offset(self):
        if self.state.get("phase") in (CANCELLED, EMPTY):
            return 0
        return self.part.stat().st_size if self.part.exists() else 0

    def receipt(self, sid, status=OK):
        if sid != self.state.get("sid"):
            return ACK_FRAME.pack(VERSION, ACK, sid, status, EMPTY, 0, 0)
        return ACK_FRAME.pack(VERSION, ACK, sid, status, self.state["phase"],
                              self.offset(), self.state["size"])

    def poll(self):
        if self.future is None or not self.future.done():
            return
        future, self.future = self.future, None
        try:
            record = future.result()
            self.state.update(phase=record["phase"], species=record["species"])
            self.state.pop("error", None)
        except Exception as exc:
            logging.warning("OTA rejected: %s", exc)
            self.state.update(phase=FAILED, error=str(exc)[:300])
        self.save()

    def work(self, install=False):
        record = verify_pack(self.part, self.public_key)
        self.registry.install(record, dry_run=not install)
        return {"phase": INSTALLED if install else VERIFIED, "species": record["speciesId"]}

    def handle(self, owner, raw, feeding=False):
        self.poll()
        raw = bytes(raw)
        if not HEADER.size <= len(raw) <= MAX_FRAME:
            return self.receipt(0, INVALID)
        v, op, sid = HEADER.unpack_from(raw)
        if v != VERSION or sid == 0:
            return self.receipt(sid, INVALID)
        same = sid == self.state.get("sid") and owner == self.state.get("owner")
        if op == QUERY and len(raw) == HEADER.size:
            return self.receipt(sid, ERROR if self.state["phase"] == FAILED else OK) if same else ACK_FRAME.pack(VERSION, ACK, sid, STATE, EMPTY, 0, 0)
        if feeding:
            return self.receipt(sid, FEEDING)
        if self.future is not None:
            return self.receipt(sid, BUSY)
        try:
            if op == BEGIN and len(raw) == BEGIN_FRAME.size:
                _, _, _, size = BEGIN_FRAME.unpack(raw)
                if not 0 < size <= MAX_PACK:
                    return self.receipt(sid, INVALID)
                if same:
                    return self.receipt(sid, OK if size == self.state["size"] else INVALID)
                if self.state.get("phase") in (RECEIVING, VERIFIED, VERIFYING, INSTALLING):
                    return self.receipt(sid, BUSY)
                # Persist new identity before accepting bytes. Reset part first; only
                # terminal transfers can be replaced. A crash here leaves no new ACK.
                with self.part.open("wb") as f:
                    f.flush()
                    os.fsync(f.fileno())
                sync_dir(self.root)
                self.state = {"sid": sid, "owner": owner, "size": size, "phase": RECEIVING}
                self.save()
                return self.receipt(sid)
            if not same:
                return ACK_FRAME.pack(VERSION, ACK, sid, STATE, EMPTY, 0, 0)
            phase = self.state["phase"]
            if op == DATA and 10 < len(raw) <= MAX_FRAME and phase == RECEIVING:
                start = struct.unpack_from("<I", raw, HEADER.size)[0]
                payload = raw[10:]
                offset = self.offset()
                if start + len(payload) > self.state["size"]:
                    return self.receipt(sid, INVALID)
                if start < offset:
                    if start + len(payload) > offset:
                        return self.receipt(sid, OFFSET)
                    with self.part.open("rb") as f:
                        f.seek(start)
                        return self.receipt(sid, OK if f.read(len(payload)) == payload else OFFSET)
                if start != offset:
                    return self.receipt(sid, OFFSET)
                with self.part.open("ab") as f:
                    f.write(payload)
                    f.flush()
                    os.fsync(f.fileno())
                return self.receipt(sid)
            if op == VERIFY and len(raw) == HEADER.size:
                if phase in (VERIFIED, INSTALLED):
                    return self.receipt(sid)
                if phase != RECEIVING or self.offset() != self.state["size"]:
                    return self.receipt(sid, STATE)
                self.state["phase"] = VERIFYING
                self.save()
                self.future = self.pool.submit(self.work)
                return self.receipt(sid)
            if op == INSTALL and len(raw) == HEADER.size:
                if phase == INSTALLED:
                    return self.receipt(sid)
                if phase != VERIFIED or self.offset() != self.state["size"]:
                    return self.receipt(sid, STATE)
                self.state["phase"] = INSTALLING
                self.save()
                self.future = self.pool.submit(self.work, True)
                return self.receipt(sid)
            if op == CANCEL and len(raw) == HEADER.size and phase in (RECEIVING, VERIFIED, FAILED, CANCELLED):
                self.state["phase"] = CANCELLED
                self.save()
                self.part.unlink(missing_ok=True)
                sync_dir(self.root)
                return self.receipt(sid)
            if op == SELECT and len(raw) == SELECT_FRAME.size and phase == INSTALLED:
                _, _, _, a, b, c = SELECT_FRAME.unpack(raw)
                # 65535.65535.65535 reserved for deactivation.
                ver = None if (a, b, c) == (65535, 65535, 65535) else f"{a}.{b}.{c}"
                self.registry.select(self.state["species"], ver)
                return self.receipt(sid)
            return self.receipt(sid, STATE)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            logging.warning("OTA command failed: %s", exc)
            return self.receipt(sid, ERROR)

    def close(self):
        self.pool.shutdown(wait=True)
        try:
            self.poll()
        finally:
            self.transfer_lock.close()
