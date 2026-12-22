#!/usr/bin/env python3
"""
TaskBarHero — Cheetos Unified Update Orchestrator.
Coordinates Steam build detection, pre-flight game invariant checks,
AOB signature scanning/repair, struct offset synchronization, and release compilation.
"""

import os
import sys
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aobgenerator import cmd_generate, cmd_scan
from builder import run_build
from config_store import (
    APP_ID,
    BOLD,
    CYAN,
    DUMP_FILE,
    GREEN,
    NC,
    OFFSETS_HEADER,
    RED,
    YELLOW,
    load_config,
    print_banner,
    save_config,
)
from game_checks import check_dump_freshness, check_rune_count_invariant
from steam_env import (
    detect_game_version,
    find_steam_manifest,
    find_unity_dll,
    get_file_sha256,
    read_manifest_info,
)
from UpdateOffsets import update_offsets
from validate_offsets import validate_and_sync


def parse_args():
    parser = argparse.ArgumentParser(
        description="TaskBarHero Cheetos Unified Update Runner"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Dry run inspection without modifying files or building",
    )
    parser.add_argument(
        "--force", action="store_true", help="Force update even if build ID matches"
    )
    parser.add_argument(
        "--sync-fields",
        action="store_true",
        help="Synchronize struct field offsets from dump.cs to config.json & Il2CppOffsets.h",
    )
    parser.add_argument(
        "--repair",
        action="store_true",
        help="Automatically resolve and regenerate broken/ambiguous signatures from dump.cs",
    )
    parser.add_argument(
        "--build-type",
        default="Release",
        choices=["Release", "Debug"],
        help="Build configuration",
    )
    parser.add_argument("--dll", help="Manual path to GameAssembly.dll")
    return parser.parse_args()


def main():
    args = parse_args()
    print_banner("TaskBarHero Cheetos — Unified Update Runner")

    cfg = load_config()
    dll_path = args.dll or find_unity_dll()
    if not dll_path or not os.path.exists(dll_path):
        sys.exit(f"{RED}[-] GameAssembly.dll not found. Specify with --dll <path>{NC}")

    game_dir = os.path.dirname(os.path.abspath(dll_path))
    manifest_info = read_manifest_info(find_steam_manifest(dll_path))
    current_build_id = manifest_info.get("buildid", "unknown")
    current_sha256 = get_file_sha256(dll_path)
    detected_game_ver = detect_game_version(game_dir)

    stored_build_id = cfg.get("steam-build-id", "unknown")
    stored_sha256 = cfg.get("assembly_sha256", "unknown")
    stored_game_ver = cfg.get("game-version", "unknown")

    print(f"{CYAN}[*]{NC} Target Binary: {dll_path}")
    print(f"{CYAN}[*]{NC} Steam AppID:   {APP_ID}")
    print(
        f"{CYAN}[*]{NC} Game Version:  {BOLD}{detected_game_ver or 'unknown'}{NC} (stored: {stored_game_ver})"
    )
    print(
        f"{CYAN}[*]{NC} Current Build: {BOLD}{current_build_id}{NC} (stored: {stored_build_id})"
    )
    print(
        f"{CYAN}[*]{NC} SHA-256:       {current_sha256[:16]}... (stored: {stored_sha256[:16]}...)"
    )

    dump_fresh = check_dump_freshness(dll_path)
    check_rune_count_invariant(game_dir)

    is_outdated = (
        (current_build_id != stored_build_id)
        or (current_sha256 != stored_sha256)
        or (detected_game_ver is not None and detected_game_ver != stored_game_ver)
    )

    if not is_outdated and not args.force:
        print(
            f"\n{GREEN}[+] Project is up-to-date!{NC} Use --force to rescan signatures and rebuild."
        )
        if not args.check and not args.sync_fields and not args.repair:
            return

    # Step 1: Signature scan (+ optional auto-repair)
    print_banner("Step 1: Signature Scan")
    scan_ok = cmd_scan(argparse.Namespace(dll=dll_path, update=(not args.check)))

    if not scan_ok:
        if args.repair and not args.check:
            if not dump_fresh:
                print(
                    f"\n{YELLOW}[!] Skipping auto-repair because dump.cs is missing or stale.{NC}"
                )
            else:
                print_banner("Step 1b: Auto-Repair Broken Signatures")
                gen_args = argparse.Namespace(
                    dll=dll_path,
                    update=True,
                    broken_only=True,
                    from_dump=True,
                    dump=DUMP_FILE,
                    target=None,
                )
                if cmd_generate(gen_args):
                    cmd_scan(argparse.Namespace(dll=dll_path, update=True))
        else:
            print(
                f"\n{YELLOW}[!] Warning: Some signatures are broken or ambiguous.{NC}"
            )
            print(
                f"Run {BOLD}python3 resources/tools/aobgenerator.py generate --broken-only --from-dump --update{NC} "
                f"(or re-run {BOLD}./scripts/update --repair --sync-fields{NC})."
            )

    # Step 2: Struct offsets validation & sync
    if args.sync_fields or (args.check and os.path.exists(DUMP_FILE)):
        print_banner("Step 2: Struct Offsets Sync")
        validate_and_sync(
            update=(args.sync_fields and not args.check), dump_path=DUMP_FILE
        )
        if args.sync_fields:
            update_offsets(DUMP_FILE, [OFFSETS_HEADER], dry_run=args.check)

    # Step 3: Persist Steam & game version metadata
    if not args.check:
        cfg = load_config()
        if detected_game_ver:
            cfg["game-version"] = detected_game_ver
        cfg["steam-build-id"] = current_build_id
        cfg["assembly_sha256"] = current_sha256
        save_config(cfg, quiet=True)
        print(f"{GREEN}[+] Updated Steam & game version metadata in config.json{NC}")

        # Step 4: Compile binaries
        print_banner("Step 3: Compilation & Link")
        run_build(args.build_type)

    print_banner("Update Complete")


if __name__ == "__main__":
    main()
