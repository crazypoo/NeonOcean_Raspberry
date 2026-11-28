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
