#!/usr/bin/env python3
"""
TaskBarHero — C++ Header Offset & RVA Patcher.
Synchronizes tagged offsets (`// @[Class.Field]`) and RVAs (`// @RVA[Class.Method]`)
in C++ headers (e.g., src/core/Il2CppOffsets.h) from resources/dump/dump.cs.

Usage:
  python3 UpdateOffsets.py <path_to_dump.cs> <header1.h> [header2.h ...]
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_store import format_cpp_file
from dump_resolver import parse_dump_fields, resolve_class_method_rvas

TAG_FIELD_RE = re.compile(r"//\s*@\[([^\]\.]+)\.([^\]]+)\]")
TAG_RVA_RE = re.compile(r"//\s*@RVA\[([^\]\.]+)\.([^\]]+)\]")
FIELD_REPLACE_RE = re.compile(
    r"(=\s*)(0x[0-9A-Fa-f]+)(\s*;\s*//\s*@\[[^\]\.]+\.[^\]]+\])"
    r"(?: \[(?:CHANGED|UNCHANGED)\])?"
)
RVA_REPLACE_RE = re.compile(
    r"(,\s*)(0x[0-9A-Fa-f]+)(\s*\}\s*,\s*//\s*@RVA\[[^\]\.]+\.[^\]]+\])"
    r"(?: \[(?:CHANGED|UNCHANGED)\])?"
)


def update_offsets(dump_path, header_paths, dry_run=False):
    if not os.path.exists(dump_path):
        print(f"Error: {dump_path} not found.")
        return False

    for h in header_paths:
        if not os.path.exists(h):
            print(f"Error: {h} not found.")
            return False

    needed_offsets = {}
    needed_rvas = {}

    for h in header_paths:
        print(f"[*] Reading header file: {h}")
        with open(h, "r", encoding="utf-8") as f:
            content = f.read()
        for m in TAG_FIELD_RE.finditer(content):
            needed_offsets[(m.group(1), m.group(2))] = None
        for m in TAG_RVA_RE.finditer(content):
            needed_rvas[(m.group(1), m.group(2))] = None

    if not needed_offsets and not needed_rvas:
        print("[-] No @[Class.Field] or @RVA[Class.Method] tags found in header files.")
        return True

    print(
        f"[*] Found {len(needed_offsets)} field tags and {len(needed_rvas)} "
        f"RVA tags. Scanning dump.cs..."
    )

    classes, _ = parse_dump_fields(dump_path, verbose=True)
    if not classes:
        return False

    for cls, fld in list(needed_offsets.keys()):
        needed_offsets[(cls, fld)] = classes.get(cls, {}).get(fld)

    if needed_rvas:
        needed_rvas = resolve_class_method_rvas(dump_path, needed_rvas)

    missing_count = found_count = 0
    for (cls, fld), off in needed_offsets.items():
        if off is None:
            print(f"  [!] Missing field offset for {cls}.{fld}")
            missing_count += 1
        else:
            print(f"  [+] Field {cls}.{fld} -> {off}")
            found_count += 1

    for (cls, mth), rva in needed_rvas.items():
        if rva is None:
            print(f"  [!] Missing RVA for {cls}.{mth}")
            missing_count += 1
        else:
            print(f"  [+] RVA {cls}.{mth} -> {rva}")
            found_count += 1

    if missing_count > 0:
        print(
            f"[-] Not all offsets/RVAs were found ({missing_count} missing). Make sure names match exactly."
        )
    else:
        print("[+] All offsets and RVAs were found successfully!")

    changed_count = unchanged_count = 0

    def _make_replacer(tag_re, lookup):
        def replacer(match):
            nonlocal changed_count, unchanged_count
            prefix, old_hex, suffix = match.group(1), match.group(2), match.group(3)
            m = tag_re.search(suffix)
            if m:
                new_hex = lookup.get((m.group(1), m.group(2)))
                if new_hex:
                    if old_hex.lower() != new_hex.lower():
                        status = "CHANGED"
                        changed_count += 1
                    else:
                        status = "UNCHANGED"
                        unchanged_count += 1
                    return f"{prefix}{new_hex}{suffix} [{status}]"
            return match.group(0)

        return replacer

    field_replacer = _make_replacer(TAG_FIELD_RE, needed_offsets)
    rva_replacer = _make_replacer(TAG_RVA_RE, needed_rvas)

    if not dry_run:
        print("[*] Updating header files...")
    for h in header_paths:
        with open(h, "r", encoding="utf-8") as f:
            content = f.read()
        new_content = RVA_REPLACE_RE.sub(
            rva_replacer, FIELD_REPLACE_RE.sub(field_replacer, content)
        )
        if not dry_run:
            temp_h = h + ".tmp"
            with open(temp_h, "w", encoding="utf-8") as f:
                f.write(new_content)
            os.replace(temp_h, h)
            format_cpp_file(h)
            print(f"[*] Successfully updated {h}!")

    print("===========================================")
    print("                 SUMMARY                   ")
    print("===========================================")
    print(f"  Total Found     : {found_count}")
    print(f"  Total Missing   : {missing_count}")
    print(f"  Total Changed   : {changed_count}")
    print(f"  Total Unchanged : {unchanged_count}")
    print("===========================================")

    return missing_count == 0


def main():
    if len(sys.argv) < 3:
        print(
            "Usage: python3 UpdateOffsets.py <path_to_dump.cs> <header1.h> [header2.h ...]"
        )
        sys.exit(1)
    sys.exit(0 if update_offsets(sys.argv[1], sys.argv[2:]) else 1)


if __name__ == "__main__":
    main()
