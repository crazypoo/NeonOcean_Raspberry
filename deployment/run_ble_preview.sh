#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${NEONOCEAN_PHONE_ADDRESS:?Set the paired/trusted phone identity address}"
export NEONOCEAN_IPC_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export NEONOCEAN_IPC_PORT="${NEONOCEAN_IPC_PORT:-47831}"
export NEONOCEAN_OTA_ROOT="${NEONOCEAN_OTA_ROOT:-${XDG_DATA_HOME:-$HOME/.local/share}/neonocean/ota}"
export NEONOCEAN_SCENE_ROOT="${NEONOCEAN_SCENE_ROOT:-${XDG_DATA_HOME:-$HOME/.local/share}/neonocean/scenes}"
godot_bin="${GODOT_BIN:-godot}"
python3 -m services.bluez_server --port "$NEONOCEAN_IPC_PORT" &
ble_pid=$!
cleanup() { kill "$ble_pid" 2>/dev/null || true; wait "$ble_pid" 2>/dev/null || true; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"$godot_bin" --path godot
