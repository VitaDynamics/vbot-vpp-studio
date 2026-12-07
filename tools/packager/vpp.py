"""Build-host VPP package tooling. Device administration uses the native vpp CLI."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from package import PackageError, pack, validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("pack")
    build.add_argument("source", type=Path)
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--resource-compression", choices=("auto", "none", "zip", "zstd", "flac"), default="none",
                       help="Resource transport codec (default: none, compatible with format-2 Managers)")
    build.add_argument("--resource-codecs", type=Path, help="JSON object mapping resource paths to codecs")
    build.add_argument("--resource-inputs", type=Path, help="Explicit external raw/ZIP/Zstd input mapping")
    check = commands.add_parser("validate")
    check.add_argument("package", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "pack":
            policy = json.loads(args.resource_codecs.read_text()) if args.resource_codecs else None
            result = asdict(pack(args.source, args.output, resource_compression=args.resource_compression,
                                 resource_codecs=policy,
                                 resource_inputs=json.loads(args.resource_inputs.read_text()) if args.resource_inputs else None))
        else:
            result = asdict(validate(args.package))
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, indent=2))
        return 0
    except (PackageError, OSError, ValueError) as error:
        print(json.dumps({"ok": False, "message": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
