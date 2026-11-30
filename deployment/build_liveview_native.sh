#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "$(uname -m)" in
  aarch64|arm64) arch=arm64 ;;
  x86_64) arch=x86_64 ;;
  *) echo "Unsupported architecture"; exit 1 ;;
esac
[[ "$(uname -s)" == Linux ]] || { echo "Linux required"; exit 1; }
pin=fbbf9ec4efd8f1055d00edb8d926eef8ba4c2cce
[[ "$(git -C native/godot-cpp rev-parse HEAD)" == "$pin" ]] || { echo "Build existing native dependency first"; exit 1; }
mkdir -p godot/native
scons -C native -f SConstruct.liveview platform=linux target=template_release arch="$arch" build_profile="$(pwd)/native/build_profile.liveview.json" -j "${NEONOCEAN_BUILD_JOBS:-2}"
test -s "godot/native/libneon_liveview.linux.template_release.$arch.so"
cp native/neon_liveview.gdextension.in godot/native/neon_liveview.gdextension
echo "Optional capture kernel built; actual Pi readback performance must be measured."
