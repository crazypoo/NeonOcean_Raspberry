#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p "$HOME/.config/systemd/user" "$HOME/.config/neonocean" "$HOME/.local/share/neonocean-release"
if [[ ! -e "$HOME/.local/share/neonocean-release/current" && ! -L "$HOME/.local/share/neonocean-release/current" ]]; then
  ln -s "$PWD" "$HOME/.local/share/neonocean-release/current"
fi
install -m 644 deployment/software_release.py "$HOME/.local/share/neonocean-release/bootstrap.py"
install -m 644 deployment/neonocean.service deployment/neonocean-ble.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
echo "Configure ~/.config/neonocean/engine.env; enable neonocean-ble.service for consumer setup (no phone address required), or neonocean.service for offline display only."
