#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
echo "NeonOcean benchmark (stop the graphical aquarium before running)"
uname -m
"${GODOT_BIN:-godot}" --version
if command -v vcgencmd >/dev/null; then
  vcgencmd measure_temp || true
  vcgencmd get_throttled || true
fi
for settings in "3 0 0" "3 0 1"; do
  read -r interval mode native <<< "$settings"
  echo "=== NEONOCEAN_AI_INTERVAL=$interval NEONOCEAN_PARALLEL=$mode NEONOCEAN_NATIVE=$native ==="
  NEONOCEAN_NATIVE="$native" NEONOCEAN_AI_INTERVAL="$interval" NEONOCEAN_PARALLEL="$mode" "${GODOT_BIN:-godot}" --headless --path godot --script res://tests/performance_test.gd
done
if command -v vcgencmd >/dev/null; then
  vcgencmd measure_temp || true
  vcgencmd get_throttled || true
fi
