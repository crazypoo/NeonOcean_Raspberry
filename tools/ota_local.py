"""Offline service/operator tool. Stop BLE service before mutating registry."""
import argparse
import json

from services.neonpack import Registry, verify_pack


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    sub = p.add_subparsers(dest="op", required=True)
    install = sub.add_parser("install")
    install.add_argument("package")
    install.add_argument("--public-key", required=True)
    select = sub.add_parser("select")
    select.add_argument("species")
    select.add_argument("--type",choices=["creature","scene"],default="creature")
    select.add_argument("version", help="retained version or 'inactive'")
    sub.add_parser("list")
    args = p.parse_args()
    registry = Registry(args.root)
    if args.op == "install":
        print(registry.install(verify_pack(args.package, args.public_key)))
    elif args.op == "select":
        print(registry.select(args.species, None if args.version == "inactive" else args.version, args.type))
    else:
        print(json.dumps(registry.read(), indent=2))


if __name__ == "__main__":
    main()
