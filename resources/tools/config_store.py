#!/usr/bin/env python3
"""
Shared project paths, tab-indented config.json I/O, formatting helpers, and CLI styling.
"""

import os
import sys
import json
import shutil
import subprocess

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(TOOLS_DIR, "../.."))

CONFIG_FILE = os.path.join(PROJECT_ROOT, "config.json")
DUMP_FILE = os.path.join(PROJECT_ROOT, "resources", "dump", "dump.cs")
SIGNATURES_HEADER = os.path.join(PROJECT_ROOT, "src", "core", "Signatures.h")
OFFSETS_HEADER = os.path.join(PROJECT_ROOT, "src", "core", "Il2CppOffsets.h")
PLAYER_FINDER_CPP = os.path.join(PROJECT_ROOT, "src", "scanner", "PlayerDataFinder.cpp")

APP_ID = "3678970"

# ANSI Colors
RED = "\033[0;31m"
GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
CYAN = "\033[0;36m"
PURPLE = "\033[0;35m"
BOLD = "\033[1m"
NC = "\033[0m"


def print_banner(title):
    print(f"{PURPLE}")
    print("=" * 68)
    print(f"  {title.center(64)}")
    print("=" * 68)
    print(f"{NC}")


def load_config(path=CONFIG_FILE):
    if not os.path.exists(path):
        sys.exit(f"{RED}[-] Error: config.json not found at {path}{NC}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg, path=CONFIG_FILE, quiet=False):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent="\t")
        f.write("\n")
    if not quiet:
        print(f"[+] Updated {path}")


def format_cpp_file(path):
    clang_fmt = shutil.which("clang-format")
    if clang_fmt and os.path.exists(path):
        subprocess.run([clang_fmt, "-i", path], check=False)
