# Software OTA V1 (separate from data-only creature/scene OTA)

Owner-only BLE software update. Pi uses its own Internet connection to fetch one signed ZIP from a locally configured HTTPS URL. No phone-supplied URL, shell command, executable byte stream or sudo. This updates only NeonOcean application files; not Raspberry Pi OS, kernel, Mesa, Godot binary or the stable bootstrap. Offline phone-to-Pi software file transfer is not implemented.

## One-time provisioning

Stop the current aquarium, pull the new branch, run deployment/install_user_service.sh. This installs the stable bootstrap.py outside the application release directory, and points the graphical user service at that bootstrap. Existing current symlink remains unchanged; initial unmanaged checkout has software build 0. New release numbers must increase; choose a unique positive 32-bit build number. Keep the signing private key OFF the Pi and mobile app.

On a trusted release computer, generate a separate Ed25519 software signing key:
```sh
openssl genpkey -algorithm ED25519 -out software-private.pem
chmod 600 software-private.pem
openssl pkey -in software-private.pem -pubout -out software-public.pem
python3 -m tools.build_software_bundle --ref HEAD --key software-private.pem --build 1 --version 1.3.0 --output neonocean-release.zip
```
Upload the signed ZIP to your HTTPS release hosting, e.g. a public GitHub Release asset or your own HTTPS server. Configure a stable latest asset URL that serves the ZIP directly, not HTML. No release hosting, private key, public key or actual published binary is provisioned by this implementation.

Copy only software-public.pem to Pi ~/.config/neonocean/software-public.pem. Add absolute key path and your real HTTPS asset URL to ~/.config/neonocean/engine.env:
```ini
NEONOCEAN_SOFTWARE_PUBLIC_KEY=/home/your-user/.config/neonocean/software-public.pem
NEONOCEAN_SOFTWARE_URL=https://your-release-host/neonocean-release.zip
```
Enable neonocean-ble.service as graphical user. Do not set legacy NEONOCEAN_PHONE_ADDRESS. Manual run_ble_preview.sh remains usable but does not advertise Software Service because it lacks the stable launcher. Use systemd --user for OTA testing. No OS driver changes.

## GATT contract

Service 8d7e0050-6b5a-4c99-a110-4e454f4e0001. Control 0051 authenticated encrypted write with response; Status 0052 authenticated encrypted read. Suffix same as other services. Feeding Info bit5=32 signals availability. Owner only; member and legacy MAC mode cannot use this service.
- Write [1,1] CHECK: starts bounded async HTTPS download and verifies signed archive. Poll status.
- Write [1,2] INSTALL: requires AVAILABLE. Reject during active feeding, resource OTA or scene transaction. Queues save and restart; after 1 second blocks further writes and stops the engine normally. Disconnect expected. Reconnect by stable Binding Info UUID and read status. No automatic install on CHECK.
- Status 16-byte little endian struct <BBBBIII: protocol=1, phase, error, reserved=0, currentBuild, candidateBuild, highestSeenBuild.
- Phase: 0 idle, 1 checking/downloading/verifying, 2 available, 3 queued, 4 installing/preflight, 5 trial, 6 installed, 7 failed, 8 rolled back, 9 up to date (also rejected older signed build).
- Error: 0 none, 1 check/download/signature failure, 2 activation/preflight failed, 3 trial rollback, 4 interrupted update before activation. GATT rejection indicates command not accepted, not success. No fine-grained byte progress yet. Status survives restart.
- Mobile flow: check -> poll -> show current/candidate build -> explicit install -> reconnect with backoff (allow several minutes for preflight/rollback) -> verify same device ID and installed build. iOS and Android UI implementation remains separate.

## Activation and recovery

Archive signed canonical manifest contains build, version, architecture, launcherAPI=1, worldSchema=2 and SHA256 of every file. Pinned Ed25519 verification before extraction, max 32MiB ZIP/64MiB expanded/2048 files, no symlinks/path traversal, only application godot/services/deployment paths. Stable launcher re-verifies bundle after engine flush marker. Isolated headless smoke and Python compile; lock world; SQLite backup; journal old/new pointer; atomic current symlink swap; start new version. Commit after at least 20s supervisor health, BLE registration and a successful new world save (normally at ~30s); deadline 75s. Failure before commit restores prior app and world DB backup. Power interruption during trial also rolls back on next bootstrap startup, unless durable commit marker exists. Current/previous slots retained; older successful slots pruned. No automatic downgrade/retry of a rejected build; publish a newer signed build. Resource, scene and binding schemas must remain backward-compatible across releases; only world DB is backed up by this flow. Once committed, later crashes are supervised normally, not automatically rolled back.

Acceptance pending: real hosting/key provisioning, actual phone CHECK/INSTALL and reconnection, real Pi update with signed release, failure injection/power loss, disk-full, long-term health, BLE/scene/data compatibility. CI tests signature, path, tampering, replay, activation preflight, backup/rollback and authorization; no real download/publication by CI.
