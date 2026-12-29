"""CLI entrypoint for Charmera Firmware Studio (`charmera-studio`)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from studio.compiler import BuildConfig, compile_build
from studio.photo_id import identify_photo_file
from studio.profiles.profiler import extract_gp_resources, inspect_rom, map_profile_from_reference
from studio.profiles.registry import find_stock_rom, get_profile, load_profiles, save_custom_profile
from studio.verifier import verify_build


def cmd_profiles(_args: argparse.Namespace) -> None:
    for pid, p in load_profiles(include_templates=True).items():
        stock = find_stock_rom(pid)
        print(f"{pid:22s} | {p.get('sensor','?'):7s} | {p.get('status','?'):14s} | stock={'FOUND' if stock else 'missing'}")


def cmd_identify(args: argparse.Namespace) -> None:
    res = identify_photo_file(Path(args.jpeg))
    print(json.dumps(res, indent=2))


def cmd_build(args: argparse.Namespace) -> None:
    cfg = BuildConfig(
        profile_id=args.profile,
        stock_rom_path=args.stock,
        out_dir=args.out,
        version_stamp=args.stamp,
        jpeg_quality=args.jpeg_quality,
        uvc_webcam=args.uvc,
    )
    manifest = compile_build(cfg)
    print(json.dumps(manifest, indent=2))


def cmd_verify(args: argparse.Namespace) -> None:
    report = verify_build(
        build_dir=Path(args.build_dir),
        stock_rom_path=Path(args.stock) if args.stock else None,
        run_emulator=not args.static_only,
    )
    for st in report["stages"]:
        mark = "PASS" if st["passed"] else "FAIL"
        print(f"[{mark}] Stage {st['stage']}: {st['name']}")
        for d in st["details"]:
            print(f"       {d}")
    if not report["overall_passed"]:
        sys.exit(1)


def cmd_profile_dump(args: argparse.Namespace) -> None:
    dump_bytes = Path(args.dump).read_bytes()
    info = inspect_rom(dump_bytes)
    print("Inspection:", json.dumps({k: v for k, v in info.items() if k != "gp_resources"}, indent=2))
    print(f"GP+ resources found: {info['gp_resource_count']}")
    if args.extract_assets:
        ext = extract_gp_resources(dump_bytes, Path(args.extract_assets))
        print(f"Extracted {len(ext)} assets to {args.extract_assets}")
    if args.ref_profile:
        ref_prof = get_profile(args.ref_profile)
        ref_rom = Path(args.ref_rom).read_bytes() if args.ref_rom else find_stock_rom(args.ref_profile).read_bytes()
        mapped = map_profile_from_reference(
            target_rom=dump_bytes,
            ref_rom=ref_rom,
            ref_profile=ref_prof,
            profile_id=args.id or "millennium_custom",
            display_name=args.name or "Millennium / Custom Dump",
        )
        out = save_custom_profile(mapped)
        print(f"Saved mapped profile to {out}: {mapped['mapping_summary']}")


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn
    uvicorn.run("studio.server:app", host=args.host, port=args.port, reload=args.reload)


def main() -> None:
    ap = argparse.ArgumentParser(prog="charmera-studio", description="Charmera Firmware Studio CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("profiles", help="List hardware profiles")
    sp.set_defaults(func=cmd_profiles)

    sp = sub.add_parser("identify", help="Identify camera sensor/firmware from a PICT*.JPG")
    sp.add_argument("jpeg")
    sp.set_defaults(func=cmd_identify)

    sp = sub.add_parser("build", help="Compile firmware bundle for a hardware profile")
    sp.add_argument("--profile", required=True)
    sp.add_argument("--stock")
    sp.add_argument("--out")
    sp.add_argument("--stamp")
    sp.add_argument("--jpeg-quality", choices=["stock", "high", "ultra"], default="high")
    sp.add_argument("--uvc", action="store_true", help="Enable USB-C UVC webcam patch")
    sp.set_defaults(func=cmd_build)

    sp = sub.add_parser("verify", help="Run 6-stage verification & emulator suite on a build")
    sp.add_argument("--build-dir", required=True)
    sp.add_argument("--stock")
    sp.add_argument("--static-only", action="store_true")
    sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("profile-dump", help="Inspect, extract GP+ assets & auto-map a new dump")
    sp.add_argument("dump")
    sp.add_argument("--ref-profile")
    sp.add_argument("--ref-rom")
    sp.add_argument("--id")
    sp.add_argument("--name")
    sp.add_argument("--extract-assets")
    sp.set_defaults(func=cmd_profile_dump)

    sp = sub.add_parser("serve", help="Start Charmera Firmware Studio GUI + API server")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8408)
    sp.add_argument("--reload", action="store_true")
    sp.set_defaults(func=cmd_serve)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
