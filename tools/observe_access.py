"""Optional same-user GTK3 accessible observation controls. No network access.
Run in the Pi graphical desktop, never as root. Orca can read standard GTK
buttons and status labels through AT-SPI. The renderer still owns all actions.
"""
import argparse
import json
import os
from pathlib import Path
import stat
import tempfile
import time
import uuid

ACTIONS={
    "manual":"Manual camera","auto":"Automatic camera","follow":"Follow nearest creature",
    "zoom":"Change zoom","map":"Toggle ocean map","child":"Toggle child display",
    "album":"Open or close local timeline","capture":"Save observation photo",
    "previous":"Previous timeline record","next":"Next timeline record","close":"Close timeline",
}

def private_runtime(path):
    path=Path(path)
    st=path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise ValueError("runtime must be an owned private directory")
    return path

def read_health(root,now=None):
    now=time.time() if now is None else now
    fd=os.open(root/"health.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_size>262144:
            raise ValueError("unsafe health file")
        raw=f.read(262145)
    if len(raw)>262144: raise ValueError("health too large")
    h=json.loads(raw)
    at=h.get("timestamp")
    if type(at) not in (int,float) or not 0<=now-at<=6:
        raise ValueError("stale renderer")
    scope=h.get("worldScope")
    pid=h.get("enginePid")
    access=h.get("observation",{}).get("access")
    if not isinstance(scope,dict) or set(scope)!={"worldId","worldEpoch"} or not isinstance(scope["worldId"],str) or not scope["worldId"] or type(scope["worldEpoch"]) is not int or type(pid) is not int or pid<=0 or not isinstance(access,dict):
        raise ValueError("invalid renderer status")
    return h,access

def queue(root,action,now=None):
    root=private_runtime(root)
    now=time.time() if now is None else now
    if action not in ACTIONS: raise ValueError("unsupported observation action")
    h,a=read_health(root,now)
    if a.get("available") is not True: raise ValueError("observation controls unavailable")
    allowed=("album","previous","next","close") if a.get("album") is True else ("manual","auto","follow","zoom","map","child","album","capture")
    if action not in allowed: raise ValueError("action not available in current view")
    token=uuid.uuid4().hex
    data={"version":1,"request":token,"issuedAt":now,"enginePid":h["enginePid"],"scope":h["worldScope"],"action":action}
    fd,tmp=tempfile.mkstemp(prefix=".observe-access-",dir=root)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(data,f,separators=(",",":"),allow_nan=False)
        os.replace(tmp,root/"observe-access.json")
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return token

def run(root):
    import gi
    gi.require_version("Gtk","3.0")
    from gi.repository import Gtk,GLib
    ok,_=Gtk.init_check()
    if not ok: raise RuntimeError("GTK graphical session unavailable")
    win=Gtk.Window(title="NeonOcean accessible observation")
    win.set_default_size(360,440)
    win.connect("destroy",Gtk.main_quit)
    scroll=Gtk.ScrolledWindow()
    win.add(scroll)
    box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8)
    box.set_border_width(12)
    scroll.add(box)
    status=Gtk.Label(label="Waiting for aquarium")
    status.set_line_wrap(True)
    status.get_accessible().set_name("Aquarium observation status")
    box.pack_start(status,False,False,0)
    result=Gtk.Label(label="No command sent")
    result.set_line_wrap(True)
    result.get_accessible().set_name("Observation command result")
    box.pack_start(result,False,False,0)
    pending=[None,0.0]
    buttons={}
    def clicked(_button,action):
        try:
            pending[:]=[queue(root,action),time.monotonic()+6]
            result.set_text("Command sent; waiting for renderer")
        except (OSError,ValueError,TypeError,AttributeError):
            pending[:]=[None,0]
            result.set_text("Command unavailable")
        refresh()
    for action,label in ACTIONS.items():
        button=Gtk.Button(label=label)
        button.get_accessible().set_name(label)
        button.set_size_request(-1,44)
        button.connect("clicked",clicked,action)
        box.pack_start(button,False,False,0)
        buttons[action]=button
    def refresh():
        enabled=set()
        try:
            h,a=read_health(root)
            mode=a.get("mode")
            mode=mode if mode in ("manual","auto","follow") else "unknown"
            message="Camera: "+mode
            message+=". Child display "+("on" if a.get("child") is True else "off")
            if a.get("album") is True:
                total=a.get("total",0);page=a.get("page",0)
                if type(total) is int and type(page) is int and 0<=page<=total<=96:
                    message+=". Timeline "+str(page+1 if total else 0)+" of "+str(total)
                enabled={"album","close"}
                if a.get("busy") is not True and type(page) is int and type(total) is int:
                    if page>0: enabled.add("previous")
                    if page+1<total: enabled.add("next")
            else:
                enabled={"manual","auto","follow","zoom","map","child","album","capture"}
                if a.get("child") is True: enabled.discard("album")
            if a.get("available") is not True: enabled.clear();message="Observation temporarily unavailable"
            if pending[0] and a.get("request")==pending[0]:
                result.set_text("Applied by renderer; frame not confirmed" if a.get("result")=="applied" else "Rejected by renderer")
                pending[:]=[None,0]
        except (OSError,ValueError,TypeError,AttributeError):
            message="Aquarium unavailable"
        if pending[0] and time.monotonic()>pending[1]:
            pending[:]=[None,0];result.set_text("No renderer confirmation")
        if status.get_text()!=message: status.set_text(message)
        for action,button in buttons.items():
            button.set_sensitive(action in enabled and pending[0] is None)
        return True
    win.show_all()
    refresh()
    GLib.timeout_add(500,refresh)
    Gtk.main()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runtime",type=Path,required=True)
    args=p.parse_args()
    if os.getuid()==0: p.error("run as the aquarium desktop user, not root")
    try: run(private_runtime(args.runtime))
    except (ImportError,ValueError,OSError,RuntimeError) as exc: p.error(str(exc))

if __name__=="__main__": main()
