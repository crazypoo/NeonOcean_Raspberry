#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-$(mktemp -d -t neon-cognition-evidence-XXXXXX)}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
# Explicit baseline diagnostic only; development supervisor remains on.
# Each boundary uses one immutable opening, shared by both modes.
# Refuse stale output directories to prevent mixing runs.
if [[ -e "$out/baseline" || -e "$out/advanced" || -e "$out/openings" ]]; then
    echo "Use a new cognition evidence directory" >&2
    exit 1
fi
mkdir -p "$out/openings"
NEONOCEAN_COGNITION=0 NEONOCEAN_ACCEPTANCE_MATCH_DIR="$out/openings" NEONOCEAN_ACCEPTANCE_OPENING_MODE=write bash deployment/micro_acceptance.sh "$out/baseline"
NEONOCEAN_COGNITION=1 NEONOCEAN_ACCEPTANCE_MATCH_DIR="$out/openings" NEONOCEAN_ACCEPTANCE_OPENING_MODE=read bash deployment/micro_acceptance.sh "$out/advanced"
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
import hashlib
baseline = {r["boundary"]: r for r in rows["baseline"]}
advanced = {r["boundary"]: r for r in rows["advanced"]}
if len(baseline) != len(rows["baseline"]) or len(advanced) != len(rows["advanced"]) or baseline.keys() != advanced.keys():
    raise SystemExit("Unmatched or duplicate boundary reports")
for boundary, a in baseline.items():
    b = advanced[boundary]
    digest = hashlib.sha256((root/"openings"/(boundary+".json")).read_bytes()).hexdigest()
    if a["openingSHA256"] != digest or b["openingSHA256"] != digest or any(a[k] != b[k] for k in ("initialResidents","requestedTicks","requestedReducedDays","backend","orcaPopulationPolicy","openingOrcaModels")):
        raise SystemExit("Opening or run configuration mismatch: "+boundary)
print(json.dumps({"runs":rows,"matchedOpening":True,"physical200Certified":False,"note":"80-resident matched opening comparison; wall-clock planner budgets and later UUID creation can diverge; not deterministic replay"},indent=2))
PY
