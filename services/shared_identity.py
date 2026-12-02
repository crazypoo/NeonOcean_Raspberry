"""Local identity key separate from BLE and OTA release signing keys.
No automatic trust of keys supplied by discovered network peers.
"""
import os
import hashlib
import stat
import subprocess
import tempfile
from pathlib import Path
from .shared_contract import identity

DER_PREFIX=bytes.fromhex("302a300506032b6570032100")

def run(args):
    result=subprocess.run(["openssl",*args],capture_output=True,timeout=5,check=False)
    if result.returncode:
        raise ValueError("shared cryptographic operation failed")
    return result.stdout

def private_dir(root):
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    s=root.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:
        raise ValueError("shared identity directory permissions")
    return root

def key_file(root):
    root=private_dir(root)
    key=root/"device-ed25519.pem"
    if not key.exists() and not key.is_symlink():
        with tempfile.TemporaryDirectory(dir=root) as stage:
            temp=Path(stage)/"key"
            run(["genpkey","-algorithm","ED25519","-out",str(temp)])
            temp.chmod(0o600)
            with temp.open("rb") as f: os.fsync(f.fileno())
            try: os.link(temp,key)
            except FileExistsError: pass
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
    s=key.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_size>4096:
        raise ValueError("shared private key permissions")
    return key

def public_key(key):
    raw=run(["pkey","-in",str(key),"-pubout","-outform","DER"])
    if len(raw)!=44 or not raw.startswith(DER_PREFIX): raise ValueError("shared key format")
    return raw[12:]

def hardware_root(root):
    """Pi board serial namespaces local keys even when an SD image is cloned.
    No raw serial leaves this function. Non-Pi lab hosts retain explicit root.
    A missing or invalid serial never silently changes an existing identity."""
    root=private_dir(root)
    serial_path=Path("/proc/device-tree/serial-number")
    if not serial_path.exists():
        model=Path("/proc/device-tree/model")
        if model.exists() and b"Raspberry Pi" in model.read_bytes():
            raise ValueError("shared board identity unavailable")
        return root
    serial=serial_path.read_bytes().rstrip(b"\x00")
    if not 8<=len(serial)<=64 or any(c not in b"0123456789abcdefABCDEF" for c in serial) or not any(c!=48 for c in serial):
        raise ValueError("shared board identity unavailable")
    namespace=hashlib.sha256(b"NeonOcean-SHARED-board-v1\x00"+serial.lower()).hexdigest()
    return private_dir(root/namespace)

def device(root):
    key=key_file(hardware_root(root))
    pub=public_key(key)
    return key,identity(pub),pub

def sign(key,message):
    if not isinstance(message,bytes) or not 1<=len(message)<=2048: raise ValueError("shared signature payload")
    with tempfile.TemporaryDirectory() as stage:
        p=Path(stage)/"transcript"
        p.write_bytes(message)
        raw=run(["pkeyutl","-sign","-inkey",str(key),"-rawin","-in",str(p)])
    if len(raw)!=64: raise ValueError("shared signature format")
    return raw

def verify(pub,message,signature):
    if not isinstance(pub,bytes) or len(pub)!=32 or not isinstance(signature,bytes) or len(signature)!=64 or not isinstance(message,bytes) or not 1<=len(message)<=2048: return False
    with tempfile.TemporaryDirectory() as stage:
        root=Path(stage)
        (root/"pub").write_bytes(DER_PREFIX+pub)
        (root/"message").write_bytes(message)
        (root/"sig").write_bytes(signature)
        try:
            run(["pkeyutl","-verify","-pubin","-keyform","DER","-inkey",str(root/"pub"),"-rawin","-in",str(root/"message"),"-sigfile",str(root/"sig")])
            return True
        except (ValueError,subprocess.TimeoutExpired,OSError):
            return False
