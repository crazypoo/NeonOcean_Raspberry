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
if [[ ! -f godot/native/neon_motion.gdextension ]]; then
  echo "Native extension not built; run bash deployment/build_native.sh first." >&2
  exit 1
fi
for settings in "3 0 0" "3 0 1"; do
  read -r interval mode native <<< "$settings"
  echo "=== NEONOCEAN_AI_INTERVAL=$interval NEONOCEAN_PARALLEL=$mode NEONOCEAN_NATIVE=$native ==="
  log=$(mktemp)
  if ! NEONOCEAN_NATIVE="$native" NEONOCEAN_AI_INTERVAL="$interval" NEONOCEAN_PARALLEL="$mode" "${GODOT_BIN:-godot}" --headless --path godot --script res://tests/performance_test.gd 2>&1 | tee "$log"; then
    rm -f "$log"
    exit 1
  fi
  if grep -E "SCRIPT ERROR|Parse Error|^ERROR:" "$log" || ! grep -q "quality and stress tests: PASS" "$log"; then
    rm -f "$log"
    exit 1
  fi
  if [[ "$native" == 1 ]] && ! grep -Eq "backend (arm64-neon|native-scalar);" "$log"; then
    echo "Native module failed to load; benchmark invalid" >&2
    rm -f "$log"
    exit 1
  fi
  rm -f "$log"
done
if command -v vcgencmd >/dev/null; then
  vcgencmd measure_temp || true
  vcgencmd get_throttled || true
fi
