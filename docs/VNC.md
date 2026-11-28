# VNC development

1. Use Raspberry Pi OS 64-bit Desktop, enable SSH and VNC using sudo raspi-config.
2. Connect with a VNC viewer compatible with the installed server (WayVNC on Wayland where supported).
3. If no monitor is attached, configure a headless graphical output using the installed compositor/OS settings. VNC must display a graphical session, not a separate inaccessible framebuffer. A headless Godot process cannot show graphics.
4. Launch Godot from the VNC desktop terminal using the command in README.
5. F11 toggles full screen, F3 toggles debug FPS, click/Space feeds.

Start at 1280x720, then test 1920x1080 and actual display size. VNC encoding can lower visible FPS. Compare with direct display before claiming performance. Do not expose the VNC server directly to the public internet. Keep the aquarium running after viewer disconnect; session persistence depends on desktop/VNC configuration.
