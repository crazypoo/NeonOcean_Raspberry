#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p "$HOME/.config/systemd/user" "$HOME/.config/neonocean" "$HOME/.local/share/neonocean-release"
if [[ ! -e "$HOME/.local/share/neonocean-release/current" && ! -L "$HOME/.local/share/neonocean-release/current" ]]; then
  ln -s "$PWD" "$HOME/.local/share/neonocean-release/current"
fi
# Pin the reviewed repository key only during explicit local provisioning.
# Never replace an existing trust anchor on reinstall or OTA.
source_key=deployment/keys/software-public.pem
pinned_key="$HOME/.config/neonocean/software-public.pem"
if [[ -f "$source_key" ]]; then
  if [[ -e "$pinned_key" || -L "$pinned_key" ]]; then
    if ! cmp -s "$source_key" "$pinned_key"; then
      echo "Software OTA: existing pinned key differs; preserving existing key. Check fingerprint before any manual key rotation." >&2
    fi
  else
    python3 - "$source_key" <<'PY'
import subprocess,sys
der=subprocess.check_output(["openssl","pkey","-pubin","-in",sys.argv[1],"-outform","DER"])
if len(der)!=44 or not der.startswith(bytes.fromhex("302a300506032b6570032100")):
    raise SystemExit("Software OTA requires an Ed25519 public key")
PY
    install -m 644 "$source_key" "$pinned_key"
  fi
fi
if [[ ! -f "$pinned_key" ]]; then
  echo "Software OTA disabled until the repository public key is provisioned." >&2
else
  echo "Software OTA pinned key: $pinned_key"
fi
echo "Software OTA default release: https://github.com/crazypoo/NeonOcean_Raspberry/releases/latest/download/neonocean-release.zip"
NEONOCEAN_RELEASE_ROOT="$HOME/.local/share/neonocean-release" bash deployment/update_stable_launcher.sh
install -m 644 deployment/neonocean.service deployment/neonocean-ble.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
echo "Configure ~/.config/neonocean/engine.env; enable neonocean-ble.service for consumer setup (no phone address required), or neonocean.service for offline display only."
