"""Isolated managed startup smoke; real Godot, no production data or radio hardware."""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--godot", default="godot")
    p.add_argument("--require-native", action="store_true")
    args = p.parse_args()
    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="neon-boot-smoke-") as tmp:
        root = Path(tmp)
        runtime = root/"runtime"
        runtime.mkdir(mode=0o700)
        env = {k:v for k,v in os.environ.items() if not k.startswith("NEONOCEAN_")}
        env.update(XDG_DATA_HOME=str(root/"data"), XDG_RUNTIME_DIR=str(runtime),
                   GODOT_BIN=args.godot, NEONOCEAN_NATIVE="1" if args.require_native else "0")
        if args.require_native:
            env["NEONOCEAN_REQUIRE_NATIVE"]="1"
        log = root/"boot.log"
        with log.open("w+") as out:
            child = subprocess.Popen([sys.executable,"-m","deployment.supervisor","--headless"],
                                     cwd=repo, env=env, stdout=out, stderr=subprocess.STDOUT)
            sample = None
            try:
                deadline = time.monotonic()+65
                while time.monotonic()<deadline and child.poll() is None:
                    for path in runtime.glob("neonocean-*/health.json"):
                        try:
                            candidate = json.loads(path.read_text())
                            if time.time()-float(candidate["timestamp"])<5 and candidate.get("enginePid"):
                                sample = candidate
                                break
                        except (OSError, ValueError, KeyError, TypeError):
                            pass
                    if sample:
                        break
                    time.sleep(.25)
                if sample is None:
                    raise RuntimeError("managed startup produced no fresh health")
                if args.require_native and sample.get("nativeBackend") in (None,"","gdscript"):
                    raise RuntimeError("native backend not active")
            finally:
                if child.poll() is None:
                    child.send_signal(signal.SIGTERM)
                try:
                    code = child.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise
                out.flush()
                print(log.read_text(),end="")
            if code != 0:
                raise RuntimeError(f"supervisor exit {code}")
            if any(marker in log.read_text() for marker in ("SCRIPT ERROR","Parse Error","Final world save failed")):
                raise RuntimeError("script or save error in startup log")
        print("BOOT managed headless startup: PASS (BLE/LAN protocol tests separate; no physical radio)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
