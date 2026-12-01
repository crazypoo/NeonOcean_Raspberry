#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(realpath -m "${1:?output directory required}")
test ! -e "$out"
mkdir -m 700 -p "$out"
# Use a clean environment; never attach to a running aquarium or its world.
for spec in '31 480 320' '32 800 480' '33 1024 600' '34 1280 720' '35 1920 1080' '36 2560 1080' '37 1080 1920' '38 3840 2160'; do
  read -r id w h <<< "$spec"
  dir="$out/$id"
  mkdir -m 700 "$dir" "$dir/home" "$dir/runtime"
  env -i PATH="$PATH" HOME="$dir/home" XDG_DATA_HOME="$dir/home/data" XDG_CONFIG_HOME="$dir/home/config" XDG_CACHE_HOME="$dir/home/cache" XDG_RUNTIME_DIR="$dir/runtime" \
    NEONOCEAN_DISPLAY_EVIDENCE_DIR="$dir" NEONOCEAN_TEST_WIDTH="$w" NEONOCEAN_TEST_HEIGHT="$h" NEONOCEAN_QUALITY=low NEONOCEAN_INTERNAL_SCALE=0.5 NEONOCEAN_PARALLEL=0 NEONOCEAN_ASYNC_SIM=0 \
    timeout 120s xvfb-run -a -s "-screen 0 ${w}x${h}x24" "${GODOT_BIN:-godot}" --path godot --rendering-method gl_compatibility --audio-driver Dummy --resolution "${w}x${h}" --script res://tests/display_render_acceptance.gd 2>&1 | tee "$dir/run.log"
done
python3 -m tools.display_evidence "$out" --sha "$(git rev-parse HEAD)"
