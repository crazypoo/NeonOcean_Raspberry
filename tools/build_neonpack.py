"""Build signed data-only resource packs. Run from the repository root."""
import argparse
import hashlib
import subprocess
import tempfile
import zipfile
from pathlib import Path

from services.neonpack import canonical, strict_json, validate_spec, verify_pack, version, LEGACY_SHAPES


def build(spec_path, output, private_key, public_key, package_version, dependencies=None):
    spec = strict_json(Path(spec_path).read_bytes())
    validate_spec(spec, spec["id"])
    version(package_version)
    payload = canonical(spec)
    manifest = canonical({"schemaVersion": 1, "packageType": "creature",
                          "speciesId": spec["id"], "packageVersion": package_version,
                          "minEngineVersion": "1.0.0" if spec["shape"] in LEGACY_SHAPES else "1.1.0", "dependencies": dependencies or {},
                          "files": {"creature.json": hashlib.sha256(payload).hexdigest()}})
    output = Path(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        base = Path(tmp)
        message, signature, package = base / "manifest", base / "sig", base / "package"
        message.write_bytes(manifest)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(private_key),
                        "-rawin", "-in", str(message), "-out", str(signature)], check=True)
        with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", manifest)
            z.writestr("creature.json", payload)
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
    args = p.parse_args()
    print(build(args.spec, args.output, args.private_key, args.public_key, args.version)["sha256"])


if __name__ == "__main__":
    main()
