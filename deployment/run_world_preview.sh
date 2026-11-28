#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export NEONOCEAN_SCENE_ROOT="${NEONOCEAN_SCENE_ROOT:-${XDG_DATA_HOME:-$HOME/.local/share}/neonocean/scenes}"
export NEONOCEAN_OTA_ROOT="${NEONOCEAN_OTA_ROOT:-${XDG_DATA_HOME:-$HOME/.local/share}/neonocean/ota}"
export NEONOCEAN_WORLD_ROOT="${NEONOCEAN_WORLD_ROOT:-${XDG_DATA_HOME:-$HOME/.local/share}/neonocean/world}"
mkdir -p "$NEONOCEAN_WORLD_ROOT"
exec 9>"$NEONOCEAN_WORLD_ROOT/engine.lock"
flock -n 9 || { echo "World already in use" >&2; exit 1; }
exec "${GODOT_BIN:-godot}" --path godot "$@"
