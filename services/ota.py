"""Resumable single-phone OTA state machine; verify/install on a worker."""
import logging
import fcntl
import hashlib
import os
import struct
import zipfile
import tempfile
import base64
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .neonpack import MAX_PACK, PackError, Registry, atomic_json, canonical, strict_json, verify_pack, key_fingerprint, sync_dir, ENGINE, BUILTINS, CAPABILITIES
from .scene_schema import PRESETS

VERSION = 1
BEGIN, DATA, QUERY, VERIFY, INSTALL, CANCEL, SELECT, ACK = 16, 17, 18, 19, 20, 21, 22, 144
EMPTY, RECEIVING, VERIFYING, VERIFIED, INSTALLING, INSTALLED, FAILED, CANCELLED = range(8)
OK, INVALID, BUSY, OFFSET, STATE, ERROR, FEEDING = range(7)
HEADER = struct.Struct("<BBI")
BEGIN_FRAME = struct.Struct("<BBII")
SELECT_FRAME = struct.Struct("<BBIHHH")
ACK_FRAME = struct.Struct("<BBIBBII")
MAX_FRAME = 180
CATALOG, SELECT_CATALOG, CATALOG_REPLY = 23, 24, 145
CATALOG_FRAME = struct.Struct("<BBIH")
CATALOG_HEADER = struct.Struct("<BBIHH")
SELECT_CATALOG_FRAME = struct.Struct("<BBI8sHHH")
CREATOR_CHUNK, CREATOR_COMMIT, CREATOR_REVOKE = 25, 26, 27


def species_key(sid, package_type="creature"):
    return hashlib.sha256((("scene:"+sid) if package_type=="scene" else sid).encode("ascii")).digest()[:8]


class OTA:
    def __init__(self, root, public_key=None, creator_public_key=None, binding=None):
        self.root = Path(root)
        self.registry = Registry(self.root)
        self.public_key = Path(public_key) if public_key else None
        self.binding=binding
        self.creator_stage=None
        # A revoked managed owner key must never fall back to a manual creator PEM.
        self.creator_public_key = Path(creator_public_key) if creator_public_key and binding is None else None
        self.transfer_lock = (self.root / "transfer.lock").open("a")
        try:
            fcntl.flock(self.transfer_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.transfer_lock.close()
            raise
        self.meta = self.root / "transfer.json"
        self.state = strict_json(self.meta.read_bytes()) if self.meta.exists() else {}
        self.part = self.root / ("transfer-%08x.part" % self.state.get("sid", 0))
        # Compatibility with the earlier development staging format.
        legacy = self.root / "transfer.part"
        if self.state and legacy.exists() and not self.part.exists():
            os.replace(legacy, self.part)
            sync_dir(self.root)
        for stale in self.root.glob("transfer-*.part"):
            if stale != self.part:
                stale.unlink(missing_ok=True)
        self.catalog_snapshot = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        if self.binding is not None:
            self.registry.reconcile_signers(self.trusted_signers())
        # A crashed verify/install is retryable. Registry commit itself is atomic.
        if self.state.get("phase") == VERIFYING:
            self.state["phase"] = RECEIVING
            self.save()
        elif self.state.get("phase") == INSTALLING:
            self.state["phase"] = VERIFIED
            self.save()
        # Legacy verified receipts have no archive digest; require re-verification.
        if self.state.get("phase")==VERIFIED and not self.state.get("verifiedDigest"):
            self.state["phase"]=RECEIVING
            self.save()

    def trusted_signers(self, include_creator=True):
        allowed=set()
        if self.public_key:
            allowed.add(key_fingerprint(self.public_key))
        if include_creator:
            if self.binding is not None:
                owner=next((key for _,key,role in self.binding.phones() if role==2),None)
                raw=self.binding.creator_key(owner) if owner else None
                if raw: allowed.add(hashlib.sha256(raw).hexdigest())
            elif self.creator_public_key:
                allowed.add(key_fingerprint(self.creator_public_key))
        return allowed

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
            self.state.update(phase=record["phase"], species=record["species"], packageType=record.get("packageType","creature"), verifiedDigest=record["digest"])
            self.state.pop("error", None)
        except Exception as exc:
            logging.warning("OTA rejected: %s", exc)
            self.state.update(phase=FAILED, error=str(exc)[:300])
        self.save()

    def work(self, install=False, creator=None):
        # Capture the authorized key on the main thread before dispatch.
        # SQLite binding is never accessed by the worker.
        with tempfile.TemporaryDirectory() as tmp:
            key=self.creator_public_key
            if creator is not None:
                key=Path(tmp)/"creator.pem"
                der=bytes.fromhex("302a300506032b6570032100")+creator
                key.write_bytes(b"-----BEGIN PUBLIC KEY-----\n"+base64.b64encode(der)+b"\n-----END PUBLIC KEY-----\n")
            record = verify_pack(self.part, self.public_key, key)
        if install and record["sha256"]!=self.state.get("verifiedDigest"):
            raise PackError("archive changed since verification")
        self.registry.install(record, dry_run=not install)
        return {"phase": INSTALLED if install else VERIFIED, "species": record["speciesId"], "packageType":record.get("packageType","creature"), "digest":record["sha256"]}

    def creator_command(self,owner,raw,op,sid):
        def reply(status=OK):
            return ACK_FRAME.pack(VERSION,ACK,sid,status,EMPTY,0,0)
        if self.binding is None or self.binding.role(owner)[1]!=2:
            return reply(STATE)
        if op==CREATOR_REVOKE:
            if len(raw)!=HEADER.size: return reply(INVALID)
            # Explicit owner-approved discard of any nonterminal upload. Worker
            # and software-trial fences are checked by handle before this point.
            if self.state.get("phase") in (RECEIVING,VERIFIED,FAILED):
                self.state["phase"]=CANCELLED
                self.save()
                self.part.unlink(missing_ok=True)
                sync_dir(self.root)
            # Quarantine before deleting the key; a crash in between is safe.
            self.registry.reconcile_signers(self.trusted_signers(include_creator=False))
            self.binding.revoke_creator(owner)
            self.creator_stage=None
            self.catalog_snapshot=None
            return reply()
        if self.state.get("phase") in (RECEIVING,VERIFYING,VERIFIED,INSTALLING):
            return reply(BUSY)
        now=time.monotonic()
        if self.creator_stage and now-self.creator_stage[3]>60:
            self.creator_stage=None
        if op==CREATOR_CHUNK:
            if not 8<=len(raw)<=20: return reply(INVALID)
            offset=raw[6]; payload=raw[7:]
            if offset==0:
                self.creator_stage=(owner,sid,bytearray(),now)
            stage=self.creator_stage
            if stage is None or stage[:2]!=(owner,sid) or offset!=len(stage[2]) or offset+len(payload)>32:
                return reply(OFFSET)
            stage[2].extend(payload)
            return reply()
        if len(raw)!=HEADER.size: return reply(INVALID)
        stage=self.creator_stage
        if stage is None or stage[:2]!=(owner,sid) or len(stage[2])!=32: return reply(STATE)
        try:
            self.binding.authorize_creator(owner,bytes(stage[2]))
        except ValueError:
            self.creator_stage=None
            return reply(STATE)
        self.creator_stage=None
        self.catalog_snapshot=None
        return reply()
    def reset_owner(self):
        # Local physical reset must not race an installation worker.
        self.poll()
        if self.future is not None: return False
        if self.binding is not None:
            self.registry.reconcile_signers(self.trusted_signers(include_creator=False))
        self.creator_stage=None
        self.catalog_snapshot=None
        self.state={}
        self.save()
        self.part.unlink(missing_ok=True)
        sync_dir(self.root)
        return True
    def append_data(self,owner,sid,start,payload,feeding=False):
        """Shared BLE/LAN append path. Identical already-written chunks are idempotent."""
        self.poll()
        if self.binding is not None and self.binding.role(owner)[1]!=2:
            return ACK_FRAME.pack(VERSION,ACK,sid,STATE,EMPTY,0,0)
        if not sid or owner!=self.state.get("owner") or sid!=self.state.get("sid"):
            return ACK_FRAME.pack(VERSION,ACK,sid,STATE,EMPTY,0,0)
        if feeding:
            return self.receipt(sid,FEEDING)
        if self.future is not None:
            return self.receipt(sid,BUSY)
        release=os.environ.get("NEONOCEAN_RELEASE_ROOT")
        if release and (Path(release)/"trial.json").exists():
            return self.receipt(sid,BUSY)
        if self.state.get("phase")!=RECEIVING or not 0<len(payload)<=65536 or start<0:
            return self.receipt(sid,STATE)
        try:
            offset=self.offset()
            if start+len(payload)>self.state["size"]:
                return self.receipt(sid,INVALID)
            if start<offset:
                if start+len(payload)>offset:
                    return self.receipt(sid,OFFSET)
                with self.part.open("rb") as f:
                    f.seek(start)
                    return self.receipt(sid,OK if f.read(len(payload))==payload else OFFSET)
            if start!=offset:
                return self.receipt(sid,OFFSET)
            with self.part.open("ab") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            return self.receipt(sid)
        except (OSError,ValueError,KeyError):
            return self.receipt(sid,ERROR)

    def handle(self, owner, raw, feeding=False):
        self.poll()
        raw = bytes(raw)
        if not HEADER.size <= len(raw) <= MAX_FRAME:
            return self.receipt(0, INVALID)
        v, op, sid = HEADER.unpack_from(raw)
        if v != VERSION or sid == 0:
            return ACK_FRAME.pack(VERSION, ACK, sid, INVALID, EMPTY, 0, 0)
        if self.binding is not None and self.binding.role(owner)[1]!=2:
            return ACK_FRAME.pack(VERSION,ACK,sid,STATE,EMPTY,0,0)
        same = sid == self.state.get("sid") and owner == self.state.get("owner")
        if sid==self.state.get("sid") and not same:
            return ACK_FRAME.pack(VERSION, ACK, sid, STATE, EMPTY, 0, 0)
        if op == QUERY and len(raw) == HEADER.size:
            return self.receipt(sid, ERROR if self.state["phase"] == FAILED else OK) if same else ACK_FRAME.pack(VERSION, ACK, sid, STATE, EMPTY, 0, 0)
        if feeding:
            return self.receipt(sid, FEEDING)
        if self.future is not None:
            return self.receipt(sid, BUSY)
        release=os.environ.get("NEONOCEAN_RELEASE_ROOT")
        if release and (Path(release)/"trial.json").exists() and op!=CATALOG:
            return self.receipt(sid,BUSY)
        try:
            if op in (CREATOR_CHUNK,CREATOR_COMMIT,CREATOR_REVOKE):
                return self.creator_command(owner,raw,op,sid)
            if op == CATALOG and len(raw) == CATALOG_FRAME.size:
                _, _, _, offset = CATALOG_FRAME.unpack(raw)
                if offset == 0:
                    registry = self.registry.read()
                    summary = {"revision": registry["revision"], "engineVersion":".".join(map(str,ENGINE)), "capabilities":CAPABILITIES, "species": [
                        {"id": name, "key": species_key(name).hex(), "active": item["active"],
                         "versions": sorted(item["versions"]),
                         **({"shadowed":True} if name in BUILTINS else {}),
                         **({"displayName":item["versions"][item["active"]]["spec"]["displayName"]}
                            if item["active"] is not None and "displayName" in item["versions"][item["active"]]["spec"] else {})}
                        for name, item in sorted(registry["species"].items())]}
                    if registry.get("scenes"):
                        summary["scenes"]=[{"id":name,"key":species_key(name,"scene").hex(),"active":item["active"],"versions":sorted(item["versions"]),**({"shadowed":True} if name in PRESETS else {})} for name,item in sorted(registry["scenes"].items())]
                    if self.binding is not None:
                        key=self.binding.creator_key(owner)
                        summary["creatorAuthorization"]={"supported":True,"fingerprint":hashlib.sha256(key).hexdigest() if key else None,"officialKey":self.public_key is not None}
                    encoded = canonical(summary)
                    if len(encoded) > 65535:
                        return self.receipt(sid, ERROR)
                    self.catalog_snapshot = (owner, sid, encoded)
                snapshot = self.catalog_snapshot
                if snapshot is None or snapshot[:2] != (owner, sid) or offset >= len(snapshot[2]):
                    return self.receipt(sid, STATE)
                encoded = snapshot[2]
                return CATALOG_HEADER.pack(VERSION, CATALOG_REPLY, sid, len(encoded), offset) + encoded[offset:offset + 10]
            if op == SELECT_CATALOG and len(raw) == SELECT_CATALOG_FRAME.size:
                _, _, _, key, a, b, c = SELECT_CATALOG_FRAME.unpack(raw)
                registry=self.registry.read()
                matches = [(name,kind) for kind,entries in (("creature",registry["species"]),("scene",registry.get("scenes",{}))) for name in entries if species_key(name,kind)==key]
                if len(matches) != 1:
                    return self.receipt(sid, STATE)
                target = None if (a, b, c) == (65535, 65535, 65535) else f"{a}.{b}.{c}"
                self.registry.select(matches[0][0], target, matches[0][1], self.trusted_signers() if self.binding is not None else None)
                self.catalog_snapshot = None
                return ACK_FRAME.pack(VERSION, ACK, sid, OK, EMPTY, 0, 0)
            if op == BEGIN and len(raw) == BEGIN_FRAME.size:
                _, _, _, size = BEGIN_FRAME.unpack(raw)
                if not 0 < size <= MAX_PACK:
                    return self.receipt(sid, INVALID)
                if same:
                    return self.receipt(sid, OK if size == self.state["size"] else INVALID)
                if self.state.get("phase") in (RECEIVING, VERIFIED, VERIFYING, INSTALLING):
                    return self.receipt(sid, BUSY)
                # Stage a new part before atomically switching the metadata pointer.
                # A crash before the switch leaves the old transfer intact.
                if sid == self.state.get("sid"):
                    return self.receipt(sid, STATE)
                previous_part = self.part
                new_part = self.root / ("transfer-%08x.part" % sid)
                with new_part.open("wb") as file:
                    file.flush()
                    os.fsync(file.fileno())
                sync_dir(self.root)
                new_state = {"sid": sid, "owner": owner, "size": size, "phase": RECEIVING}
                atomic_json(self.meta, new_state)
                self.state, self.part = new_state, new_part
                if previous_part != new_part:
                    previous_part.unlink(missing_ok=True)
                    sync_dir(self.root)
                return self.receipt(sid)
            if not same:
                return ACK_FRAME.pack(VERSION, ACK, sid, STATE, EMPTY, 0, 0)
            phase = self.state["phase"]
            if op == DATA and 10 < len(raw) <= MAX_FRAME and phase == RECEIVING:
                start = struct.unpack_from("<I", raw, HEADER.size)[0]
                return self.append_data(owner,sid,start,raw[10:],feeding)
            if op == VERIFY and len(raw) == HEADER.size:
                if phase in (VERIFIED, INSTALLED):
                    return self.receipt(sid)
                if phase != RECEIVING or self.offset() != self.state["size"]:
                    return self.receipt(sid, STATE)
                self.state["phase"] = VERIFYING
                self.save()
                creator=self.binding.creator_key(owner) if self.binding else None
                self.future = self.pool.submit(self.work,False,creator)
                return self.receipt(sid)
            if op == INSTALL and len(raw) == HEADER.size:
                if phase == INSTALLED:
                    return self.receipt(sid)
                if phase != VERIFIED or self.offset() != self.state["size"]:
                    return self.receipt(sid, STATE)
                self.state["phase"] = INSTALLING
                self.save()
                creator=self.binding.creator_key(owner) if self.binding else None
                self.future = self.pool.submit(self.work,True,creator)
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
                self.registry.select(self.state["species"], ver, self.state.get("packageType","creature"), self.trusted_signers() if self.binding is not None else None)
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
