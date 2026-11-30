#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Default is read-only; OS modifications require explicit --install.
if [[ "${1:-}" == "--install" && "$#" == 1 ]]; then
  command -v apt-get >/dev/null || { echo "Unsupported OS package manager" >&2; exit 2; }
  packages=(python3-gi gir1.2-gstreamer-1.0 gir1.2-gst-plugins-base-1.0
            gir1.2-gst-plugins-bad-1.0 gstreamer1.0-tools gstreamer1.0-plugins-base
            gstreamer1.0-plugins-good gstreamer1.0-plugins-bad
            gstreamer1.0-plugins-ugly gstreamer1.0-nice avahi-utils)
  missing=()
  for package in "${packages[@]}"; do
    if ! dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -qx 'install ok installed'; then
      missing+=("$package")
    fi
  done
  if (( ${#missing[@]} )); then
    if (( EUID == 0 )); then elevate=(); else elevate=(sudo); fi
    "${elevate[@]}" apt-get update
    "${elevate[@]}" apt-get install -y --no-install-recommends "${missing[@]}"
  fi
elif [[ "$#" != 0 && ( "$#" != 1 || "$1" != "--check" ) ]]; then
  echo "Usage: bash deployment/install_liveview_deps.sh [--check|--install]" >&2
  exit 2
fi
# Use the system interpreter used by neonocean-ble.service, not a venv.
exec /usr/bin/python3 -m deployment.probe_liveview
