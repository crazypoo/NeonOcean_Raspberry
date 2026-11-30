"""Build signed data-only resource packs. Run from the repository root."""
import argparse
import hashlib
import subprocess
import tempfile
import zipfile
from pathlib import Path

from services.scene_schema import validate_scene, PRESETS
from services.neonpack import canonical, strict_json, validate_spec, verify_pack, version, LEGACY_SHAPES


def build(spec_path, output, private_key, public_key, package_version, dependencies=None, package_type="creature"):
    spec = strict_json(Path(spec_path).read_bytes())
    if package_type=="scene":
        validate_scene(spec)
        if spec["id"] in PRESETS:
            raise ValueError("reserved scene ID")
    else:
        validate_spec(spec, spec["id"])
    payload_name="scene.json" if package_type=="scene" else "creature.json"
    version(package_version)
    payload = canonical(spec)
    v2=(spec["schemaVersion"]==2 if package_type=="scene" else any(k in spec for k in ("lifecycle","reproduction","behavior","physiology","genetics","social","migration","substrate","metabolism","combat")))
    manifest = canonical({"schemaVersion": 2 if v2 else 1, "packageType": package_type,
                          "speciesId": spec["id"], "packageVersion": package_version,
                          "minEngineVersion": "2.0.0" if v2 else "1.2.0" if package_type=="scene" else ("1.5.0" if "trophic" in spec else ("1.4.0" if "habitat" in spec else ("1.3.0" if "displayName" in spec or "appearance" in spec else ("1.0.0" if spec["shape"] in LEGACY_SHAPES else "1.1.0")))), "dependencies": dependencies or {},
                          "files": {payload_name: hashlib.sha256(payload).hexdigest()}})
    output = Path(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        base = Path(tmp)
        message, signature, package = base / "manifest", base / "sig", base / "package"
        message.write_bytes(manifest)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(private_key),
                        "-rawin", "-in", str(message), "-out", str(signature)], check=True)
        with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", manifest)
            z.writestr(payload_name, payload)
            z.writestr("signature.bin", signature.read_bytes())
        record = verify_pack(package, public_key)
        package.replace(output)
    return record


def main():
    p = argparse.ArgumentParser()
    p.add_argument("spec")
    p.add_argument("output")
    p.add_argument("--private-key", required=True)
    p.add_argument("--public-key", required=True)
    p.add_argument("--version", default="1.0.0")
    p.add_argument("--type",choices=["creature","scene"],default="creature")
    args = p.parse_args()
    print(build(args.spec, args.output, args.private_key, args.public_key, args.version, package_type=args.type)["sha256"])


if __name__ == "__main__":
    main()
