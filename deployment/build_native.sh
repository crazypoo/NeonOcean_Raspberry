#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "$(uname -m)" in
  aarch64|arm64) arch=arm64 ;;
  x86_64) arch=x86_64 ;;
  *) echo "Unsupported Linux CPU architecture" >&2; exit 1 ;;
esac
[[ "$(uname -s)" == Linux ]] || { echo "Build on Linux (Pi or Linux runner)." >&2; exit 1; }
command -v scons >/dev/null || { echo "Install scons, g++, git first." >&2; exit 1; }
pin=fbbf9ec4efd8f1055d00edb8d926eef8ba4c2cce
if [[ ! -d native/godot-cpp/.git ]]; then
  git clone --depth 1 --branch godot-4.3-stable https://github.com/godotengine/godot-cpp.git native/godot-cpp
fi
[[ "$(git -C native/godot-cpp rev-parse HEAD)" == "$pin" ]] || { echo "Unexpected godot-cpp revision" >&2; exit 1; }
mkdir -p godot/native
# Bounded default on Pi to avoid exhausting memory. Override with NEONOCEAN_BUILD_JOBS.
scons -C native platform=linux target=template_release arch="$arch" build_profile="$(pwd)/native/build_profile.json" -j "${NEONOCEAN_BUILD_JOBS:-2}"
test -s "godot/native/libneon_motion.linux.template_release.$arch.so"
cp native/neon_motion.gdextension.in godot/native/neon_motion.gdextension
echo "Native module ready: $arch"
