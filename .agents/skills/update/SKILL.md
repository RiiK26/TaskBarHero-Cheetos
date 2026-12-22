---
name: update
description: >-
  Updates TaskBarHero-Cheetos after a Steam game patch (AppID 3678970) by
  checking Steam build metadata, scanning or regenerating GameAssembly.dll AOB
  signatures, validating and synchronizing IL2CPP struct offsets from dump.cs,
  and rebuilding TBH-Cheetos.exe and speedhack.dll. Use when the user asks to
  update the cheat, refresh offsets or signatures, or run the TaskBarHero
  update procedure.
---

# TaskBarHero-Cheetos Update Skill

Follow this procedure whenever *TaskBarHero* (Steam AppID `3678970`) receives a patch and `resources/dump/dump.cs` is refreshed (the dump.cs are Git-Ignored).

For architecture details, the full feature resolution matrix, and diagnostic runbooks, see [architecture-and-troubleshooting.md](./references/architecture-and-troubleshooting.md).

## Procedure

### 1. Run the Unified Update Pipeline
Start with a dry-run inspection or routine update:

```bash
./scripts/update --check                     # Dry-run inspection (no file writes)
./scripts/update                             # Routine update: detect build/version, scan 23 AOBs, sync RVAs, build
./scripts/update --repair --sync-fields      # Full patch update (after re-dumping dump.cs)
```

`./scripts/update` automatically:
- Compares Steam Build ID (`appmanifest_3678970.acf`), `GameAssembly.dll` SHA-256, and `game-version` (`Version.txt` / `globalgamemanagers`) against `config.json`.
- Checks whether `resources/dump/dump.cs` is newer than `GameAssembly.dll`.
- Checks the `RuneInfoData` unique `RuneKey` count in `sharedassets0.assets` against `src/scanner/PlayerDataFinder.cpp`'s `[min, max]` invariant.
- Scans all 23 signatures (plus verifies `Cube_GetLevel` bytecode extraction for `CubeLevelEditor.cpp`), syncs shifted RVAs to tab-indented `config.json` and `clang-format`ted `src/core/Signatures.h`, and rebuilds `TBH-Cheetos.exe` and `speedhack.dll`.
- With `--repair`, automatically resolves broken/ambiguous RVAs from `dump.cs` and regenerates **only** the broken targets.
- With `--sync-fields`, validates and syncs struct offsets (including `SaveManager`, `CubeStaticFields`, and dynamic obfuscated classes `wg`/`wn`/`StatContainer`) to both `config.json` and `src/core/Il2CppOffsets.h`.
- Add `--force` to run even when build metadata already matches.

### 2. Repair Broken or Ambiguous AOB Signatures (Manual / Targeted)
If Step 1 reports any `[BROKEN]` or `[AMBIG]` signature and `--repair` was not used (or a new method signature couldn't be resolved automatically):

1. Ensure `resources/dump/dump.cs` is freshly dumped from the patched `GameAssembly.dll`:
   ```bash
   Il2CppDumper.exe GameAssembly.dll global-metadata.dat resources/dump/
   ```
2. Regenerate **only** the broken signatures using RVAs resolved from `dump.cs` (preserving all already-working resilient patterns):
   ```bash
   python3 resources/tools/aobgenerator.py generate --broken-only --from-dump --update
   python3 resources/tools/aobgenerator.py scan --update
   ```
3. To regenerate a specific signature after manually updating its `rva` in `config.json`:
   ```bash
   python3 resources/tools/aobgenerator.py generate --target <SignatureName> --update
   ```

### 3. Validate and Synchronize Struct Layout Offsets (Standalone)
If you want to run offset validation/synchronization independently of `./scripts/update --sync-fields`:

1. Validate and sync `config.json` offsets (includes `SaveManager` and `CubeStaticFields`):
   ```bash
   python3 resources/tools/validate_offsets.py --update
   ```
2. Sync C++ header offsets (`src/core/Il2CppOffsets.h`, including dynamic `wg`, `wn`, `StatContainer`, and `CubeStaticOffsets`):
   ```bash
   python3 resources/tools/UpdateOffsets.py resources/dump/dump.cs src/core/Il2CppOffsets.h
   ```
3. If `updater.py` reports a **Rune count DRIFT**, update the range check in `src/scanner/PlayerDataFinder.cpp` while preserving `validInnerCount == 5` and never dropping key `0`.

### 4. Build and Verify
Confirm all checks pass cleanly:

```bash
cmake --build build -j$(nproc)
python3 resources/tools/aobgenerator.py scan
python3 resources/tools/validate_offsets.py
```

**Validation checklist:**
- `aobgenerator.py scan` reports `23 OK, 0 moved, 0 broken` and `Cube_GetLevel bytecode check [OK]`.
- `validate_offsets.py` reports `0 shifted/missing` (including `SaveManager` and `CubeStaticFields`).
- `Rune count invariant` reports `OK`.
- `config.json` (tab-indented), `src/core/Signatures.h`, and `src/core/Il2CppOffsets.h` are in sync.
- `build/TBH-Cheetos.exe` and `build/speedhack.dll` compile cleanly with no errors.

## Quick Command Reference

```bash
./scripts/update                                                              # Automated routine update
./scripts/update --check                                                      # Dry-run status, signatures, offsets & rune check
./scripts/update --force                                                      # Force rescan & rebuild
./scripts/update --repair --sync-fields                                       # Full patch update (auto-repair broken sigs + sync offsets)
python3 resources/tools/aobgenerator.py scan --update                         # Scan 23 AOBs & sync moved RVAs
python3 resources/tools/aobgenerator.py generate --broken-only --from-dump --update  # Repair only broken AOBs from dump.cs
python3 resources/tools/aobgenerator.py generate --target <Name> --update     # Regenerate one specific AOB
python3 resources/tools/validate_offsets.py --update                          # Sync config.json offsets from dump.cs
python3 resources/tools/UpdateOffsets.py resources/dump/dump.cs src/core/Il2CppOffsets.h
cmake --build build -j$(nproc)                                                # Direct build
./scripts/launch_linux.sh                                                     # Launch with Proton/Wine
```
