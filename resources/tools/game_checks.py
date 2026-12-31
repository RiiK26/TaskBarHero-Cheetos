#!/usr/bin/env python3
"""
Pre-flight and runtime-invariant verification checks:
- dump.cs freshness relative to GameAssembly.dll
- RuneInfoData unique RuneKey count vs PlayerDataFinder.cpp range
  (supports both unpacked sharedassets0.assets and UnityFS data.unity3d)
- Cube_GetLevel bytecode extraction compatibility for CubeLevelEditor.cpp
"""

import os
import re
import struct

from config_store import DUMP_FILE, GREEN, NC, PLAYER_FINDER_CPP, RED, YELLOW


def _lz4_decompress_block(src, out_len):
    try:
        import lz4.block

        return lz4.block.decompress(src, uncompressed_size=out_len)
    except ImportError:
        pass

    out = bytearray()
    i = 0
    n = len(src)
    while i < n and len(out) < out_len:
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while True:
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        out.extend(src[i : i + lit_len])
        i += lit_len
        if i >= n or len(out) >= out_len:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        match_len = (token & 0x0F) + 4
        if match_len == 19:
            while True:
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        start = len(out) - offset
        for k in range(match_len):
            out.append(out[start + k])
    return bytes(out)


def _read_sharedassets0(game_dir):
    """Read sharedassets0.assets directly or extract it from UnityFS data.unity3d."""
    data_dir = os.path.join(game_dir, "TaskBarHero_Data")
    unpacked = os.path.join(data_dir, "sharedassets0.assets")
    if os.path.exists(unpacked):
        with open(unpacked, "rb") as f:
            return f.read()

    bundle_path = os.path.join(data_dir, "data.unity3d")
    if not os.path.exists(bundle_path):
        return None

    with open(bundle_path, "rb") as f:
        data = f.read()

    pos = 0

    def read_cstr():
        nonlocal pos
        end = data.index(b"\x00", pos)
        val = data[pos:end].decode("utf-8", errors="ignore")
        pos = end + 1
        return val

    if read_cstr() != "UnityFS":
        return None
    fmt_ver = struct.unpack_from(">I", data, pos)[0]
    pos += 4
    read_cstr()  # player version
    read_cstr()  # engine version
    _, comp_info_sz, uncomp_info_sz, flags = struct.unpack_from(">QIII", data, pos)
    pos += 20

    if fmt_ver >= 7:
        pos = (pos + 15) & ~15

    if flags & 0x80:
        info_raw = data[len(data) - comp_info_sz :]
        blocks_start = pos
    else:
        info_raw = data[pos : pos + comp_info_sz]
        blocks_start = pos + comp_info_sz
        if flags & 0x200:
            blocks_start = (blocks_start + 15) & ~15

    comp_type = flags & 0x3F
    if comp_type in (2, 3):
        info = _lz4_decompress_block(info_raw, uncomp_info_sz)
    elif comp_type == 0:
        info = info_raw
    else:
        return None

    ipos = 16  # skip 16-byte hash
    blk_cnt = struct.unpack_from(">I", info, ipos)[0]
    ipos += 4
    blocks = []
    for _ in range(blk_cnt):
        us, cs, bf = struct.unpack_from(">IIH", info, ipos)
        ipos += 10
        blocks.append((us, cs, bf))

    node_cnt = struct.unpack_from(">I", info, ipos)[0]
    ipos += 4
    target = None
    for _ in range(node_cnt):
        noff, nsz, _ = struct.unpack_from(">QQI", info, ipos)
        ipos += 20
        nend = info.index(b"\x00", ipos)
        nname = info[ipos:nend].decode("utf-8", errors="ignore")
        ipos = nend + 1
        if nname == "sharedassets0.assets":
            target = (noff, nsz)

    if not target:
        return None

    noff, nsz = target
    cur_u = 0
    cur_c = blocks_start
    chunks = []
    for us, cs, bf in blocks:
        if cur_u + us > noff and cur_u < noff + nsz:
            braw = data[cur_c : cur_c + cs]
            bc = bf & 0x3F
            dec = _lz4_decompress_block(braw, us) if bc in (2, 3) else braw
            s0 = max(0, noff - cur_u)
            s1 = min(us, noff + nsz - cur_u)
            chunks.append(dec[s0:s1])
        cur_u += us
        cur_c += cs
    return b"".join(chunks)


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
    if not os.path.exists(player_finder_cpp):
        return True

    try:
        sa0 = _read_sharedassets0(game_dir)
        if not sa0:
            return True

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
