"""Read-only by default; explicit, guarded cancellation of superseded ordinary CI."""
import argparse
import json
import subprocess
import urllib.parse
from pathlib import Path

ROUTINE = ("python-tests.yml", "godot-tests.yml", "native-motion.yml",
           "food-web-regression.yml", "ci-config.yml")
REPO = "crazypoo/NeonOcean_Raspberry"
PROTECTED = ("master-runtime-regression.yml", "ecobalance-soak.yml",
             "ecology-resilience.yml", "life-soak.yml", "shared-poses-export.yml",
             "software-release.yml", "software-test-release.yml")


def api(path, method="GET"):
    raw = subprocess.check_output(["gh", "api", "--method", method, path], text=True)
    return json.loads(raw) if raw.strip() else None


def list_runs(repo, workflow, status=None, limit=None):
    query = {"branch": "main", "event": "push", "per_page": 100}
    if status:
        query["status"] = status
    page = 1
    while True:
        query["page"] = page
        result = api(f"repos/{repo}/actions/workflows/{workflow}/runs?" +
                     urllib.parse.urlencode(query))
        batch = result["workflow_runs"]
        yield from batch
        if len(batch) < 100 or (limit is not None and page * 100 >= limit):
            break
        page += 1


def eligible(run, *, head, keep, newest_id, workflow):
    return (workflow in ROUTINE and run.get("status") == "queued"
            and run.get("event") == "push" and run.get("head_branch") == "main"
            and bool(run.get("head_sha")) and run["head_sha"] != head
            and run.get("id") not in keep and run.get("id") != newest_id
            and run.get("path", "").split("@")[0] == f".github/workflows/{workflow}")


def current_head(repo):
    return api(f"repos/{repo}/branches/main")["commit"]["sha"]


def release_proofs():
    result = set()
    for path in ("deployment/software-release-request.json",
                 "deployment/software-test-release-request.json"):
        if Path(path).is_file():
            data = json.loads(Path(path).read_text())
            proof = data.get("acceptance", {})
            for key in ("candidateRunId", "runtimeRunId", "iosRunId"):
                value = proof.get(key)
                if value:
                    result.add(int(value))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", default=REPO, choices=[REPO])
    p.add_argument("--apply", action="store_true")
    p.add_argument("--expected-head")
    p.add_argument("--keep-run", default="", help="comma-separated protected run IDs")
    args = p.parse_args()
    repo = args.repo
    head = current_head(repo)
    if args.apply:
        checkout = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        if args.expected_head != head or checkout != head:
            raise SystemExit("Refusing mutation: expected SHA, checkout and live main must match")
    keep = release_proofs() | {int(x.strip()) for x in args.keep_run.split(",") if x.strip()}
    counts = {}
    for status in ("queued", "in_progress"):
        counts[status] = api(f"repos/{repo}/actions/runs?status={status}&per_page=1")["total_count"]
    protected_queue = {}
    for workflow in PROTECTED:
        protected_queue[workflow] = api(f"repos/{repo}/actions/workflows/{workflow}/runs?status=queued&per_page=1")["total_count"]
    candidates = []
    for workflow in ROUTINE:
        newest = next(list_runs(repo, workflow, limit=1), None)
        if newest is None:
            continue
        for run in list_runs(repo, workflow, "queued"):
            if eligible(run, head=head, keep=keep, newest_id=newest["id"], workflow=workflow):
                candidates.append((workflow, newest["id"], run["id"]))
    print(json.dumps({"head": head, "counts": counts, "protected_ids": sorted(keep),
                      "protected_workflow_queue": protected_queue,
                      "eligible": len(candidates), "apply": args.apply}, indent=2))
    for workflow, newest, run_id in candidates:
        print(f"{workflow}: {run_id}")
    if counts["queued"] > 50:
        print("::warning::Queue exceeds 50 runs; review stale science and release evidence separately.")
    if not args.apply:
        return
    cancelled = 0
    for workflow, newest, run_id in candidates:
        if current_head(repo) != head:
            raise SystemExit(f"Main moved; stopped after {cancelled} cancellation requests")
        run = api(f"repos/{repo}/actions/runs/{run_id}")
        if not eligible(run, head=head, keep=keep, newest_id=newest, workflow=workflow):
            continue
        api(f"repos/{repo}/actions/runs/{run_id}/cancel", "POST")
        cancelled += 1
        print(f"Cancellation requested: {run_id}", flush=True)
    print(f"Cancellation requests accepted: {cancelled}; verify final status separately")


if __name__ == "__main__":
    main()
