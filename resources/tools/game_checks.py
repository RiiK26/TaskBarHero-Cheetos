#!/usr/bin/env python3
"""
Pre-flight and runtime-invariant verification checks:
- dump.cs freshness relative to GameAssembly.dll
- RuneInfoData unique RuneKey count vs PlayerDataFinder.cpp range
- Cube_GetLevel bytecode extraction compatibility for CubeLevelEditor.cpp
"""

import os
import re
import struct

from config_store import DUMP_FILE, GREEN, NC, PLAYER_FINDER_CPP, RED, YELLOW


def check_dump_freshness(dll_path, dump_path=DUMP_FILE):
    if not os.path.exists(dump_path):
        print(
            f"{YELLOW}[!]{NC} resources/dump/dump.cs not found. "
            "Re-dump with Il2CppDumper before --sync-fields or --repair."
        )
        return False

    if os.path.getmtime(dump_path) < os.path.getmtime(dll_path):
        print(
            f"{YELLOW}[!]{NC} resources/dump/dump.cs is OLDER than GameAssembly.dll — "
            "re-run Il2CppDumper before trusting offset sync!"
        )
        return False

    print(f"{GREEN}[+]{NC} dump.cs freshness: OK (newer than GameAssembly.dll)")
    return True


def check_rune_count_invariant(game_dir, player_finder_cpp=PLAYER_FINDER_CPP):
    assets_path = os.path.join(game_dir, "TaskBarHero_Data", "sharedassets0.assets")
    if not os.path.exists(assets_path) or not os.path.exists(player_finder_cpp):
        return True

    try:
        with open(assets_path, "rb") as f:
            sa0 = f.read()
        idx = sa0.find(b"RuneKey,")
        if idx == -1:
            return True

        chunk = sa0[idx : idx + 250000].decode("utf-8", errors="ignore")
        keys = set()
        for line in chunk.splitlines()[1:]:
            m = re.match(r"^(\d+),", line)
            if not m:
                break
            keys.add(int(m.group(1)))

        rune_count = len(keys)
        with open(player_finder_cpp, "r", encoding="utf-8") as f:
            cpp = f.read()
        rm = re.search(r"val\s*>=\s*(\d+)\s*&&\s*val\s*<=\s*(\d+)", cpp)
        if not rm:
            return True

        lo, hi = int(rm.group(1)), int(rm.group(2))
        if lo <= rune_count <= hi:
            print(
                f"{GREEN}[+]{NC} Rune count invariant: OK "
                f"({rune_count} unique RuneKeys inside [{lo}, {hi}])"
            )
            return True

        print(
            f"{RED}[!]{NC} Rune count DRIFT: sharedassets0.assets has {rune_count} unique RuneKeys, "
            f"outside PlayerDataFinder.cpp range [{lo}, {hi}]!"
        )
        return False
    except Exception as e:
        print(f"{YELLOW}[!]{NC} Could not verify rune count invariant: {e}")
        return True


def verify_cube_get_level(img, cfg):
    """Verify Cube_GetLevel bytecode still matches CubeLevelEditor.cpp's extraction pattern."""
    cube_sig = cfg.get("signatures", {}).get("Cube_GetLevel")
    if not cube_sig:
        return True

    rva = int(cube_sig.get("rva", "0"), 16)
    if rva == 0:
        return False

    code = img.read(rva, 128)
    if not code:
        print(f"  {RED}[FAIL]{NC}   Cube_GetLevel bytecode unreadable")
        return False

    typeinfo_slot = None
    level_off = None
    for i in range(len(code) - 14):
        if (
            code[i : i + 3] == b"\x48\x8b\x05"
            and code[i + 7 : i + 14] == b"\x48\x8b\x80\xb8\x00\x00\x00"
        ):
            disp = struct.unpack_from("<i", code, i + 3)[0]
            typeinfo_slot = rva + i + 7 + disp
            for j in range(i + 14, len(code) - 7):
                if code[j : j + 3] == b"\x0f\x10\x80":
                    level_off = struct.unpack_from("<i", code, j + 3)[0]
                    break
            break

    if typeinfo_slot is None or level_off is None:
        print(
            f"  {RED}[FAIL]{NC}   Cube_GetLevel extraction pattern mismatch "
            "(update CubeLevelEditor.cpp)"
        )
        return False

    expected_hex = (
        cfg.get("offsets", {}).get("CubeStaticFields", {}).get("CubeLevel", "0x268")
    )
    if level_off != int(expected_hex, 16):
        print(
            f"  {YELLOW}[SHIFT]{NC}  Cube_GetLevel movups offset 0x{level_off:X} != config {expected_hex}"
        )
        return False

    print(
        f"  {GREEN}[OK]{NC}      Cube_GetLevel bytecode check "
        f"(TypeInfo slot 0x{typeinfo_slot:X}, CubeLevel +0x{level_off:X})"
    )
    return True
