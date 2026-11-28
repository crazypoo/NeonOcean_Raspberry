# Raspberry Pi V1.0 acceptance checklist

Status: development release candidate, not a production sign-off. Record Pi model, OS/Godot versions, display/backend, cooling/storage, test duration and logs.

- [ ] Pi 4B 8GB, 64-bit OS, GL Compatibility actual graphics startup.
- [ ] HDMI 1080p/720p, small 480x320 display if available; inspect aspect, glow, labels, VNC, fullscreen and keyboard/mouse.
- [ ] 73 default / 100 total entities with 180-pellet cap, 30 min per quality tier; record median and p95 frame time, CPU, GPU temperature, RAM and SD/SSD usage; target high/balanced 60 FPS or low 30 FPS, not a promised benchmark.
- [ ] 24-hour soak, record restart counts, RSS growth, DB size, save latency, population/lineage bounds, ecological behavior.
- [ ] Feed via real iOS/Android central (or scripted test central), reconnect during stream, ensure watchdog stops, cumulative receipt agrees; record end-to-end latency.
- [ ] OTA signed creature and scene, interruption/resume, wrong key, rollback, simultaneous feeding/scene query, restart BlueZ.
- [ ] Breeding, lineage, territory, scene schedule and UUID survive normal exit, SIGTERM, simulated kill and controlled power loss (use expendable test storage and backup).
- [ ] Verify backup restore and local reset in a separate test world.
- [ ] User-session service startup, display availability, child failure/heartbeat restart, logout/login, controlled stop.
- [ ] Local trusted release pointer switch and rollback; verify DB/schema compatibility and backup restore.
- [ ] Mobile protocol docs reviewed, app integration pending. No remote destructive commands.
- [ ] Review known limitations and confirm whether remaining features are release blockers before merging or tagging.

CI logs validate Linux headless behavior only. Do not mark hardware checks passed solely from CI.

- [ ] Consumer BLE: fresh unowned Pi advertises without MAC, iOS/Android system passkey prompt, claim, reboot/reconnect, reject Just Works, expired window, wrong passkey, competing phones, member permission, local unbind/transfer and stale bond cleanup. Verify read-based ACK throughput and BlueZ Agent authorization under actual user service.
