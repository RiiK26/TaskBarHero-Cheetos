#!/bin/bash
set -euo pipefail

EXE_NAME="TBH-Cheetos.exe"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -f "$DIR/$EXE_NAME" ]; then
    EXE_PATH="$DIR/$EXE_NAME"
elif [ -f "$DIR/build/$EXE_NAME" ]; then
    EXE_PATH="$DIR/build/$EXE_NAME"
elif [ -f "$DIR/../build/$EXE_NAME" ]; then
    EXE_PATH="$DIR/../build/$EXE_NAME"
else
    echo "Error: $EXE_NAME not found! Please build the project or place this script next to the executable."
    exit 1
fi

if ! command -v protontricks &> /dev/null; then
    echo "Error: protontricks not found. Please install protontricks."
    exit 1
fi

# The Steam App ID for TaskBarHero
APP_ID=3678970

# Resolve a Proton installation directory (e.g. ".../steamapps/common/Proton - Experimental")
# to the exact Proton name expected by protontricks' PROTON_VERSION env var.
resolve_proton_name() {
    local proton_dir="$1"
    [ -d "$proton_dir" ] || return 1

    local install_dir parent_dir
    install_dir="$(basename "$proton_dir")"
    parent_dir="$(dirname "$proton_dir")"

    # Standard Steam Proton installation: <steamapps>/common/<installdir>
    if [ "$(basename "$parent_dir")" = "common" ]; then
        local steamapps_dir acf found_dir app_name
        steamapps_dir="$(dirname "$parent_dir")"
        for acf in "$steamapps_dir"/appmanifest_*.acf; do
            [ -f "$acf" ] || continue
            found_dir="$(sed -n 's/^[[:space:]]*"installdir"[[:space:]]*"\([^"]*\)".*/\1/p' "$acf" | head -n 1)"
            if [ "$found_dir" = "$install_dir" ]; then
                app_name="$(sed -n 's/^[[:space:]]*"name"[[:space:]]*"\([^"]*\)".*/\1/p' "$acf" | head -n 1)"
                if [ -n "$app_name" ]; then
                    printf '%s\n' "$app_name"
                    return 0
                fi
            fi
        done
    fi

    # Custom compatibility tool (e.g. GE-Proton in compatibilitytools.d)
    if [ -f "$proton_dir/compatibilitytool.vdf" ]; then
        local tool_name
        tool_name="$(awk '
            tolower($0) ~ /"compat_tools"/ { in_ct=1; if ($0 ~ /\{/) depth++; next }
            in_ct && /\{/ { depth++; next }
            in_ct && depth >= 1 && /"[^"]+"/ {
                gsub(/^[[:space:]]*"|".*$/, "")
                print
                exit
            }
        ' "$proton_dir/compatibilitytool.vdf")"
        if [ -n "$tool_name" ]; then
            printf '%s\n' "$tool_name"
            return 0
        fi
    fi

    printf '%s\n' "$install_dir"
    return 0
}

# Workaround for Steam builds where appcache/appinfo.vdf was replaced by
# appcache/appinfo/, causing protontricks <= 1.14.1 to crash with FileNotFoundError
# unless PROTON_VERSION is explicitly set.
detect_proton_version() {
    local proton_dir=""

    # 1. Prefer the live Proton process currently running TaskBarHero.exe
    proton_dir="$(ps -eo args= 2>/dev/null | awk '
        tolower($0) ~ /taskbarhero\.exe/ && /\/proton[[:space:]]/ && $1 ~ /(^|\/)python3?$/ {
            sub(/^[^[:space:]]+[[:space:]]+/, "")
            sub(/\/proton[[:space:]].*$/, "")
            print
            exit
        }
    ' || true)"

    # 2. Fallback to the most recently used compatdata/<APP_ID>/config_info across Steam libraries
    if [ -z "$proton_dir" ] || [ ! -d "$proton_dir" ]; then
        local -a steam_roots=()
        [ -n "${STEAM_DIR:-}" ] && steam_roots+=("$STEAM_DIR")
        steam_roots+=(
            "$HOME/.local/share/Steam"
            "$HOME/.steam/steam"
            "$HOME/.var/app/com.valvesoftware.Steam/.local/share/Steam"
        )

        local -a lib_paths=()
        local root vdf_file lib
        for root in "${steam_roots[@]}"; do
            [ -d "$root" ] || continue
            lib_paths+=("$root")
            vdf_file="$root/steamapps/libraryfolders.vdf"
            if [ -f "$vdf_file" ]; then
                while IFS= read -r lib; do
                    [ -d "$lib" ] && lib_paths+=("$lib")
                done < <(sed -n 's/^[[:space:]]*"path"[[:space:]]*"\([^"]*\)".*/\1/p' "$vdf_file")
            fi
        done

        local best_cfg="" best_mtime=0 cfg mtime lock_file
        for lib in "${lib_paths[@]}"; do
            cfg="$lib/steamapps/compatdata/$APP_ID/config_info"
            [ -f "$cfg" ] || continue
            lock_file="$lib/steamapps/compatdata/$APP_ID/pfx.lock"
            if [ -f "$lock_file" ]; then
                mtime="$(stat -c '%Y' "$lock_file" 2>/dev/null || echo 0)"
            else
                mtime="$(stat -c '%Y' "$cfg" 2>/dev/null || echo 0)"
            fi
            if [ -z "$best_cfg" ] || [ "$mtime" -gt "$best_mtime" ]; then
                best_mtime="$mtime"
                best_cfg="$cfg"
            fi
        done

        if [ -n "$best_cfg" ]; then
            local line2
            line2="$(sed -n '2p' "$best_cfg")"
            proton_dir="$(printf '%s\n' "$line2" | sed -E 's#/(files|dist)/.*$##')"
        fi
    fi

    if [ -n "$proton_dir" ] && [ -d "$proton_dir" ]; then
        resolve_proton_name "$proton_dir"
        return 0
    fi
    return 1
}

if [ -z "${PROTON_VERSION:-}" ]; then
    DETECTED_PROTON="$(detect_proton_version || true)"
    if [ -n "$DETECTED_PROTON" ]; then
        export PROTON_VERSION="$DETECTED_PROTON"
        echo "Detected active Proton version: $PROTON_VERSION"
    fi
fi

EXE_DIR="$(cd "$(dirname "$EXE_PATH")" && pwd)"
echo "Launching $EXE_NAME from $EXE_DIR via protontricks (AppID: $APP_ID)..."
cd "$EXE_DIR"
PROTON_DEBUG=1 protontricks -c "wine \"$EXE_NAME\"" "$APP_ID"
