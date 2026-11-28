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
