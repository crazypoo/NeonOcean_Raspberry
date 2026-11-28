"""Build immutable signed software archive from a git ref. Keep private key off the Pi."""
import argparse
import hashlib
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from deployment.software_release import canonical,safe_name,verify_bundle,MAX_ARCHIVE,MAX_EXPANDED,MAX_FILES,REQUIRED

def native_payload(repo,ref,folder,architecture):
    if architecture not in ("aarch64","x86_64"):
        raise ValueError("Native bundle requires a specific architecture")
    arch="arm64" if architecture=="aarch64" else "x86_64"
    folder=Path(folder).resolve()
    libname=f"libneon_motion.linux.template_release.{arch}.so"
    binary=(folder/libname).read_bytes()
    # ELF64 little endian, shared object, architecture. Hash and sign below.
    machine=183 if arch=="arm64" else 62
    if len(binary)<64 or len(binary)>MAX_ARCHIVE or binary[:6]!=b"\x7fELF\x02\x01" or int.from_bytes(binary[16:18],"little")!=3 or int.from_bytes(binary[18:20],"little")!=machine:
        raise ValueError("Native module ELF architecture/type mismatch")
    descriptor=subprocess.check_output(["git","show",ref+":native/neon_motion.gdextension.in"],cwd=repo)
    if (folder/"neon_motion.gdextension").read_bytes()!=descriptor:
        raise ValueError("Native extension descriptor differs from tagged source")
    return {"godot/native/"+libname:binary,"godot/native/neon_motion.gdextension":descriptor}

def build(repo,ref,output,key,build_number,version,architecture="any",native_dir=None):
    repo=Path(repo).resolve()
    output=Path(output).resolve()
    key=Path(key).resolve()
    rows=subprocess.check_output(["git","ls-tree","-r","-z",ref],cwd=repo).split(b"\0")
    payload={}
    for row in rows:
        if not row: continue
        meta,raw=row.split(b"\t",1)
        mode,kind,oid=meta.decode().split()
        name=raw.decode("utf-8")
        if not safe_name(name): continue
        if mode not in ("100644","100755") or kind!="blob":
            raise ValueError("unsupported git entry: "+name)
        data=subprocess.check_output(["git","cat-file","blob",oid],cwd=repo)
        payload[name]=data
    if native_dir is not None:
        payload.update(native_payload(repo,ref,native_dir,architecture))
    if not REQUIRED<=set(payload) or len(payload)>MAX_FILES or sum(map(len,payload.values()))>MAX_EXPANDED:
        raise ValueError("incomplete or oversized release")
    if not 0<build_number<=0xffffffff:
        raise ValueError("build must increase")
    manifest={"format":1,"build":build_number,"version":version,"architecture":architecture,"launcherAPI":1,"worldSchema":2,"files":{k:hashlib.sha256(v).hexdigest() for k,v in payload.items()}}
    raw=canonical(manifest)
    with tempfile.TemporaryDirectory() as tmp:
        message=Path(tmp)/"manifest"
        sig=Path(tmp)/"sig"
        pub=Path(tmp)/"pub.pem"
        message.write_bytes(raw)
        subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(key),"-rawin","-in",str(message),"-out",str(sig)],check=True)
        subprocess.run(["openssl","pkey","-in",str(key),"-pubout","-out",str(pub)],check=True)
        with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED) as archive:
            for name,data in sorted(payload.items()):
                archive.writestr(name,data)
            archive.writestr("manifest.json",raw)
            archive.writestr("signature.bin",sig.read_bytes())
        verify_bundle(output,pub,architecture=architecture)
    print(output)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--repo",default=".")
    p.add_argument("--ref",default="HEAD")
    p.add_argument("--output",required=True)
    p.add_argument("--key",required=True)
    p.add_argument("--build",required=True,type=int)
    p.add_argument("--version",required=True)
    p.add_argument("--architecture",choices=["any","aarch64","x86_64"],default="any")
    p.add_argument("--native-dir",help="Explicit allowlisted compiled extension output from this commit")
    a=p.parse_args()
    build(a.repo,a.ref,a.output,a.key,a.build,a.version,a.architecture,a.native_dir)

if __name__=="__main__":
    main()
