#!/usr/bin/env python3
"""
Steam environment discovery, GameAssembly.dll resolution, SHA-256 hashing,
and TaskBarHero game-version detection.
"""

import os
import re
import hashlib
import platform

from config_store import APP_ID, PROJECT_ROOT


def find_unity_dll(app_id=APP_ID):
    steam_paths = []
    if platform.system() == "Windows":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"
            ) as key:
                steam_path = winreg.QueryValueEx(key, "SteamPath")[0]
                steam_paths.append(steam_path)
        except Exception:
            pass
        for p in [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"]:
            if os.path.exists(p) and p not in steam_paths:
                steam_paths.append(p)
    elif platform.system() == "Linux":
        for p in [
            "/data/SteamLibrary",
            os.path.expanduser("~/.steam/steam"),
            os.path.expanduser("~/.local/share/Steam"),
        ]:
            if os.path.exists(p):
                steam_paths.append(p)

    library_folders = []
    for sp in steam_paths:
        if sp not in library_folders:
            library_folders.append(sp)
        vdf_path = os.path.join(sp, "steamapps", "libraryfolders.vdf")
        if os.path.exists(vdf_path):
            try:
                with open(vdf_path, "r", encoding="utf-8") as f:
                    for p in re.findall(r'"path"\s+"([^"]+)"', f.read()):
                        clean_path = p.replace("\\\\", "\\")
                        if clean_path not in library_folders:
                            library_folders.append(clean_path)
            except Exception:
                pass

    for lib in library_folders:
        manifest_path = os.path.join(lib, "steamapps", f"appmanifest_{app_id}.acf")
        if os.path.exists(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    match = re.search(
                        r'"installdir"\s+"([^"]+)"', f.read(), re.IGNORECASE
                    )
                    if match:
                        dll_path = os.path.join(
                            lib,
                            "steamapps",
                            "common",
                            match.group(1),
                            "GameAssembly.dll",
                        )
                        if os.path.exists(dll_path):
                            print(
                                f"[+] Found GameAssembly.dll via AppID {app_id} at: {dll_path}"
                            )
                            return dll_path
            except Exception as e:
                print(f"[-] Error reading manifest: {e}")

    fallback_path = os.path.join(PROJECT_ROOT, "GameAssembly.dll")
    if os.path.exists(fallback_path):
        return fallback_path
    return None


def find_steam_manifest(dll_path, app_id=APP_ID):
    if not dll_path or not os.path.exists(dll_path):
        return None

    current = os.path.dirname(os.path.abspath(dll_path))
    for _ in range(4):
        parent = os.path.dirname(current)
        if (
            os.path.basename(current).lower() == "common"
            and os.path.basename(parent).lower() == "steamapps"
        ):
            manifest = os.path.join(parent, f"appmanifest_{app_id}.acf")
            if os.path.exists(manifest):
                return manifest
        current = parent

    for p in [
        "/data/SteamLibrary",
        os.path.expanduser("~/.steam/steam"),
        os.path.expanduser("~/.local/share/Steam"),
    ]:
        candidate = os.path.join(p, "steamapps", f"appmanifest_{app_id}.acf")
        if os.path.exists(candidate):
            return candidate
    return None


def read_manifest_info(manifest_path):
    info = {"buildid": "unknown", "installdir": "unknown"}
    if not manifest_path or not os.path.exists(manifest_path):
        return info

    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            content = f.read()
        for key in info:
            match = re.search(rf'"{key}"\s+"([^"]+)"', content, re.IGNORECASE)
            if match:
                info[key] = match.group(1)
    except Exception:
        pass
    return info


def get_file_sha256(filepath):
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def detect_game_version(game_dir):
    """Read game version from Version.txt, falling back to globalgamemanagers."""
    version_txt = os.path.join(game_dir, "Version.txt")
    if os.path.exists(version_txt):
        try:
            with open(version_txt, "r", encoding="utf-8") as f:
                ver = f.read().strip()
            if re.match(r"^\d+\.\d+\.\d+", ver):
                return ver
        except Exception:
            pass

    ggm_path = os.path.join(game_dir, "TaskBarHero_Data", "globalgamemanagers")
    if os.path.exists(ggm_path):
        try:
            with open(ggm_path, "rb") as f:
                raw = f.read()
            matches = sorted(
                set(m.group(0).decode() for m in re.finditer(rb"\b1\.\d+\.\d+\b", raw))
            )
            if len(matches) == 1:
                return matches[0]
        except Exception:
            pass
    return None
