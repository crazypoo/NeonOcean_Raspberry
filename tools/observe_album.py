"""Local OBSERVE album administration. Never read/write world.sqlite3.

Use list, explicit export of one still, or explicit deletion by generated ID.
No network, auto upload, arbitrary recursive delete, or automatic eviction.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil

ID=re.compile(r"[0-9a-f]{32}")
FILES={"photo.jpg":1048576,"thumb.jpg":131072,"metadata.json":4096}
DEFAULT=Path(os.environ.get("XDG_DATA_HOME",Path.home()/".local/share"))/"godot/app_userdata/NeonOcean/observe-album"

def root_path(root):
    root=Path(root).expanduser()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("album directory unavailable")
    return root.resolve()

def entry(root,uid):
    if not isinstance(uid,str) or not ID.fullmatch(uid):
        raise ValueError("invalid album ID")
    path=root_path(root)/uid
    if path.is_symlink() or not path.is_dir():
        raise ValueError("album entry unavailable")
    if {p.name for p in path.iterdir()}!=set(FILES):
        raise ValueError("unexpected album files")
    for name,limit in FILES.items():
        p=path/name
        if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=limit:
            raise ValueError("invalid album file")
    meta=json.loads((path/"metadata.json").read_text())
    if not isinstance(meta,dict) or meta.get("version")!=1 or meta.get("entryId")!=uid or meta.get("source")!="local_display_still":
        raise ValueError("invalid album metadata")
    return path,meta

def listing(root):
    result=[]
    for path in sorted(root_path(root).iterdir()):
        if not ID.fullmatch(path.name):
            continue
        try:
            _,meta=entry(root,path.name)
            result.append(meta)
        except (ValueError,OSError):
            continue
    return result

def export(root,uid,dest):
    source,_=entry(root,uid)
    dest=Path(dest).expanduser()
    if dest.exists() or dest.is_symlink():
        raise ValueError("export destination must not exist")
    dest.mkdir(mode=0o700)
    try:
        for name in FILES:
            with (source/name).open("rb") as read, (dest/name).open("xb") as write:
                shutil.copyfileobj(read,write)
    except BaseException:
        for name in FILES:
            (dest/name).unlink(missing_ok=True)
        dest.rmdir()
        raise

def delete(root,uid):
    path,_=entry(root,uid)
    # Exact known album files only. No path outside a validated entry.
    for name in FILES:
        (path/name).unlink()
    path.rmdir()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=DEFAULT)
    sub=p.add_subparsers(dest="action",required=True)
    sub.add_parser("list")
    e=sub.add_parser("export");e.add_argument("id");e.add_argument("destination",type=Path)
    d=sub.add_parser("delete");d.add_argument("id");d.add_argument("--confirm",action="store_true",required=True)
    args=p.parse_args()
    try:
        if args.action=="list": print(json.dumps(listing(args.root),ensure_ascii=False,indent=2))
        elif args.action=="export": export(args.root,args.id,args.destination)
        else: delete(args.root,args.id)
    except (ValueError,OSError) as exc:
        p.exit(1,str(exc)+"\n")
if __name__=="__main__": main()
