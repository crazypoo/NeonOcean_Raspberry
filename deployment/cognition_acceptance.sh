#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-$(mktemp -d -t neon-cognition-evidence-XXXXXX)}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
# Explicit baseline diagnostic only; development supervisor remains on.
NEONOCEAN_COGNITION=0 bash deployment/micro_acceptance.sh "$out/baseline"
NEONOCEAN_COGNITION=1 bash deployment/micro_acceptance.sh "$out/advanced"
python3 - "$out" <<'PY'
import json, pathlib, sys
root=pathlib.Path(sys.argv[1])
rows={}
for name in ("baseline","advanced"):
    reports=[]
    for log in sorted((root/name).glob("*.log")):
        for line in log.read_text().splitlines():
            if line.startswith("MICRO_ACCEPTANCE "):
                reports.append(json.loads(line[len("MICRO_ACCEPTANCE "):]))
    if not reports or not all(r["passed"] and r["cognition"]["enabled"]==(name=="advanced") for r in reports):
        raise SystemExit("Missing or invalid cognition acceptance evidence: "+name)
    rows[name]=reports
print(json.dumps({"runs":rows,"physical200Certified":False,"note":"80-resident regional case; independent generated UUIDs; descriptive comparison, not matched deterministic replay"},indent=2))
PY
