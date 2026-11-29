import unittest
from services.lan import Tickets,validate_request
class LANTests(unittest.TestCase):
    def test_ticket_bound_and_expired(self):
        now=[0]
        t=Tickets(lambda:now[0])
        a=t.issue("/a","owner")
        self.assertEqual(t.issue("/a","owner"),a)
        self.assertEqual(t.resolve(a),("/a","owner"))
        t.revoke("/a")
        with self.assertRaises(ValueError): t.resolve(a)
        b=t.issue("/a","member")
        now[0]=601
        with self.assertRaises(ValueError): t.resolve(b)
    def test_read_allowlist(self):
        self.assertEqual(validate_request("device",b'{"op":"status"}'),{"op":"status"})
        self.assertEqual(validate_request("scene",b'{"op":"population_list"}'),{"op":"population_list"})
        for endpoint,op in (("scene","population_add"),("scene","activate"),("device","feeding"),("software","install")):
            with self.assertRaises(ValueError):
                validate_request(endpoint,('{"op":"'+op+'"}').encode())


    def test_real_tls_roundtrip(self):
        import hashlib
        import http.client
        import json
        import ssl
        import tempfile
        from services.lan import LAN
        calls=[]
        def dispatch(token,endpoint,cmd):
            calls.append((token,endpoint,cmd))
            if token!=b"x"*32:
                raise PermissionError("unauthorized")
            return {"revision":0,"data":{"ok":True}}
        with tempfile.TemporaryDirectory() as runtime:
            lan=LAN(runtime,dispatch)
            try:
                ctx=ssl._create_unverified_context()
                def request(token,op):
                    conn=http.client.HTTPSConnection("127.0.0.1",lan.server.server_port,context=ctx,timeout=4)
                    try:
                        conn.connect()
                        self.assertEqual(hashlib.sha256(conn.sock.getpeercert(binary_form=True)).digest(),lan.pin)
                        conn.request("POST","/v1/device",json.dumps({"op":op}),{"Authorization":"Bearer "+token.hex(),"Content-Type":"application/json"})
                        response=conn.getresponse()
                        return response.status,response.read()
                    finally:
                        conn.close()
                self.assertEqual(request(b"y"*32,"status")[0],403)
                code,body=request(b"x"*32,"status")
                self.assertEqual(code,200)
                self.assertEqual(json.loads(body),{"revision":0,"data":{"ok":True}})
                self.assertEqual(request(b"x"*32,"feeding")[0],503)
                self.assertEqual(len(calls),2)
            finally:
                lan.close()


    def test_write_envelope_and_duplicate_fence(self):
        import json
        from services.lan import WriteReceipts
        envelope={"requestId":"00000000-0000-4000-8000-000000000001","command":{"op":"activate","id":"seabed","revision":0}}
        self.assertEqual(validate_request("scene-write",json.dumps(envelope).encode()),envelope)
        receipts=WriteReceipts()
        calls=[]
        def action(command):
            calls.append(command)
            return {"revision":1}
        self.assertEqual(receipts.execute("owner",envelope,action),{"revision":1})
        self.assertEqual(receipts.execute("owner",envelope,action),{"revision":1})
        self.assertEqual(len(calls),1)
        changed=dict(envelope,command=dict(envelope["command"],id="classic"))
        with self.assertRaises(ValueError):
            receipts.execute("owner",changed,action)
        failed=dict(envelope,requestId="00000000-0000-4000-8000-000000000002")
        def fail(command):
            raise OSError("uncertain")
        with self.assertRaises(OSError):
            receipts.execute("owner",failed,fail)
        with self.assertRaises(ValueError):
            receipts.execute("owner",failed,action)
        self.assertEqual(len(calls),1)
        for op in ("feeding","install","status"):
            with self.assertRaises(ValueError):
                validate_request("scene-write",json.dumps(dict(envelope,command={"op":op})).encode())


    def test_resource_chunk_wire_and_resume(self):
        import struct
        import tempfile
        from pathlib import Path
        from services.lan import parse_chunk
        from services.ota import OTA,ACK_FRAME,BEGIN_FRAME,BEGIN,OK,OFFSET,STATE
        payload=b"a"*32768
        self.assertEqual(parse_chunk(struct.pack("<II",7,0)+payload),(7,0,payload))
        with self.assertRaises(ValueError): parse_chunk(b"short")
        with self.assertRaises(ValueError): parse_chunk(struct.pack("<II",7,0)+b"a"*65537)
        with tempfile.TemporaryDirectory() as root:
            ota=OTA(Path(root),Path(root)/"unused.pem")
            try:
                ota.handle("owner",BEGIN_FRAME.pack(1,BEGIN,7,65536))
                reply=ota.append_data("owner",7,0,payload)
                self.assertEqual(ACK_FRAME.unpack(reply)[3],OK)
                self.assertEqual(ota.offset(),32768)
                self.assertEqual(ota.append_data("owner",7,0,payload),reply)
                self.assertEqual(ACK_FRAME.unpack(ota.append_data("owner",7,0,b"b"*32768))[3],OFFSET)
                self.assertEqual(ACK_FRAME.unpack(ota.append_data("other",7,32768,payload))[3],STATE)
                self.assertEqual(ACK_FRAME.unpack(ota.append_data("owner",7,32768,payload))[3],OK)
                self.assertEqual(ota.offset(),65536)
            finally:
                ota.close()

    def test_settings_closed_wire(self):
        import json
        self.assertEqual(validate_request("settings",b'{"kind":"graphics"}'),{"kind":"graphics"})
        self.assertEqual(validate_request("settings",b'{"kind":"combat","frame":"01010200000000"}')["frame"],bytes.fromhex("01010200000000"))
        for payload in ({"kind":"software-status","frame":"0102"},{"kind":"feeding"},{"kind":"graphics","frame":"zz"*9},{"kind":"combat","frame":"00"}):
            with self.assertRaises(ValueError): validate_request("settings",json.dumps(payload).encode())

    def test_independent_ticket_disconnect_and_revocation(self):
        from services.lan import Tickets
        now=[0]; tickets=Tickets(lambda:now[0])
        token=tickets.issue("/a","owner",independent=True)
        tickets.disconnect("/a")
        self.assertEqual(tickets.resolve(token),("/a","owner"))
        tickets.revoke_identity("owner")
        with self.assertRaises(ValueError): tickets.resolve(token)
        self.assertFalse(tickets.independent("/a"))
        token=tickets.issue("/a","owner",independent=True)
        now[0]=601
        with self.assertRaises(ValueError): tickets.resolve(token)
