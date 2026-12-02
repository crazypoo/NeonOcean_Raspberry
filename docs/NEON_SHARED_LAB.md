# SHARED laboratory transport (not production sharing)
This is an isolated Python peer service, not part of the aquarium supervisor, and has no access to world saves or resource mutation. Do not expose it to the Internet. Run under the ordinary desktop user. Use two test devices on an explicitly configured private IPv4 subnet, with OpenSSL 3 and optional avahi-utils. Do not copy private identity files.

1. On each device, use a new private identity root outside the repository:
       python3 -m services.shared_peer --root "$HOME/.local/share/neonocean-shared-lab" identity
   Exchange only the reported public PEM certificate over a separately trusted channel. Verify each device fingerprint out of band before supplying its certificate to the other device. On a Pi the identity namespace is tied to the board serial; the raw serial is never published. On a non-Pi lab host use a distinct root per peer.
2. Create a laboratory descriptor JSON on each device. The following values are a fixture, NOT automatically measured runtime versions:
       {"ocean":"atlantic","biome":"atlantic_shelf","engine":"lab","ledger":"lab","resourceDigest":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","mode":"pet","clockRatio":1}
3. Example syntax (replace address, subnet, port, certificate and descriptor paths with actual test values):
       python3 -m services.shared_peer --root "$HOME/.local/share/neonocean-shared-lab" serve --network 192.168.1.0/24 --address 192.168.1.10 --port 18543 --cert /path/to/peer-public.pem --descriptor /path/to/lab.json --advertise
       python3 -m services.shared_peer --root "$HOME/.local/share/neonocean-shared-lab" discover --network 192.168.1.0/24
       python3 -m services.shared_peer --root "$HOME/.local/share/neonocean-shared-lab" probe --network 192.168.1.0/24 --address 192.168.1.10 --port 18543 --cert /path/to/peer-public.pem --descriptor /path/to/lab.json
4. Test the wrong certificate, different ocean, duplicate/reordered heartbeat, disconnect and restart. Stop the lab listener with Ctrl+C. A successful probe verifies only guest handshake/descriptor/heartbeat, not remote creature rendering, automatic joining, ecological conservation, or genuine deployed descriptor correctness.

Regression command:
       python3 -m unittest discover -s tests -p 'test_shared*.py' -v

The intended default-on compatible-device product behavior remains a future milestone. Lab mode is intentionally not automatically launched by the supervisor. Trust provisioning, verified current runtime descriptor projection, actual mDNS discovery, production TLS session lifecycle, and physical two-device acceptance remain necessary. There is no mobile shared management UI or cross-device ecology writer in this milestone.
