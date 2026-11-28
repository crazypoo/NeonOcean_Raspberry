# BLE-UX implementation and acceptance

Normal installation: install BlueZ dependencies and enable bluetooth.service once during device provisioning. On VNC run `cd ~/NeonOcean_Raspberry; unset NEONOCEAN_PHONE_ADDRESS; bash deployment/run_ble_preview.sh`. Existing graphical services: stop standalone unit before enabling neonocean-ble.service; remove legacy address from engine.env. User service still depends on graphical login; OS image provisioning/autologin remains separate. Default boot configuration should enable BLE unit. Screen Add phone button/F2 opens 120s window; initial unowned startup automatically opens it. User enters system passkey then app claims. No command line for end-user binding after provisioning. Reset locally by two taps or F1 twice within 10s. Data unaffected.

| ID | Scope | Status |
|---|---|---|
|001|No required MAC|implemented; explicit legacy override|
|002|Persistent device UUID and name|implemented|
|003|BLE advertising at BLE service startup|implemented; unit enable at provisioning|
|004|BlueZ DisplayOnly agent|implemented; hardware policy/OS pairing pending|
|005|System passkey and bounded window|implemented|
|006|Godot pairing overlay/touch|implemented; visual acceptance pending|
|007|Binding service|implemented|
|008|SQLite authorization|implemented|
|009|Reconnection identity authorization|implemented Pi side; phone auto reconnect pending|
|010|Four phones, owner/member, single active lease|implemented|
|011|Member self-unbind and owner member removal|implemented|
|012|Local two-step reset/transfer of control|implemented, not world factory reset|
|013|Window/attempt limit/cooldown|implemented at app layer; SMP failures handled by BlueZ; restart resets transient limiter|
|014|BlueZ resolved bonded identity|implemented, RPA/path changes require hardware validation|
|015|Shared iOS/Android protocol|documented; mobile implementation pending|
|016|Automated regression and hardware checklist|automated tests added; hardware pending|

Security: authenticated encrypted GATT access, no code in BLE application payload, no unsolicited full status notification, app role gate independent of BlueZ Trusted. Single lease; no multi-controller concurrent writes. Pairing UI uses private supervisor runtime directory. BlueZ system pairing agent replaces default during service lifetime; dedicated appliance assumption. If agent registration fails, service fails closed rather than silently downgrade. Local reset clears app authorization, not resources, world or OS settings. Cannot promise full production security until actual BlueZ/iOS/Android integration. 

Migration from legacy manual pairing: if previously paired without the new authenticated passkey, remove the old bond on both devices once during developer testing, then bind again. Do not remove unrelated Bluetooth devices. The Pi uses a 120-second adapter PairableTimeout as an additional fail-safe if the application exits unexpectedly.
