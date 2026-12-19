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

Follow this procedure whenever *TaskBarHero* (Steam AppID `3678970`) receives a patch or `resources/dump/dump.cs` is refreshed.

For architecture details, the full feature resolution matrix, and diagnostic runbooks, see [architecture-and-troubleshooting.md](./references/architecture-and-troubleshooting.md).

## Procedure

### 1. Run the Unified Update Pipeline
Start with a status check or routine update:

```bash
./scripts/update --check   # Dry-run inspection (no file writes)
./scripts/update           # Routine update: detect build, scan 22 AOBs, sync RVAs, build
```

- Compares Steam Build ID (`appmanifest_3678970.acf`) and `GameAssembly.dll` SHA-256 against `config.json`.
- Scans all 22 signatures, syncs shifted fallback RVAs to `config.json` and `src/core/Signatures.h`, and rebuilds `TBH-Cheetos.exe` and `speedhack.dll`.
- Add `--force` to run even when build metadata already matches, and `--sync-fields` to also validate struct offsets against `resources/dump/dump.cs`.

### 2. Repair Broken or Ambiguous AOB Signatures (If Any)
If Step 1 reports any `[BROKEN]` or `[AMBIG]` signature:

1. Locate the updated method RVA in `resources/dump/dump.cs` (re-dump first if stale):
   ```bash
   Il2CppDumper.exe GameAssembly.dll global-metadata.dat resources/dump/
   ```
2. Update the target's `rva` in `config.json`.
3. Regenerate unique wildcarded signatures (`RIP` displacements and `rel32` calls/jmps masked) and verify zero broken/ambiguous hits:
   ```bash
   python3 resources/tools/aobgenerator.py generate --update
   python3 resources/tools/aobgenerator.py scan
   ```

### 3. Validate and Synchronize Struct Layout Offsets
Run whenever `resources/dump/dump.cs` has been updated or features misbehave after a major patch:

1. Validate and sync `config.json` offsets:
   ```bash
   python3 resources/tools/validate_offsets.py --update
   ```
2. Sync C++ header offsets (including dynamically resolved obfuscated classes `wg`, `wn`, and `StatContainer`) in `src/core/Il2CppOffsets.h`:
   ```bash
   python3 resources/tools/UpdateOffsets.py resources/dump/dump.cs src/core/Il2CppOffsets.h
   ```
3. Check the rune dictionary count invariant in `src/scanner/PlayerDataFinder.cpp` (keep `validInnerCount == 5` and verify the rune count range still covers the unique `RuneKey` count in `RuneInfoData` inside `<GameDir>/TaskBarHero_Data/sharedassets0.assets`).
4. Check whether `game-version` in `config.json` needs updating to match `bundleVersion` in `<GameDir>/TaskBarHero_Data/globalgamemanagers`.

### 4. Build and Verify
Rebuild and confirm all checks pass:

```bash
cmake --build build -j$(nproc)
python3 resources/tools/aobgenerator.py scan
```

**Validation checklist:**
- `aobgenerator.py scan` reports `0 broken` and `0 moved` (all 22 signatures `OK`).
- `validate_offsets.py` reports `0 shifted/missing`.
- `config.json`, `src/core/Signatures.h`, and `src/core/Il2CppOffsets.h` are in sync.
- `build/TBH-Cheetos.exe` and `build/speedhack.dll` compile cleanly with no errors.

## Quick Command Reference

```bash
./scripts/update                                        # Automated routine update
./scripts/update --check                                # Dry-run status check
./scripts/update --force                                # Force rescan & rebuild
./scripts/update --force --sync-fields                  # Rescan signatures + sync struct fields
python3 resources/tools/aobgenerator.py scan            # Scan AOB patterns
python3 resources/tools/aobgenerator.py generate --update # Regenerate AOB patterns
python3 resources/tools/validate_offsets.py --update    # Sync config.json offsets from dump.cs
python3 resources/tools/UpdateOffsets.py resources/dump/dump.cs src/core/Il2CppOffsets.h
cmake --build build -j$(nproc)                          # Direct build
./scripts/launch_linux.sh                               # Launch with Proton/Wine
```
