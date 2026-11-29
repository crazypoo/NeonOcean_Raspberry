# Phase 03 resource pack setup (Pi 4B)

## Supported scope

Data-only creature packs using existing renderer shapes and simulation fields. The resource registry is separate from life state; no restart of the Godot engine is required to apply a new registry revision. Existing individuals retain IDs, position, satiety and other currently implemented fields. First activation creates up to the declared count within 100 visible creatures; changing count on update does not delete or duplicate existing individuals. Deactivation removes catalog availability but living individuals remain until the world is restarted or later explicitly removed. Persistent life/world state belongs to a later phase. The local registry is trusted service-owned data. No engine binary update, scene package, custom geometry, scripts, or key rotation protocol in this milestone.

## Create a development signing key on your Mac or trusted build machine

OpenSSL 3 recommended; use openssl from Homebrew if the system CLI lacks Ed25519.
```sh
mkdir -p "$HOME/.neonocean-signing"
chmod 700 "$HOME/.neonocean-signing"
umask 077
openssl genpkey -algorithm ED25519 -out "$HOME/.neonocean-signing/dev.key"
openssl pkey -in "$HOME/.neonocean-signing/dev.key" -pubout -out "$HOME/.neonocean-signing/dev.pem"
python3 -m tools.build_neonpack packages/examples/rainbow_fish.json /tmp/rainbow_fish.neonpack \
  --private-key "$HOME/.neonocean-signing/dev.key" \
  --public-key "$HOME/.neonocean-signing/dev.pem" --version 1.0.0
```
Builder/verifier currently require POSIX Python and OpenSSL. Keep the private key only on the build machine. Copy only the public PEM and package to the Pi, using a trusted channel; never commit keys.

Package exact ZIP entries: manifest.json, creature.json, signature.bin (raw 64-byte Ed25519 signature). Signature is over exact manifest bytes. Manifest includes schemaVersion=1, packageType=creature, speciesId, packageVersion, minEngineVersion, dependencies map (species ID -> minimum version), files map (creature.json -> SHA-256 lowercase hex). ZIP extra entries, duplicates, symlinks, encrypted files, unsupported shapes or fields, invalid IDs, builtin override, invalid signature/hash and incompatible engine/dependencies are rejected. Archive <=256 KiB, each member <=16 KiB. No filesystem extraction. Up to 64 installed species, four retained versions each; new versions strictly increasing, explicit selection for rollback. Retention purge and dependency-aware deletion will be added later; inactive retained versions remain for rollback. 512 KiB registry cap.

## Local installation smoke test without phone

On Pi install openssl (in addition to Phase 02 dependencies). Stop the BLE service before using the offline mutating CLI. Keep Godot open with the same resource root to see live update.
```sh
export NEONOCEAN_OTA_ROOT="$HOME/.local/share/neonocean/ota"
godot --path godot
```
In a second terminal, after transferring the files and setting the same root:
```sh
export NEONOCEAN_OTA_ROOT="$HOME/.local/share/neonocean/ota"
python3 -m tools.ota_local --root "$NEONOCEAN_OTA_ROOT" install /tmp/rainbow_fish.neonpack --public-key "$HOME/.neonocean-signing/dev.pem"
python3 -m tools.ota_local --root "$NEONOCEAN_OTA_ROOT" list
```
Within roughly one second of a valid registry revision the renderer should show four pink rainbow fish, if capacity permits. The Godot terminal logs applied revision. Use a newly signed 1.1.0 version with changed color to test update, then select 1.0.0:
```sh
python3 -m tools.ota_local --root "$NEONOCEAN_OTA_ROOT" select rainbow_fish 1.0.0
```
This is a hardware acceptance procedure, not a recorded result.

## BLE OTA preview

Follow BLE_SETUP.md for paired phone identity. Set:
```sh
export NEONOCEAN_PHONE_ADDRESS="AA:BB:CC:DD:EE:FF"
export NEONOCEAN_OTA_PUBLIC_KEY="$HOME/.neonocean-signing/dev.pem"
export NEONOCEAN_OTA_ROOT="$HOME/.local/share/neonocean/ota"
bash deployment/run_ble_preview.sh
```
Use actual address and key path. Use a scripted GATT central or future mobile App following OTA_PROTOCOL_V1.md, including catalog browsing and selecting any retained species version. Test BEGIN/DATA/QUERY/VERIFY/INSTALL, disconnect mid-transfer and reconnect, wrong key/hash, rollback, feeding priority. Staging files and registry are in the configured root, on local persistent storage. Keep the same root after restart. If key is unset OTA GATT is not registered; feeding remains enabled. Do not expose local service ports or allow arbitrary pairing.

## Automated checks
```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q services tools tests
godot --headless --path godot --script res://tests/resource_catalog_test.gd
godot --headless --path godot --script res://tests/simulation_test.gd
godot --headless --path godot --script res://tests/feeding_ipc_test.gd
```
Power-loss recovery uses fsync of staged bytes and atomic registry replacement plus directory fsync. This is a design guarantee under normal POSIX filesystem semantics, not a physical power-loss test. Test actual Pi storage and VNC before closing Phase 03.

## Phase 04 compatibility
Engine resource capability is 1.1.0 for the 14 additional shape IDs; the builder writes the required minimum version for new shapes. Legacy shape packages remain compatible. Newly bundled IDs are reserved; a pre-Phase-04 custom resource with the same ID is shadowed (not deleted). Rename/re-sign such a package with a new ID if needed. Registry data remains intact. No new executable fields.

### Phone-created resource packs (manual provisioning)
In the iOS Resource OTA creator, share the Ed25519 public PEM. Copy only that public text to a file readable by the BLE service, for example `$HOME/.config/neonocean/creator-public.pem`. Verify its origin with the device owner. Set `NEONOCEAN_OTA_CREATOR_PUBLIC_KEY` to the absolute path in `~/.config/neonocean/engine.env` when using the user service (or export it before a preview launch); retain the existing `NEONOCEAN_OTA_PUBLIC_KEY`. Restart the BLE service. The creator key is optional and independent of software OTA. Remove this setting and restart to stop accepting future packages signed by that key. Do not copy any private signing key. Installing a creature package with `count: 0` makes the species available without spawning founders; add individuals separately using live population management.

## NEON-LIFE-001–010 owner creator authorization
Managed owner binding automatically enables resource OTA with its persistent resource root even without an official resource PEM. Official resource trust is optional and independent from software OTA. Authenticated owner BLE control opcodes 25/26/27 stage 32 Ed25519 raw public bytes (offset byte, 1–13 bytes per frame), commit and revoke. Single owner key in binding SQLite; identical registration is idempotent; replacing a different key requires explicit revoke. Member/legacy registration denied. No keys from archives; signature still checked on verify and install. Rotation blocked during active transfer; local reset waits for worker and clears transfer/owner trust. Existing installed data is retained; revoke does not uninstall. Manual official/creator PEM configuration remains optional local trust. BLE control and authenticated LAN data upload retain original framing. First authorization uses the bonded owner session, not archive-supplied trust; actual signature proves key possession. Real hardware verification pending.

Managed owner mode intentionally ignores the old manually configured creator PEM, so revocation cannot silently fall back to that key. Official PEM stays a separate optional trust anchor. Explicit revoke discards a receiving/verified/failed staged transfer (not installed resources); active verify/install workers must finish first. A fresh upload requires parent approval and a newly authorized phone key. Never configure the phone creator PEM as the official trust anchor.
