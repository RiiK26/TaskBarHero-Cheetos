#!/usr/bin/env python3
"""
CMake configuration and parallel compilation runner for TBH-Cheetos and speedhack.dll.
"""

import os
import platform
import subprocess

from config_store import BOLD, CYAN, GREEN, NC, PROJECT_ROOT, RED


def run_build(build_type="Release"):
    print(f"\n{CYAN}[*]{NC} Building project [{BOLD}{build_type}{NC}]...")
    build_dir = os.path.join(PROJECT_ROOT, "build")

    if not os.path.exists(
        os.path.join(build_dir, "build.ninja")
    ) and not os.path.exists(os.path.join(build_dir, "Makefile")):
        toolchain_file = os.path.join(PROJECT_ROOT, "cmake", "mingw-toolchain.cmake")
        cfg_cmd = [
            "cmake",
            "-B",
            "build",
            "-S",
            ".",
            f"-DCMAKE_BUILD_TYPE={build_type}",
        ]
        if platform.system() != "Windows" and os.path.exists(toolchain_file):
            cfg_cmd.append(f"-DCMAKE_TOOLCHAIN_FILE={toolchain_file}")

        print(f"  > {' '.join(cfg_cmd)}")
        res = subprocess.run(cfg_cmd, cwd=PROJECT_ROOT)
        if res.returncode != 0:
            print(f"{RED}[!] CMake configuration failed!{NC}")
            return False

    jobs = str(os.cpu_count() or 4)
    build_cmd = ["cmake", "--build", "build", f"-j{jobs}"]
    print(f"  > {' '.join(build_cmd)}")
    res = subprocess.run(build_cmd, cwd=PROJECT_ROOT)
    if res.returncode == 0:
        print(f"{GREEN}[+] Build succeeded! Artifacts ready in build/{NC}")
        return True

    print(f"{RED}[!] Build failed with exit code {res.returncode}{NC}")
    return False
