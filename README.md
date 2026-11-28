# NeonOcean Raspberry Pi

Raspberry Pi 4B (8 GB), Godot 4.3+ Compatibility renderer, Raspberry Pi OS 64-bit Desktop.
This is the first development milestone, not the complete V1.0 ecosystem.

## Run on Pi / Mac
Install a Godot 4 ARM64 build appropriate for the OS. On Raspberry Pi OS Desktop enable VNC with raspi-config, connect to the graphical desktop, and run from its terminal:
```sh
git clone https://github.com/crazypoo/NeonOcean_Raspberry.git
cd NeonOcean_Raspberry
git switch feature/pi-foundation # only until PR is merged
godot --path godot
```
Use the actual Godot executable name/path (e.g. godot4) if different. No Python dependencies are needed for this milestone. The application defaults to a 1280x720 logical canvas and scales to the window.

- Left click: drop food at pointer X from the top.
- Space: drop food in the middle.
- F11: toggle fullscreen/windowed.
- F3: toggle debug FPS.
- Esc: leave fullscreen; in windowed mode quit.

VNC must share a running graphical session with a usable OpenGL renderer. Godot --headless is for simulation tests, not viewing animation. For headless Pi with no monitor configure a virtual output supported by your compositor; exact steps depend on installed Raspberry Pi OS. See docs/VNC.md.

## Tests
```sh
godot --headless --path godot --script res://tests/simulation_test.gd
```
See docs/IMPLEMENTATION_STATUS.md for scope and pending hardware validation.
