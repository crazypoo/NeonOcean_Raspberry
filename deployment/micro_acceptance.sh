#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if systemctl --user is-active --quiet neonocean-ble.service || systemctl --user is-active --quiet neonocean.service; then
  echo "Stop the live aquarium before the isolated acceptance." >&2
  exit 1
fi
out="${1:-$(mktemp -d -t neon-micro-evidence-XXXXXX)}"
ticks="${MICRO_TICKS:-3600}"
days="${MICRO_DAYS:-0}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
for key in WORLD_ROOT SCENE_ROOT ECOLOGY_ROOT OTA_ROOT WORLD_MASTER MICRO_REFERENCE; do unset "NEONOCEAN_$key"; done
export NEONOCEAN_MICRO=1 NEONOCEAN_NATIVE=1 NEONOCEAN_REQUIRE_NATIVE=1 NEONOCEAN_NATIVE_LIFE=1 NEONOCEAN_NATIVE_EXTENDED=1 NEONOCEAN_NATIVE_COMPACT=1 NEONOCEAN_PARALLEL=0 NEONOCEAN_SCALE_SIM_LOD=1 NEONOCEAN_SCALE_REGION_BUDGET=1
godot_bin="${GODOT_BIN:-godot}"
{
  git rev-parse HEAD
  uname -m
  "$godot_bin" --version
  if command -v vcgencmd >/dev/null; then vcgencmd measure_temp; vcgencmd get_throttled; else echo "Pi telemetry unavailable"; fi
} | tee "$out/device-before.log"
python3 -m deployment.boot_guard --godot "$godot_bin" | tee "$out/parse.log"
for name in native_motion_test microhabitat_v1_test micro_runtime_test cognition_runtime_test; do
  # Runtime fixture explicitly exercises enabled cognition; baseline mode applies
  # only to the matched regional simulation, not to its prerequisite fixtures.
  NEONOCEAN_COGNITION=1 "$godot_bin" --headless --path godot --script "res://tests/$name.gd" 2>&1 | tee "$out/$name.log"
  if grep -E 'SCRIPT ERROR|Parse Error|^ERROR:' "$out/$name.log"; then exit 1; fi
  grep -q PASS "$out/$name.log"
done
boundaries=(open)
if [[ "$days" != 0 ]]; then boundaries=(open semi_open closed); fi
for boundary in "${boundaries[@]}"; do
  opening=""
  if [[ -n "${NEONOCEAN_ACCEPTANCE_MATCH_DIR:-}" ]]; then
    opening="$NEONOCEAN_ACCEPTANCE_MATCH_DIR/$boundary.json"
  fi
  io_export=""
  if [[ "${COGNITION_IO_AUDIT:-0}" == 1 && "$boundary" == open && "${NEONOCEAN_COGNITION:-1}" != 0 ]]; then
    io_export="$out/cognition-io-input"
    mkdir "$io_export"
  fi
  NEONOCEAN_COGNITION_IO_EXPORT="$io_export" NEONOCEAN_ACCEPTANCE_OPENING="$opening" "$godot_bin" --headless --path godot --script res://tests/micro_acceptance.gd -- --ticks="$ticks" --days="$days" --boundary="$boundary" 2>&1 | tee "$out/$boundary.log"
  if grep -E 'SCRIPT ERROR|Parse Error|^ERROR:' "$out/$boundary.log"; then exit 1; fi
  grep -q 'MICRO regional acceptance: PASS' "$out/$boundary.log"
  if [[ -n "$io_export" ]]; then
    python3 -m deployment.cognition_io_audit --scratch-parent "$out" "$io_export"/*.json | tee "$out/cognition-io.json"
  fi
done
if command -v vcgencmd >/dev/null; then
  { vcgencmd measure_temp; vcgencmd get_throttled; } | tee "$out/device-after.log"
else
  echo "Pi telemetry unavailable; no physical performance certification" | tee "$out/device-after.log"
fi
echo "Evidence: $out (headless only; graphical FPS and continuous thermal evidence separate)"
