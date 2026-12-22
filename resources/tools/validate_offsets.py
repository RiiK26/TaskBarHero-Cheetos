#!/usr/bin/env python3
"""
TaskBarHero — Struct Field Offset Validator & Synchronizer (config.json).
Validates and synchronizes struct field offsets in config.json against resources/dump/dump.cs.

Usage:
  validate_offsets.py            # dry run validation
  validate_offsets.py --update   # synchronize shifted offsets to config.json
"""

import os
import sys
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_store import DUMP_FILE, NC, RED, YELLOW, load_config, save_config
from dump_resolver import parse_dump_fields

TARGET_CLASSES = [
    "HeroInfoData",
    "SaveManager",
    "PlayerSaveData",
    "HeroSaveData",
    "CurrencySaveData",
    "RuneSaveData",
    "CubeLevelSaveData",
    "CubeRecipeSaveData",
    "CubeStaticFields",
    "StageManager",
]

FIELD_MAPPINGS = {
    "PlayerSaveData": {
        "BoxData": "BoxBucketUseBoxList",
        "CurrencySaveDatas": "currenySaveDatas",
    }
}


def validate_and_sync(update=False, dump_path=DUMP_FILE):
    dump_data, _ = parse_dump_fields(dump_path)
    if not dump_data:
        print(f"[-] Dump file not found at {dump_path}")
        return False

    cfg = load_config()
    cfg_offsets = cfg.get("offsets", {})

    print(f"[*] Validating offsets against {os.path.basename(dump_path)}...")
    mismatches = matched = 0

    for cls_name in TARGET_CLASSES:
        if cls_name not in dump_data:
            print(f"  [?] Class {cls_name} not found in dump.cs")
            continue

        dump_fields = dump_data[cls_name]
        cfg_cls = cfg_offsets.get(cls_name, {})

        for field_name, expected_offset in cfg_cls.items():
            mapped_name = FIELD_MAPPINGS.get(cls_name, {}).get(field_name, field_name)
            actual_offset = dump_fields.get(mapped_name) or dump_fields.get(field_name)
            if not actual_offset:
                for df, off in dump_fields.items():
                    if df.lower() in (mapped_name.lower(), field_name.lower()):
                        actual_offset = off
                        break

            if actual_offset:
                if int(expected_offset, 16) == int(actual_offset, 16):
                    matched += 1
                else:
                    print(
                        f"  {YELLOW}[SHIFT]{NC} {cls_name}.{field_name}: {expected_offset} -> {actual_offset}"
                    )
                    mismatches += 1
                    if update:
                        cfg_cls[field_name] = actual_offset
            else:
                print(
                    f"  {RED}[MISSING]{NC} {cls_name}.{field_name} (expected {expected_offset})"
                )
                mismatches += 1

    print(f"\nResult: {matched} matched, {mismatches} shifted/missing.")
    if update and mismatches > 0:
        cfg["offsets"] = cfg_offsets
        save_config(cfg)
    return mismatches == 0


def main():
    parser = argparse.ArgumentParser(description="TaskBarHero Struct Offset Validator")
    parser.add_argument(
        "--update", action="store_true", help="Sync shifted offsets to config.json"
    )
    parser.add_argument("--dump", default=DUMP_FILE, help="Path to dump.cs")
    args = parser.parse_args()
    sys.exit(0 if validate_and_sync(update=args.update, dump_path=args.dump) else 1)


if __name__ == "__main__":
    main()
