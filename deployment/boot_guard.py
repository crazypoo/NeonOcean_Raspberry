"""Godot script preflight. No scene execution, no persistent world writes."""
import argparse
import os
import re
import subprocess
from pathlib import Path

BOOT_PARSE_FAILURE = 65
SCRIPT_ERROR = re.compile(r"SCRIPT ERROR|Parse Error|Compile Error|Failed to load script", re.I)

def check_script(godot, project, script, *, env=None, timeout=60):
    command = [str(godot), "--headless", "--path", str(Path(project).resolve()),
               "--check-only", "--script", script]
    try:
        result = subprocess.run(command, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"NeonOcean Godot preflight unavailable script={script} type={type(exc).__name__}", flush=True)
        return 1
    if SCRIPT_ERROR.search(result.stdout):
        print(f"NeonOcean Godot preflight parse failure script={script}\n{result.stdout}", flush=True)
        return BOOT_PARSE_FAILURE
    if result.returncode:
        print(f"NeonOcean Godot preflight failed script={script} code={result.returncode}\n{result.stdout}", flush=True)
        return 1
    return 0

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--godot", default=os.getenv("GODOT_BIN", "godot"))
    p.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[1]/"godot")
    args = p.parse_args()
    project = args.project.resolve()
    scripts = sorted(project.rglob("*.gd"))
    scripts = [s for s in scripts if not any(part.startswith(".") for part in s.relative_to(project).parts)]
    if not scripts:
        print("NeonOcean parse gate: no scripts found", flush=True)
        return 1
    failures = []
    for path in scripts:
        resource = "res://" + path.relative_to(project).as_posix()
        if check_script(args.godot, project, resource):
            failures.append(resource)
    print(f"NeonOcean parse gate: {len(scripts)-len(failures)}/{len(scripts)} passed; failed={failures}", flush=True)
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
