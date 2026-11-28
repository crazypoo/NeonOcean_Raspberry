"""Build immutable signed software archive from a git ref. Keep private key off the Pi."""
import argparse
import hashlib
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from deployment.software_release import canonical,safe_name,verify_bundle,MAX_ARCHIVE,MAX_EXPANDED,MAX_FILES,REQUIRED

def build(repo,ref,output,key,build_number,version,architecture="any"):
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
    a=p.parse_args()
    build(a.repo,a.ref,a.output,a.key,a.build,a.version,a.architecture)

if __name__=="__main__":
    main()
