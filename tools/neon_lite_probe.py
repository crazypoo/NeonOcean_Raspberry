#!/usr/bin/env python3
"""Read-only NEON-LITE hardware/profile probe.

This command is safe to run on a Pi, a Linux CI runner or a development Mac.
It never changes cgroups, swap, clocks, services or world data.  Its output is
diagnostic evidence only; use the acceptance harnesses for a qualified run.
"""
import argparse
import json
import os
import platform
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deployment.resource_budget import probe_hardware, read_psi, select_profile, resource_fingerprint
from deployment.memory_pressure import read_meminfo


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--meminfo", type=Path)
    args=parser.parse_args()
    meminfo=args.meminfo.read_text() if args.meminfo else None
    info=read_meminfo(meminfo)
    selected=select_profile(meminfo, os.environ)
    root=args.runtime or Path(os.environ.get("NEONOCEAN_WORLD_ROOT", Path.cwd()))
    disk=shutil.disk_usage(root if root.exists() else Path.cwd())
    output={
        "schemaVersion":1,
        "timestamp":time.time(),
        "commit":os.environ.get("NEONOCEAN_BUILD_COMMIT","unknown"),
        "implementationFingerprint":resource_fingerprint(),
        "architecture":platform.machine(),
        "memory":info,
        "profile":selected,
        "psi":read_psi(),
        "hardware":probe_hardware(),
        "diskFreeBytes":disk.free,
    }
    if args.runtime:
        path=args.runtime/"resource-v1.json"
        if path.is_file() and path.stat().st_size<=32768:
            try:
                output["runtimeStatus"]=json.loads(path.read_text())
            except (OSError,ValueError):
                output["runtimeStatus"]={"stale":True}
    print(json.dumps(output,sort_keys=True,indent=2,allow_nan=False))


if __name__=="__main__":
    main()

