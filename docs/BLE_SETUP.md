# Pi 4B BLE preview

Use the graphical VNC desktop terminal. Install OS packages:
```sh
sudo apt update
sudo apt install bluez python3-dbus python3-gi
sudo systemctl enable --now bluetooth
```
Use the system python3 (not a venv lacking dbus/gi). Verify hci0 exists and is powered. Use the Raspberry Pi Bluetooth UI or bluetoothctl with an appropriate agent to pair the intended phone, verify its identity, and explicitly trust that device. Do not permanently leave discoverable or pairable enabled. Phone pairing behavior depends on OS; this milestone does not supply an app or provisioning UI. BlueZ system bus permissions vary; use an appropriately authorized local user/service, not root Godot.

In the repository:
```sh
export NEONOCEAN_PHONE_ADDRESS='AA:BB:CC:DD:EE:FF' # replace with paired identity
bash deployment/run_ble_preview.sh
```
Optionally set GODOT_BIN=godot4 or an absolute executable path. The launcher creates a fresh IPC token, starts the BLE service and Godot. If BLE registration fails, Godot remains usable locally; inspect terminal logs. For independent Godot preview use godot --path godot (IPC disabled). The launcher is a dev utility, not final systemd deployment.

Use a BLE GATT test client supporting hex writes, notifications and pairing. Connect to NeonOcean, subscribe status, read Info, send BEGIN then STREAM/END per BLE_PROTOCOL_V1.md; use fresh random session IDs and send valid packets within 500 ms. Verify ACK counts and visible particles in VNC. Test duplicate, dropped packet, wrong phone, engine unavailable, timeout, disconnect and reconnect. For manual slow testing use a scripted BLE central or short batches rather than extending production watchdog. A real mobile app is a separate milestone.

Tests:
```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q services tests
godot --headless --path godot --script res://tests/feeding_ipc_test.gd
godot --headless --path godot --script res://tests/simulation_test.gd
```
No hardware measurements are claimed. Capture BlueZ logs, ACK and VNC evidence on the actual Pi before closing Phase 02.
