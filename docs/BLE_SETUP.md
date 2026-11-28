# BLE setup

See [BLE_UX.md](BLE_UX.md) for consumer binding and [BINDING_PROTOCOL_V1.md](BINDING_PROTOCOL_V1.md) for the phone contract. No MAC configuration is needed in normal mode.

Install `sudo apt install bluez python3-dbus python3-gi`, then `sudo systemctl enable --now bluetooth`. From graphical desktop run `bash deployment/run_ble_preview.sh` without NEONOCEAN_PHONE_ADDRESS. The user must have permission to register a default BlueZ agent; distro-specific policies need real-device verification. Do not run the graphical application as root. OTA remains optional and requires a trusted public key. Old explicit NEONOCEAN_PHONE_ADDRESS enables the legacy development-only mode; remove it from environment and engine.env to use consumer binding.
