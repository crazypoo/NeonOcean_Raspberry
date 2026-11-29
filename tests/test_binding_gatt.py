"""Exercise actual GATT dispatch methods with a fake bus, not a radio test."""
import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from services.binding import Binding
from services.feeding import Feeding, BEGIN_FRAME, ack

def load_server():
    dbus=types.ModuleType("dbus")
    service=types.ModuleType("dbus.service")
    class Object:
        def __init__(self,*args): pass
    def decorator(*args,**kwargs):
        return lambda f:f
    service.Object=Object
    service.method=service.signal=decorator
    dbus.service=service
    dbus.DBusException=type("DBusException",(Exception,),{})
    dbus.Array=lambda value,**kw:list(value)
    dbus.Byte=int
    dbus.Boolean=bool
    dbus.ObjectPath=str
    mainloop=types.ModuleType("dbus.mainloop")
    glib=types.ModuleType("dbus.mainloop.glib")
    glib.DBusGMainLoop=lambda **kw:None
    gi=types.ModuleType("gi")
    repository=types.ModuleType("gi.repository")
    repository.GLib=types.SimpleNamespace()
    modules={"dbus":dbus,"dbus.service":service,"dbus.mainloop":mainloop,"dbus.mainloop.glib":glib,"gi":gi,"gi.repository":repository}
    spec=importlib.util.spec_from_file_location("services._binding_gatt_test",Path(__file__).resolve().parents[1]/"services/bluez_server.py")
    mod=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,modules):
        spec.loader.exec_module(mod)
    return mod

class GattTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.b=Binding(self.tmp.name)
        self.addCleanup(self.b.db.close)
        self.s=load_server()
        self.a=self.s.Application(None,"",Feeding(lambda *args:0),binding=self.b)
        self.peers={}
        for i in range(1,4):
            path="/peer"+str(i)
            self.peers[path]={"Address":"AA:BB:CC:DD:EE:0"+str(i),"AddressType":"public","Connected":True,"Paired":True,"Bonded":True}
        self.a.peer=lambda options:(options["device"],self.peers[options["device"]])
        for i in (1,2):
            path="/peer"+str(i)
            self.b.open()
            self.b.display(path,123456)
            self.b.claim(path,"public:"+self.peers[path]["Address"])
    def test_authorization_and_response_isolation(self):
        a=self.a
        control=a.chars[0]
        status=a.status
        with self.assertRaises(self.s.NotPermitted):
            control.WriteValue(BEGIN_FRAME.pack(1,1,10,0),{"device":"/peer3"})
        self.assertNotIn("notify",status.flags)
        self.assertIn("encrypt-authenticated-read",status.flags)
        self.assertNotIn("Value",status.properties())
        with self.assertRaises(self.s.NotPermitted):
            status.StartNotify()
        control.WriteValue(BEGIN_FRAME.pack(1,1,10,0),{"device":"/peer1"})
        self.assertEqual(bytes(status.ReadValue({"device":"/peer1"})),ack(10))
        with self.assertRaises(self.s.NotPermitted):
            status.ReadValue({"device":"/peer2"})
        a.disconnected("/peer1")
        self.assertEqual(bytes(status.ReadValue({"device":"/peer2"})),ack())
        with self.assertRaises(self.s.NotPermitted):
            a.authorize({"device":"/peer2"},"ota_control")
        a.disconnected("/peer2")
        self.peers["/peer1"]["Paired"]=False
        with self.assertRaises(self.s.NotPermitted):
            a.authorize({"device":"/peer1"})
    def test_public_info_and_legacy_flags(self):
        info=next(c for c in self.a.chars if c.role=="bind_info")
        self.assertEqual(bytes(info.ReadValue({})),self.b.info())
        legacy=self.s.Application(None,"AA:BB:CC:DD:EE:01",Feeding(lambda *args:0))
        self.assertIn("notify",legacy.status.flags)
        self.assertIn("encrypt-read",legacy.status.flags)

    def test_graphics_owner_only(self):
        from services.graphics import Graphics
        g=Graphics(Path(self.tmp.name)/"graphics",self.tmp.name,{})
        a=self.s.Application(None,"",Feeding(lambda *args:0),binding=self.b,graphics=g)
        a.peer=self.a.peer
        control=next(c for c in a.chars if c.role=="graphics_control")
        status=next(c for c in a.chars if c.role=="graphics_status")
        self.assertIn("encrypt-authenticated-write",control.flags)
        with self.assertRaises(self.s.NotPermitted):
            control.WriteValue(bytes([1,1,1,0,1,0,0,0,0]),{"device":"/peer2"})
        control.WriteValue(bytes([1,1,1,0,1,0,0,0,0]),{"device":"/peer1"})
        self.assertEqual(bytes(status.ReadValue({"device":"/peer1"}))[4],1)

    def test_ecology_owner_only(self):
        from services.ecology_settings import EcologySettings
        settings=EcologySettings(Path(self.tmp.name)/"ecology",self.tmp.name)
        a=self.s.Application(None,"",Feeding(lambda *args:0),binding=self.b,ecology_settings=settings)
        a.peer=self.a.peer
        control=next(c for c in a.chars if c.role=="ecology_control")
        status=next(c for c in a.chars if c.role=="ecology_status")
        with self.assertRaises(self.s.NotPermitted):
            control.WriteValue(bytes([1,1,2,2,2,0,0,0,0]),{"device":"/peer2"})
        control.WriteValue(bytes([1,1,2,2,2,0,0,0,0]),{"device":"/peer1"})
        self.assertEqual(bytes(status.ReadValue({"device":"/peer1"}))[4],1)


    def test_detached_owner_member_and_revocation_policy(self):
        from services.lan import Tickets
        a=self.a
        a.lan=types.SimpleNamespace(tickets=Tickets())
        owner="public:"+self.peers["/peer1"]["Address"]
        member="public:"+self.peers["/peer2"]["Address"]
        token=a.lan.tickets.issue("/peer1",owner,independent=True)
        self.peers["/peer1"]["Connected"]=False
        a.disconnected("/peer1")
        self.assertEqual(a.lan.tickets.resolve(token),("/peer1",owner))
        a.authorize_lan("/peer1",owner,"scene_control")
        self.assertEqual(a.transaction_owner,owner)
        with self.assertRaises(self.s.NotPermitted):
            a.authorize({"device":"/peer1"},"control")
        with self.assertRaises(self.s.NotPermitted):
            a.authorize_lan("/peer2",member,"device_control")
        a.disconnected("/peer1")
        a.authorize_lan("/peer2",member,"device_control",passive=True)
        self.assertIsNone(a.active_path)
        with self.assertRaises(self.s.NotPermitted):
            a.authorize_lan("/peer2",member,"scene_control")
        self.peers["/peer1"]["Paired"]=False
        with self.assertRaises(self.s.NotPermitted):
            a.authorize_lan("/peer1",owner,"device_control")
        with self.assertRaises(ValueError):
            a.lan.tickets.resolve(token)

    def test_creator_authorization_actual_gatt_dispatch(self):
        from services.ota import OTA,HEADER,CREATOR_CHUNK,CREATOR_COMMIT,CREATOR_REVOKE,ACK_FRAME,OK
        ota=OTA(Path(self.tmp.name)/"ota",binding=self.b)
        self.addCleanup(ota.close)
        a=self.s.Application(None,"",Feeding(lambda *args:0),binding=self.b,ota=ota)
        a.peer=self.a.peer
        info=next(c for c in a.chars if c.role=="info")
        control=next(c for c in a.chars if c.role=="ota_control")
        status=next(c for c in a.chars if c.role=="ota_status")
        self.assertTrue(bytes(info.ReadValue({"device":"/peer1"}))[1]&2)
        self.assertIn("encrypt-authenticated-write",control.flags)
        key=bytes(range(1,33))
        with self.assertRaises(self.s.NotPermitted):
            control.WriteValue(HEADER.pack(1,CREATOR_CHUNK,5)+bytes([0])+key[:13],{"device":"/peer2"})
        for offset in (0,13,26):
            control.WriteValue(HEADER.pack(1,CREATOR_CHUNK,5)+bytes([offset])+key[offset:offset+13],{"device":"/peer1"})
            self.assertEqual(ACK_FRAME.unpack(bytes(status.ReadValue({"device":"/peer1"})))[3],OK)
        control.WriteValue(HEADER.pack(1,CREATOR_COMMIT,5),{"device":"/peer1"})
        self.assertEqual(ACK_FRAME.unpack(bytes(status.ReadValue({"device":"/peer1"})))[3],OK)
        owner="public:"+self.peers["/peer1"]["Address"]
        self.assertEqual(self.b.creator_key(owner),key)
        control.WriteValue(HEADER.pack(1,CREATOR_REVOKE,6),{"device":"/peer1"})
        self.assertIsNone(self.b.creator_key(owner))
