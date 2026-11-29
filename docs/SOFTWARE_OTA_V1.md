# Software OTA V1 (separate from data-only creature/scene OTA)

Owner-only BLE software update. Pi uses its own Internet connection to fetch one signed ZIP from a locally configured HTTPS URL. No phone-supplied URL, shell command, executable byte stream or sudo. This updates only NeonOcean application files; not Raspberry Pi OS, kernel, Mesa, Godot binary or the stable bootstrap. Offline phone-to-Pi software file transfer is not implemented.

## GitHub Releases (default)
The public repository crazypoo/NeonOcean_Raspberry is the release source. Stable asset URL:
`https://github.com/crazypoo/NeonOcean_Raspberry/releases/latest/download/neonocean-release.zip`

The stable bootstrap defaults to that URL and the absolute path resolved from `$HOME/.config/neonocean/software-public.pem`. No manual engine.env entries are required for this default. Locally configured overrides are still supported. Never download a new public key automatically: this would allow replacing the trust anchor along with the software.

### One-time signing setup on the trusted Mac
Run `bash tools/provision_software_signing.sh` in the repository. Keep the generated private key under ~/.config/neonocean-signing (outside the repository). Review and commit only deployment/keys/software-public.pem. Set GitHub Actions repository secret NEONOCEAN_SOFTWARE_SIGNING_KEY with the printed gh command, from the Mac. Do not paste the private key into chat, commit it, or copy it to the Pi. Back up the key securely. Do not replace it if a key already exists.

### Publish a release
After reviewing and testing the target commit, create and push a unique tag e.g. `software-v1.3.0-b1`. The tag-triggered workflow checks increasing build, runs Python tests, verifies the private key matches the tracked public key, signs and publishes neonocean-release.zip to GitHub Releases. Keep the latest Release pointing to a software release with this asset. Tag only trusted reviewed commits; protect release tags and signing secret access. Increment the build for every subsequent release. The workflow has not published an asset until the key and secret are configured and a tag is pushed.

### Pi provisioning
Stop the running aquarium and pull the reviewed commit including the public key. Run `bash deployment/install_user_service.sh`; it copies the repository public key into the stable trust location only if absent, and installs the user-mode bootstrap. A mismatched existing key is preserved, not rotated. Without a pinned key the software OTA service stays disabled. Enable neonocean-ble.service in the graphical session; no legacy NEONOCEAN_PHONE_ADDRESS. Manual run_ble_preview.sh remains usable but does not advertise Software Service because it lacks the stable launcher. The original checkout is build 0 until the first signed installation.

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

## Native extension packaging (PI-PERF-079)
The release workflow builds on Linux ARM64 from the exact tagged source and pinned godot-cpp 4.3 commit, runs native scalar/NEON and Godot parity/stress tests, then signs the generated extension descriptor and ARM64 ELF shared object together with all application files. The private signing key is not available during build/test. The normal software manifest verifies their SHA-256; no external binary is downloaded or compiled by Pi during OTA. Release targets 64-bit Linux Raspberry Pi OS compatible with the ARM64 runner's glibc (current Debian 13 supported by design; older OS ABI compatibility requires testing). Godot remains 4.3; native extension ABI/API 1. If testing a checkout before first software OTA, use deployment/build_native.sh locally or the native CI artifact matching the exact commit and architecture. NEONOCEAN_NATIVE=0 disables calls into native code; it is not a guarantee of recovery from a broken binary already loaded by Godot. Stable bootstrap preflight/rollback remains authoritative. Native module never modifies world database format.

Graphics settings live outside release slots at the persistent graphics root; software updates must maintain schema 1 compatibility. Native motion API 2 adds optional methods, prior API 1 remains accepted by script. See GRAPHICS_PROTOCOL_V1.md.

## Coordinated world DB rollback
The stable launcher must be reinstalled locally before use. It acquires master supervisor/world locks and every manifest-listed engine lock; takes SQLite backups of all world databases (maximum eight) before publishing the trial journal; records existence and SHA-256 for each. On rollback it validates the complete world set, all hashes and SQLite quick_check before changing any DB. The durable journal remains during restoration, so a crash can repeat the whole restore before launch. No single-world recovery of a multi-world trial using an older journal. This covers world databases (including migration receipts and lineage archives), not a general backup of preferences, resources, or device binding. No guarantee against physical storage loss or unsupported manual DB edits.
