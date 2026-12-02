#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-$(mktemp -d -t neon-cognition-evidence-XXXXXX)}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
# Explicit baseline diagnostic only; development supervisor remains on.
# Each boundary uses one immutable opening, shared by both modes.
if [[ -e "$out/baseline" || -e "$out/advanced" || -e "$out/openings" || -e "$out/summary.json" ]]; then
    echo "Use a new cognition evidence directory" >&2
    exit 1
fi
head="$(git rev-parse HEAD)"
# Bind both evidence sets to committed sources, not a dirty tracked checkout.
git diff --quiet HEAD -- || { echo "Commit tracked changes before acceptance" >&2; exit 1; }
mkdir -p "$out/openings"
NEONOCEAN_COGNITION=0 NEONOCEAN_ACCEPTANCE_MATCH_DIR="$out/openings" NEONOCEAN_ACCEPTANCE_OPENING_MODE=write bash deployment/micro_acceptance.sh "$out/baseline"
NEONOCEAN_COGNITION=1 NEONOCEAN_ACCEPTANCE_MATCH_DIR="$out/openings" NEONOCEAN_ACCEPTANCE_OPENING_MODE=read bash deployment/micro_acceptance.sh "$out/advanced"
[[ "$(git rev-parse HEAD)" == "$head" ]] && git diff --quiet HEAD -- || { echo "Checkout changed during acceptance" >&2; exit 1; }
# Publish only a fully validated summary; keep raw logs on failure.
python3 -m deployment.cognition_evidence "$out" "$head" "${MICRO_TICKS:-3600}" "${MICRO_DAYS:-0}" > "$out/summary.json.tmp"
mv "$out/summary.json.tmp" "$out/summary.json"
cat "$out/summary.json"
