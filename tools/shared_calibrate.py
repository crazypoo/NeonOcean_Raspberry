"""Local owner-only screen calibration editor. Requires optional GTK3."""
import argparse
from pathlib import Path
from services import shared_display as display

FIELDS=(("X (mm)","originMm",0,-10000,10000),("Y (mm)","originMm",1,-10000,10000),
        ("Width (mm)","activeMm",0,20,2000),("Height (mm)","activeMm",1,20,2000),
        ("Left bezel","bezelMm",0,0,100),("Top bezel","bezelMm",1,0,100),
        ("Right bezel","bezelMm",2,0,100),("Bottom bezel","bezelMm",3,0,100),
        ("Width (px)","pixels",0,160,8192),("Height (px)","pixels",1,160,8192))

def build_editor(path,*,quit_on_destroy=True):
    """Create the actual GTK widgets, allowing headless software acceptance."""
    path=Path(path)
    import gi
    gi.require_version("Gtk","3.0")
    from gi.repository import Gtk
    # This editor calibrates explicitly provisioned identities. It cannot
    # discover, trust, add, or remove peer certificates.
    initial=display.read_config(path)
    revision=display.layout(initial)["revision"]
    entries=[];model=None
    win=Gtk.Window(title="NeonOcean — physical screen calibration")
    win.set_default_size(740,520)
    if quit_on_destroy: win.connect("destroy",Gtk.main_quit)
    box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8)
    box.set_border_width(12);win.add(box)
    box.pack_start(Gtk.Label(label="Measure active image and bezels. Arrange chassis edge-to-edge. Preview before saving."),False,False,0)
    scroll=Gtk.ScrolledWindow();box.pack_start(scroll,True,True,0)
    grid=Gtk.Grid(column_spacing=8,row_spacing=4);scroll.add(grid)
    for column,row in enumerate(initial["screens"],1):
        grid.attach(Gtk.Label(label="Screen "+str(column)+" • "+row["peer"][:8]),column,0,1,1)
        widgets={}
        for line,(label,field,index,low,high) in enumerate(FIELDS,1):
            if column==1: grid.attach(Gtk.Label(label=label,xalign=0),0,line,1,1)
            spin=Gtk.SpinButton.new_with_range(low,high,1)
            spin.set_value(row[field][index]);spin.set_numeric(True)
            spin.get_accessible().set_name("Screen "+str(column)+" "+label)
            grid.attach(spin,column,line,1,1);widgets[(field,index)]=spin
        entries.append((row["peer"],widgets))
    area=Gtk.DrawingArea();area.set_size_request(320,150);box.pack_start(area,False,True,0)
    status=Gtk.Label(xalign=0);status.set_line_wrap(True);box.pack_start(status,False,False,0)
    save=Gtk.Button(label="Save validated calibration");box.pack_start(save,False,False,0)
    reload=Gtk.Button(label="Reload saved calibration");box.pack_start(reload,False,False,0)
    def collect():
        rows=[]
        for peer,widgets in entries:
            row={"peer":peer,"originMm":[0,0],"activeMm":[0,0],"bezelMm":[0,0,0,0],"pixels":[0,0]}
            for (field,index),widget in widgets.items():
                row[field][index]=widget.get_value_as_int()
            rows.append(row)
        return {"version":1,"screens":rows}
    def validate(*_):
        nonlocal model
        try:
            model=display.layout(collect())
            status.set_text("Valid layout. "+str(len(model["edges"]))+" shared edges. No ecological changes.")
        except ValueError as exc:
            model=None;status.set_text(str(exc))
        save.set_sensitive(model is not None);area.queue_draw()
    def draw(widget,cr):
        cr.set_source_rgb(.06,.13,.19);cr.paint()
        if model is None: return False
        w,h=model["extent"]
        scale=min(max(1,widget.get_allocated_width()-16)/w,max(1,widget.get_allocated_height()-16)/h)
        left=(widget.get_allocated_width()-w*scale)/2
        top=(widget.get_allocated_height()-h*scale)/2
        for screen in model["screens"]:
            x,y,a,b=screen["rect"]
            cr.set_source_rgb(.15,.48,.58);cr.rectangle(left+x*scale,top+y*scale,a*scale,b*scale);cr.fill()
            cr.set_source_rgb(1,1,1);cr.move_to(left+x*scale+4,top+y*scale+14)
            cr.show_text(screen["peer"][:8])
        return False
    def commit(*_):
        nonlocal revision
        try:
            saved=display.save_config(path,collect(),revision)
            revision=saved["revision"];status.set_text("Saved. Manager will reload on its next cycle.")
        except (OSError,ValueError) as exc: status.set_text(str(exc))
    def reload_saved(*_):
        nonlocal revision
        try:
            saved=display.read_config(path)
            by_peer={r["peer"]:r for r in saved["screens"]}
            if set(by_peer)!={peer for peer,_ in entries}:
                raise ValueError("Screen identities changed; reopen editor")
            new_revision=display.layout(saved)["revision"]
            for peer,widgets in entries:
                for (field,index),widget in widgets.items(): widget.set_value(by_peer[peer][field][index])
            revision=new_revision
            validate()
        except (OSError,ValueError) as exc: status.set_text(str(exc))
    for _,widgets in entries:
        for widget in widgets.values(): widget.connect("value-changed",validate)
    area.connect("draw",draw);save.connect("clicked",commit);reload.connect("clicked",reload_saved)
    win.show_all();validate()
    return win,entries,area,status,save,reload

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--layout",required=True,type=Path)
    args=p.parse_args()
    build_editor(args.layout)
    from gi.repository import Gtk
    Gtk.main()

if __name__=="__main__": main()
