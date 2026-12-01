"""Read-only Linux DRM connector inventory; advertised modes are not active modes."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path

def read_bounded(path, limit):
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        return data if len(data) <= limit else b""
    except OSError:
        return b""

def inventory(root=Path("/sys/class/drm")):
    records = []
    for path in sorted(Path(root).glob("card*-*")):
        if not re.fullmatch(r"card\d+-.+", path.name):
            continue
        status = read_bounded(path / "status", 64).decode("ascii", "replace").strip()
        if status not in ("connected", "disconnected", "unknown"):
            continue
        modes = read_bounded(path / "modes", 4096).decode("ascii", "replace").splitlines()
        modes = list(dict.fromkeys(m for m in modes if re.fullmatch(r"[1-9]\d{0,4}x[1-9]\d{0,4}", m)))[:64]
        edid = read_bounded(path / "edid", 32768)
        valid = (len(edid) >= 128 and len(edid) % 128 == 0
                 and edid[:8] == bytes.fromhex("00ffffffffffff00")
                 and len(edid) == 128 * (1 + edid[126])
                 and all(sum(edid[i:i+128]) % 256 == 0 for i in range(0, len(edid), 128)))
        records.append({"connector": path.name, "status": status, "advertisedModes": modes,
                        "edidValid": valid, "edidSha256": hashlib.sha256(edid).hexdigest() if valid else None,
                        "activeMode": None})
    return {"version": 1, "source": "linux-drm-sysfs", "session": os.environ.get("XDG_SESSION_TYPE", ""),
            "connectors": records}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sysfs", type=Path, default=Path("/sys/class/drm"))
    args = parser.parse_args()
    print(json.dumps(inventory(args.sysfs), sort_keys=True))
