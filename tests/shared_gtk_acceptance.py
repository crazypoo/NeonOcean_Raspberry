"""Actual GTK3 widgets under Xvfb: no mock UI or physical screen claim."""
import tempfile
from pathlib import Path
import gi
gi.require_version("Gtk","3.0")
from gi.repository import Gtk
from tools.shared_calibrate import build_editor
from services import shared_display as d
from test_shared_display import A,B,screen,config

def pump():
    while Gtk.events_pending(): Gtk.main_iteration_do(False)

def run():
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"layout.json"
        initial=config(screen(A,[0,0]),screen(B,[170,0]))
        old=d.save_config(path,initial,None)
        win,entries,area,status,save,reload=build_editor(path,quit_on_destroy=False)
        try:
            pump()
            assert win.get_visible() and area.get_allocated_width()>1
            assert save.get_sensitive()
            widgets=entries[1][1]
            widgets["originMm",0].set_value(169);pump()
            assert not save.get_sensitive() and "overlapping" in status.get_text()
            assert d.read_config(path)==initial
            widgets["originMm",0].set_value(0)
            widgets["originMm",1].set_value(100);pump()
            assert save.get_sensitive()
            save.clicked();pump()
            vertical=config(screen(A,[0,0]),screen(B,[0,100]))
            assert d.read_config(path)==vertical and "Saved." in status.get_text()
            assert path.stat().st_mode&0o777==0o600
            external=config(screen(A,[0,0]),screen(B,[170,0]))
            d.save_config(path,external,d.layout(vertical)["revision"])
            save.clicked();pump()
            assert "changed; reload" in status.get_text()
            assert d.read_config(path)==external
            reload.clicked();pump()
            assert widgets["originMm",0].get_value_as_int()==170
            assert widgets["originMm",1].get_value_as_int()==0
            # Test invalid pixel aspect and legal mixed-size, lower resolution.
            widgets["pixels",0].set_value(640);pump()
            assert not save.get_sensitive()
            widgets["pixels",1].set_value(360)
            widgets["activeMm",0].set_value(80)
            widgets["activeMm",1].set_value(45);pump()
            assert save.get_sensitive()
            save.clicked();pump()
            final=d.read_config(path)
            assert final["screens"][1]["activeMm"]==[80,45]
            assert final["screens"][1]["pixels"]==[640,360]
            model=d.layout(final)
            assert model["edges"]==[[A,B,"horizontal"]]
            assert abs(model["screens"][0]["worldUnitsPerPixel"][0]-model["screens"][1]["worldUnitsPerPixel"][0])<1e-12
            print("SHARED-077 actual GTK3 editor validation, save, revision conflict and reload: PASS",flush=True)
        finally:
            win.destroy();pump()

if __name__=="__main__": run()
