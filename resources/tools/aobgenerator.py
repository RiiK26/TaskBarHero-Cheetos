#!/usr/bin/env python3
"""
TaskBarHero — AOB Signature Engine for GameAssembly.dll.
Handles PE code-section scanning, Capstone-masked AOB signature generation,
and Signatures.h synchronization.

Commands:
  aobgenerator.py scan [--dll PATH] [--update]
  aobgenerator.py generate [--dll PATH] [--update] [--broken-only] [--from-dump] [--target NAME ...]
"""

import os
import re
import sys
import argparse

import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_OP_MEM, CS_OP_IMM
from capstone.x86 import X86_REG_RIP

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_store import (
    APP_ID,
    DUMP_FILE,
    GREEN,
    NC,
    RED,
    SIGNATURES_HEADER,
    YELLOW,
    format_cpp_file,
    load_config,
    save_config,
)
from dump_resolver import resolve_rvas_from_dump
from game_checks import verify_cube_get_level
from steam_env import find_unity_dll

MIN_SIG_BYTES = 16
MAX_SIG_BYTES = 256
BRANCH_GROUPS = {"jump", "call", "branch_relative"}


class Image:
    def __init__(self, path):
        print(f"[*] Loading PE image: {path}")
        self.pe = pefile.PE(path, fast_load=True)
        self.code = []
        for s in self.pe.sections:
            if s.Characteristics & 0x20000000:  # IMAGE_SCN_MEM_EXECUTE
                raw = bytes(s.get_data())
                size = min(len(raw), max(s.Misc_VirtualSize, 1))
                self.code.append(
                    (s.VirtualAddress, s.VirtualAddress + size, raw[:size])
                )
        if not self.code:
            sys.exit("[-] No executable section found in binary")

    def read(self, rva, size):
        for start, end, raw in self.code:
            if start <= rva < end:
                off = rva - start
                return raw[off : off + size]
        return None

    def find(self, regex, limit=2):
        hits = []
        for start, _, raw in self.code:
            for m in regex.finditer(raw):
                hits.append(start + m.start())
                if len(hits) >= limit:
                    return hits
        return hits


def to_regex(sig):
    parts = [
        b"." if tok in ("?", "??") else re.escape(bytes([int(tok, 16)]))
        for tok in sig.split()
    ]
    return re.compile(b"".join(parts), re.DOTALL)


def fmt(mask_bytes):
    return " ".join("??" if b is None else f"{b:02X}" for b in mask_bytes)


def masked_insn_bytes(insn):
    out = list(insn.bytes)

    def wipe(off, size):
        for i in range(off, min(off + size, len(out))):
            out[i] = None

    is_branch = any(insn.group_name(g) in BRANCH_GROUPS for g in insn.groups)
    for op in insn.operands:
        if op.type == CS_OP_MEM and insn.disp_size:
            if op.mem.base == X86_REG_RIP:
                wipe(insn.disp_offset, insn.disp_size)
        elif op.type == CS_OP_IMM and is_branch and insn.imm_size:
            wipe(insn.imm_offset, insn.imm_size)
    if insn.imm_size == 8:
        wipe(insn.imm_offset, 8)
    return out


def generate_sig(img, md, rva):
    code = img.read(rva, MAX_SIG_BYTES + 32)
    if not code:
        return None, "RVA not in an executable section"
    if code[0] == 0xCC:
        return None, "RVA points to int3 (0xCC) padding — RVA is likely stale"

    sig = []
    for insn in md.disasm(code, rva):
        sig.extend(masked_insn_bytes(insn))
        concrete = sum(b is not None for b in sig)
        if len(sig) >= MIN_SIG_BYTES and concrete >= 8:
            hits = img.find(to_regex(fmt(sig)))
            if hits == [rva]:
                while sig and sig[-1] is None:
                    sig.pop()
                return fmt(sig), None
        if len(sig) >= MAX_SIG_BYTES:
            break
    return None, f"not unique within {MAX_SIG_BYTES} bytes"


def sync_signatures_header(cfg):
    sigs = cfg.get("signatures", {})
    lines = [
        "#pragma once",
        "#include <cstdint>",
        "",
        "/* =========================================================================",
        " * AOB Signatures & Fallback RVAs",
        f" * Target: {cfg.get('project', 'TaskBarHero')} (AppID: {APP_ID})",
        " *",
        " * Generated automatically by resources/tools/aobgenerator.py.",
        " * Wildcard pattern: RIP displacements and rel32 calls/jmps masked with '??'.",
        " * ========================================================================= */",
        "",
        "namespace Signatures",
        "{",
        "  struct TargetSignature",
        "  {",
        "    const char* name;",
        "    const char* aob;",
        "    uintptr_t   rva;",
        "  };",
        "",
    ]

    for name, data in sigs.items():
        clean_name = name.replace(".", "_")
        lines.append(f"  inline constexpr TargetSignature {clean_name} = {{")
        lines.append(f'    "{name}",')
        lines.append(f'    "{data.get("signature", "")}",')
        lines.append(f"    {data.get('rva', '0x0')}")
        lines.append("  };")
        lines.append("")

    lines.append("}")
    lines.append("")

    with open(SIGNATURES_HEADER, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    format_cpp_file(SIGNATURES_HEADER)
    print(f"[+] Synchronized {SIGNATURES_HEADER}")


def cmd_scan(args):
    dll_path = args.dll or find_unity_dll()
    if not dll_path or not os.path.exists(dll_path):
        sys.exit("[-] GameAssembly.dll not found. Specify with --dll <path>")

    img = Image(dll_path)
    cfg = load_config()
    sigs = cfg.get("signatures", {})

    print(
        f"\n[*] Scanning {len(sigs)} signatures against {os.path.basename(dll_path)}..."
    )
    ok_count = moved_count = broken_count = 0

    for name, data in sigs.items():
        pattern = data.get("signature", "")
        prev_rva = int(data.get("rva", "0"), 16)
        if not pattern:
            print(f"  [EMPTY]  {name}")
            broken_count += 1
            continue

        hits = img.find(to_regex(pattern))
        if len(hits) == 0:
            print(f"  {RED}[BROKEN]{NC} {name} — pattern not found")
            broken_count += 1
        elif len(hits) > 1:
            print(
                f"  {RED}[AMBIG]{NC}  {name} — matched {len(hits)} locations ({[hex(h) for h in hits]})"
            )
            broken_count += 1
        else:
            hit = hits[0]
            if hit == prev_rva:
                print(f"  {GREEN}[OK]{NC}      {name} @ 0x{hit:X}")
                ok_count += 1
            else:
                print(f"  {YELLOW}[MOVED]{NC}   {name} @ 0x{prev_rva:X} -> 0x{hit:X}")
                data["rva"] = f"0x{hit:x}"
                moved_count += 1

    cube_ok = verify_cube_get_level(img, cfg)

    cfg["signatures_summary"] = {
        "total": len(sigs),
        "ok": ok_count,
        "moved": moved_count,
        "broken": broken_count,
    }
    print(
        f"\nSummary: {ok_count} OK, {moved_count} moved, {broken_count} broken / {len(sigs)} total."
    )

    if args.update and (moved_count > 0 or broken_count == 0):
        save_config(cfg)
        sync_signatures_header(cfg)

    return broken_count == 0 and cube_ok


def cmd_generate(args):
    dll_path = args.dll or find_unity_dll()
    if not dll_path or not os.path.exists(dll_path):
        sys.exit("[-] GameAssembly.dll not found. Specify with --dll <path>")

    img = Image(dll_path)
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    md.detail = True

    cfg = load_config()
    sigs = cfg.get("signatures", {})

    selected = list(sigs.keys())
    if args.target:
        unknown = [t for t in args.target if t not in sigs]
        if unknown:
            sys.exit(f"[-] Unknown target(s): {', '.join(unknown)}")
        selected = args.target
    elif args.broken_only:
        selected = [
            name
            for name, data in sigs.items()
            if not data.get("signature")
            or len(img.find(to_regex(data["signature"]))) != 1
        ]
        if not selected:
            print(
                "\n[+] No broken or ambiguous signatures found — nothing to regenerate."
            )
            return True

    dump_rvas = {}
    if args.from_dump:
        dump_path = args.dump or DUMP_FILE
        print(f"[*] Resolving RVAs from {dump_path}...")
        dump_rvas = resolve_rvas_from_dump(dump_path)
        print(f"[+] Resolved {len(dump_rvas)} target RVAs from dump.cs")

    print(f"\n[*] Generating signatures for {len(selected)} target(s)...")
    generated = failed = 0

    for name in selected:
        data = sigs[name]
        if name in dump_rvas:
            old_rva = data.get("rva", "0x0")
            new_rva = dump_rvas[name]
            if old_rva.lower() != new_rva.lower():
                print(f"  [*] Resolved {name} RVA from dump.cs: {old_rva} -> {new_rva}")
                data["rva"] = new_rva

        rva = int(data.get("rva", "0"), 16)
        if rva == 0:
            print(f"  [-] Skipping {name}: no RVA")
            failed += 1
            continue

        pattern, err = generate_sig(img, md, rva)
        if pattern:
            print(
                f"  {GREEN}[+] Generated{NC} {name} ({len(pattern.split())} bytes) @ 0x{rva:X}"
            )
            data["signature"] = pattern
            generated += 1
        else:
            print(f"  {RED}[-] Failed{NC}    {name} @ 0x{rva:X}: {err}")
            failed += 1

    print(f"\nResult: {generated} generated, {failed} failed.")
    if args.update and generated > 0:
        save_config(cfg)
        sync_signatures_header(cfg)
    return failed == 0


def main():
    parser = argparse.ArgumentParser(description="AOB Signature Tool for TaskBarHero")
    subparsers = parser.add_subparsers(dest="cmd")

    scan_parser = subparsers.add_parser(
        "scan", help="Scan signatures and report status"
    )
    scan_parser.add_argument("--dll", help="Path to GameAssembly.dll")
    scan_parser.add_argument(
        "--update",
        action="store_true",
        help="Sync moved RVAs to config.json and Signatures.h",
    )

    gen_parser = subparsers.add_parser(
        "generate", help="Generate unique signatures using Capstone"
    )
    gen_parser.add_argument("--dll", help="Path to GameAssembly.dll")
    gen_parser.add_argument(
        "--update",
        action="store_true",
        help="Write generated signatures to config.json and Signatures.h",
    )
    gen_parser.add_argument(
        "--broken-only",
        action="store_true",
        help="Only regenerate signatures that are currently broken or ambiguous",
    )
    gen_parser.add_argument(
        "--from-dump",
        action="store_true",
        help="Resolve target RVAs from resources/dump/dump.cs before generating",
    )
    gen_parser.add_argument(
        "--dump", help="Custom path to dump.cs (used with --from-dump)"
    )
    gen_parser.add_argument(
        "--target",
        action="append",
        help="Regenerate only the specified signature name (repeatable)",
    )

    args = parser.parse_args()
    if args.cmd == "scan":
        sys.exit(0 if cmd_scan(args) else 1)
    elif args.cmd == "generate":
        sys.exit(0 if cmd_generate(args) else 1)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
