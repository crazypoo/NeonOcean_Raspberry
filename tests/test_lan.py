import unittest
from services.lan import Tickets,validate_request
class LANTests(unittest.TestCase):
    def test_live_capabilities_only(self):
        self.assertEqual(validate_request("live",b'{"op":"capabilities","version":1}'),{"op":"capabilities","version":1})
        for raw in (b'{"op":"start","version":1}',b'{"op":"capabilities","version":true}',b'{"op":"capabilities","version":1.0}',b'{"op":"capabilities","version":2}',b'{"op":"capabilities","version":1,"extra":0}',b'[]',b'{"op":"capabilities","version":1,"version":1}'):
            with self.assertRaises(ValueError):
                validate_request("live",raw)
        with self.assertRaises(ValueError):
            validate_request("device",b'{"op":"capabilities","version":1}')

    def test_live_http_validation_reports_safe_error(self):
        import http.client, json, ssl, tempfile
        from services.lan import LAN
        calls=[]
        def dispatch(token,endpoint,cmd):
            calls.append(endpoint)
            raise PermissionError("sensitive internal detail")
        with tempfile.TemporaryDirectory() as runtime:
            lan=LAN(runtime,dispatch)
            try:
                def request(payload):
                    conn=http.client.HTTPSConnection("127.0.0.1",lan.server.server_port,
                        context=ssl._create_unverified_context(),timeout=4)
                    try:
                        conn.request("POST","/v1/live",json.dumps(payload),
                            {"Authorization":"Bearer "+"ab"*32,"Content-Type":"application/json"})
                        response=conn.getresponse()
                        return response.status,json.loads(response.read())
                    finally:
                        conn.close()
                status,body=request({"op":"offer","version":1,"sessionId":"00000000-0000-4000-8000-000000000001","sdp":"secret"})
                self.assertEqual(status,400)
                self.assertEqual(body,{"error":"sdp_single_video_required","phase":"validation"})
                self.assertEqual(calls,[])
                status,body=request({"op":"capabilities","version":1})
                self.assertEqual(status,403)
                self.assertEqual(body,{"error":"authorization_or_session_denied","phase":"capabilities"})
            finally:
                lan.close()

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
    def test_scoped_settings_cannot_write_through_read_endpoint(self):
        import json,uuid
        read={"op":"world_setting","kind":"mode"}
        write=dict(read,frame="01010100000000",worldId="legacy",worldEpoch=1)
        self.assertEqual(validate_request("scene",json.dumps(read).encode()),read)
        with self.assertRaises(ValueError): validate_request("scene",json.dumps(write).encode())
        envelope={"requestId":str(uuid.uuid4()),"command":write}
        self.assertEqual(validate_request("scene-write",json.dumps(envelope).encode()),envelope)
        with self.assertRaises(ValueError): validate_request("scene-write",json.dumps(dict(envelope,command=read)).encode())

    def test_strict_json_and_body_limit(self):
        for raw in (b'{"op":"status","op":"info"}',b'{"op":"status","n":NaN}',b'{"op":"status","n":1e9999}',b'{"op":"status"}'+b' '*16384):
            with self.assertRaises(ValueError): validate_request("device",raw)
        with self.assertRaises(ValueError): validate_request("settings",b'{"kind":"mode"}'+b' '*16384)
        with self.assertRaises(ValueError): validate_request("scene-write",b' '*17000)
    def test_detached_ticket_revoked_by_identity(self):
        t=Tickets()
        token=t.issue("/phone","member",True)
        t.disconnect("/phone")
        self.assertEqual(t.resolve(token),("/phone","member"))
        t.revoke_identity("member")
        with self.assertRaises(ValueError): t.resolve(token)

    def test_read_allowlist(self):
        self.assertEqual(validate_request("device",b'{"op":"status"}'),{"op":"status"})
        self.assertEqual(validate_request("scene",b'{"op":"population_list"}'),{"op":"population_list"})
        for endpoint,op in (("scene","population_add"),("scene","population_policy"),("scene","activate"),("device","feeding"),("software","install")):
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

    def test_mesh_cache_mutations_are_scene_write_only(self):
        import json
        import uuid
        revoke={"op":"mesh_content_revoke","requestId":str(uuid.uuid4()),"revision":0,"contentHash":"a"*64}
        sweep={"op":"mesh_cache_sweep","requestId":str(uuid.uuid4()),"revision":0}
        for command in (revoke,sweep):
            envelope={"requestId":str(uuid.uuid4()),"command":command}
            self.assertEqual(validate_request("scene-write",json.dumps(envelope).encode()),envelope)
            with self.assertRaises(ValueError):
                validate_request("scene",json.dumps(command).encode())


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


    def test_detached_ticket_does_not_leak_to_reused_path(self):
        from services.lan import Tickets
        t=Tickets()
        old=t.issue("/a","owner",independent=True)
        new=t.issue("/a","different")
        self.assertFalse(t.independent("/a"))
        with self.assertRaises(ValueError): t.resolve(old)
        self.assertEqual(t.resolve(new),("/a","different"))
        t.disconnect("/a")
        with self.assertRaises(ValueError): t.resolve(new)

    def test_authenticated_websocket_snapshot(self):
        import base64,hashlib,json,socket,ssl,struct,tempfile
        from services.lan import LAN
        def dispatch(token,endpoint,command):
            if token!=b"x"*32: raise PermissionError("denied")
            self.assertEqual(endpoint,"events")
            return {"revision":0,"data":{"population":7}}
        with tempfile.TemporaryDirectory() as runtime:
            lan=LAN(runtime,dispatch)
            try:
                # Local ephemeral test cert: explicitly check exact DER hash before sending bearer.
                ctx=ssl._create_unverified_context()
                with ctx.wrap_socket(socket.create_connection(("127.0.0.1",lan.server.server_port),timeout=4),server_hostname="localhost") as sock:
                    self.assertEqual(hashlib.sha256(sock.getpeercert(binary_form=True)).digest(),lan.pin)
                    key=base64.b64encode(b"a"*16).decode()
                    req=("GET /v1/events HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: "+key+"\r\nAuthorization: Bearer "+(b"x"*32).hex()+"\r\n\r\n")
                    sock.sendall(req.encode())
                    with sock.makefile("rb") as stream:
                        self.assertIn(b"101",stream.readline())
                        headers={}
                        while True:
                            line=stream.readline()
                            if line==b"\r\n": break
                            k,v=line.decode().split(":",1);headers[k.lower()]=v.strip()
                        expected=base64.b64encode(hashlib.sha1((key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
                        self.assertEqual(headers["sec-websocket-accept"],expected)
                        first,size=stream.read(2)
                        self.assertEqual(first,129)
                        if size==126: size=struct.unpack("!H",stream.read(2))[0]
                        self.assertEqual(json.loads(stream.read(size))["data"]["population"],7)
                        sock.sendall(bytes([0x88,0x80])+b"abcd")
                        self.assertEqual(stream.read(2),bytes([0x88,0]))
            finally: lan.close()


    def test_legacy_ticket_cannot_inherit_detached_privilege(self):
        from services.lan import Tickets
        t=Tickets()
        old=t.issue("/a","owner")
        new=t.issue("/a","owner",independent=True)
        self.assertNotEqual(old,new)
        with self.assertRaises(ValueError): t.resolve(old)
        legacy=t.issue("/a","owner")
        self.assertNotEqual(new,legacy)
        self.assertFalse(t.independent("/a"))
        t.disconnect("/a")
        with self.assertRaises(ValueError): t.resolve(legacy)

    def test_bounded_parallel_tls_reads(self):
        import concurrent.futures,http.client,json,ssl,tempfile
        from services.lan import LAN
        def dispatch(token,endpoint,command):
            if token!=b"x"*32: raise PermissionError("denied")
            return {"revision":0,"data":{"ok":True}}
        with tempfile.TemporaryDirectory() as runtime:
            lan=LAN(runtime,dispatch)
            try:
                def request(index):
                    ctx=ssl._create_unverified_context()
                    c=http.client.HTTPSConnection("127.0.0.1",lan.server.server_port,context=ctx,timeout=8)
                    try:
                        c.connect()
                        import hashlib
                        if hashlib.sha256(c.sock.getpeercert(binary_form=True)).digest()!=lan.pin:
                            raise ValueError("pin")
                        c.request("POST","/v1/device",'{"op":"status"}',{"Authorization":"Bearer "+(b"x"*32).hex()})
                        r=c.getresponse()
                        return r.status,json.loads(r.read())
                    finally: c.close()
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    results=list(pool.map(request,range(32)))
                self.assertTrue(all(code==200 and body["data"]["ok"] for code,body in results))
            finally: lan.close()
