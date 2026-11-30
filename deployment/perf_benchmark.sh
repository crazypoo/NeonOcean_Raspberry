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
if [[ "${1:-all}" != script && ! -f godot/native/neon_motion.gdextension ]]; then
  echo "Native extension not built; run bash deployment/build_native.sh first." >&2
  exit 1
fi
# Abort hot measurements instead of comparing thermally unequal runs.
thermal_check() {
  if ! command -v vcgencmd >/dev/null; then return 0; fi
  local temp flags
  temp=$(vcgencmd measure_temp) || return 0
  flags=$(vcgencmd get_throttled) || return 0
  echo "$temp; $flags"
  python3 - "$temp" "$flags" <<'PY'
import re,sys
temp=float(re.search(r"[0-9]+(?:\.[0-9]+)?",sys.argv[1]).group())
flags=int(sys.argv[2].split("=")[1],16)
if temp>=75 or flags&0xf:
    raise SystemExit("Hot or current throttle/undervoltage: cool the Pi and rerun this group.")
PY
}
case "${1:-all}" in
  script) modes=("0 0");;
  native-v1) modes=("1 0");;
  native-v2) modes=("1 1");;
  index-ab) modes=("1 1 0 1" "1 1 1 1");;
  all) modes=("0 0" "1 0" "1 1");;
  *) echo "Usage: $0 [all|script|native-v1|native-v2|index-ab]" >&2; exit 2;;
esac
for settings in "${modes[@]}"; do
  thermal_check
  read -r native extended indexed fixture <<< "$settings"
  indexed=${indexed:-${NEONOCEAN_NATIVE_INDEXED:-1}}
  fixture=${fixture:-0}
  interval=3
  mode=0
  echo "=== NEONOCEAN_AI_INTERVAL=$interval NEONOCEAN_PARALLEL=$mode NEONOCEAN_NATIVE=$native NEONOCEAN_NATIVE_EXTENDED=$extended ==="
  log=$(mktemp)
  if ! NEONOCEAN_PERF_INDEX_FIXTURE="$fixture" NEONOCEAN_NATIVE_INDEXED="$indexed" NEONOCEAN_NATIVE="$native" NEONOCEAN_NATIVE_EXTENDED="$extended" NEONOCEAN_AI_INTERVAL="$interval" NEONOCEAN_PARALLEL="$mode" "${GODOT_BIN:-godot}" --headless --path godot --script res://tests/performance_test.gd 2>&1 | tee "$log"; then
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
  if [[ "$fixture" == 1 && "$extended" == 1 ]] && ! grep -q "native extended food/prey/integration: true" "$log"; then
    echo "Native API 2 inactive; rebuild native library." >&2
    rm -f "$log"
    exit 1
  fi
  if [[ -n "${NEONOCEAN_PERF_OUTPUT_DIR:-}" ]]; then
    mkdir -p "$NEONOCEAN_PERF_OUTPUT_DIR"
    python3 -m deployment.perf_report "$log" --output "$NEONOCEAN_PERF_OUTPUT_DIR/native-$native-extended-$extended-index-$indexed-fixture-$fixture.json"
  else
    python3 -m deployment.perf_report "$log" --output "$log.json"
    rm -f "$log.json"
  fi
  rm -f "$log"
  thermal_check
done
if command -v vcgencmd >/dev/null; then
  vcgencmd measure_temp || true
  vcgencmd get_throttled || true
fi
