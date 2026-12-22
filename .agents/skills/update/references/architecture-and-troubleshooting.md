# Architecture, Feature Matrix & Troubleshooting Reference

## 1. Architecture: Methods vs Struct Offsets

*TaskBarHero-Cheetos* targets the Unity 64-bit IL2CPP Windows release (Steam AppID `3678970`). Features operate via two distinct mechanisms:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                          Feature Implementation                        │
└───────────────────┬────────────────────────────────┬───────────────────┘
                    │                                │
                    ▼                                ▼
       【Executable Bytecode / Guards】       【Data Layout / Struct Fields】
  • AOB Signatures (`*_SIG`)                • Byte Offsets & Field Offsets
  • Dynamic Module Scan (`AOBScanner`)      • Read/Written via `ProcessMemory`
  • Handled by `aobgenerator.py`            • Handled by `validate_offsets.py`
                                              & `UpdateOffsets.py`
  • Managed in `config.json` &              • Defined in `Il2CppOffsets.h` &
    `src/core/Signatures.h`                   `config.json`
  • Examples: DetectorCore, Update loops,   • Examples: HeroKey, HeroExp, MaxHp,
    Abuse Guards, Master Dispatch             StatsDictA, RuneSaveData, BoxData
```

### Method Hooks & Executable Code (AOB Signatures)
- **Mechanism:** Neutralized via byte patching (`xor eax, eax; ret`) in `src/features/AntiCheatBypass.h`, hooked via MinHook in `src/features/speedhack.cpp`, or resolved for game managers.
- **Resilience:** The pattern scanner finds functions dynamically at runtime using wildcarded byte patterns (`??` masking RIP-relative displacements and branch targets).
- **Maintenance:** Managed in `config.json` (23 core signatures) and synchronized to `src/core/Signatures.h` via `resources/tools/aobgenerator.py`.

### Struct Member Offsets & Memory Layout (Data Offsets)
- **Mechanism:** Direct memory reads/writes via typed wrappers in `src/core/ProcessMemory.h`.
- **Resilience:** Cannot be signature-scanned directly (pure data structures in heap memory).
- **Maintenance:** Centralized in `src/core/Il2CppOffsets.h` and `config.json`. Synchronized from `resources/dump/dump.cs` using `resources/tools/validate_offsets.py` and `resources/tools/UpdateOffsets.py`. All container readers (`Il2CppStatDictionary.h`, `Il2CppDictionaryReader.h`, `Il2CppListReader.h`) consume these centralized offsets directly without local duplicate definitions.

---

## 2. Feature Resolution Matrix

| Module | Feature | Resolution Strategy | Identifier / Offset | Source Files |
| :--- | :--- | :--- | :--- | :--- |
| **AntiCheat** | **Master Dispatcher** | **AOB Signature** | `ACTkDetectorBase.OnCheatingDetected` | `src/features/AntiCheatBypass.h`, `src/core/Signatures.h` |
| **AntiCheat** | **Detector Cores** | **AOB Signature** | `InjectionDetector`, `SpeedHackDetector`, `TimeCheatingDetector`, `ObscuredCheatingDetector`, `WallHackDetector` | `src/features/AntiCheatBypass.h`, `src/core/Signatures.h` |
| **AntiCheat** | **Polling Watchdogs** | **AOB Signature** | `Update`, `FixedUpdate` (SpeedHack, TimeCheating, WallHack) | `src/features/AntiCheatBypass.h`, `src/core/Signatures.h` |
| **AntiCheat** | **Abuse Guard** | **AOB Signature** | `StageBoxRequestAbuseGuard.IsBlocked`, `RecordRequest` | `src/features/AntiCheatBypass.h`, `src/core/Signatures.h` |
| **Engine / Time** | **Engine Time Scale** | **AOB Signature** | `Time_set_timeScale` | `src/core/Signatures.h`, `config.json` |
| **Game Flow** | **Stage Management** | **AOB Signature** | `StageManager_Start`, `StageManager_Update` | `src/core/Signatures.h`, `config.json` |
| **Save Engine** | **Save Lifecycle** | **AOB Signature** | `SaveManager_Awake`, `SaveManager_OnApplicationQuit`, `PlayerSaveData_PreSave`, `PlayerSaveData_PostLoad` | `src/core/Signatures.h`, `config.json` |
| **Cube** | **Cube Level Editor** | **AOB Signature + Static Fields** | `Cube_GetLevel` (`zt.Cube` TypeInfo -> `+0xB8` -> `CubeStaticOffsets`: `CubeLevel`, `CubeExp`, `MaxCubeLevel`) + ACTk v6.8.0 codecs | `src/features/CubeLevelEditor.cpp`, `src/core/ObscuredTypes.h`, `src/core/Il2CppOffsets.h` |
| **Speedhack** | **Engine Delta Scale** | **MinHook DLL** | Intercepts `UnityPlayer.dll` callers (`QPC`, `timeGetTime`, `GetTickCount`) | `src/features/speedhack.cpp` |
| **God Mode** | **Stat Overwrites** | **Centralized Offsets** | `Ze_StatsDictA`, `Ze_StatsDictB`, `Il2CppDictOffsets` | `src/features/GodMode.h`, `src/core/Il2CppStatDictionary.h`, `src/core/Il2CppOffsets.h` |
| **EXP Mod** | **Hero Experience** | **Centralized Offsets** | `HeroSaveData.HeroExp` | `src/features/ExpMultiplier.cpp`, `src/core/ObscuredTypes.h`, `src/core/Il2CppOffsets.h` |
| **Runes** | **Rune Max Level** | **Centralized Offsets + Trace** | `PlayerSaveData.RuneSaveData`, `Il2CppDictOffsets`, dict scan `[253, 270]` | `src/scanner/PlayerDataFinder.cpp`, `src/features/RuneUnlocker.cpp`, `src/core/Il2CppOffsets.h` |

---

## 3. Diagnostic & Troubleshooting Runbook

### Case A: Signature Broken or Ambiguous
- **Symptom:** `aobgenerator.py` reports `[BROKEN]` or `[AMBIG]`.
- **Cause:** Upstream compiler inlined the function or altered loop structure.
- **Fix:** Ensure `resources/dump/dump.cs` is freshly dumped, then run `python3 resources/tools/aobgenerator.py generate --broken-only --from-dump --update` (or `./scripts/update --repair --sync-fields`) followed by `python3 resources/tools/aobgenerator.py scan`.

### Case B: Rune Unlocker Does Not Find PlayerSaveData
- **Symptom:** Rune scan fails or takes excessive time.
- **Cause:** Rune count history shifted outside `[253, 270]` or inner dictionary validation failed.
- **Fix:** Check total unique `RuneKey` rows in `RuneInfoData` / `RuneLevelInfoData` inside `<GameDir>/TaskBarHero_Data/sharedassets0.assets` and verify `validInnerCount == 5` in `src/scanner/PlayerDataFinder.cpp`. Never loosen inner dictionary validation or drop key `0`.

### Case C: Speedhack Error 401 (BadUnauthorizedException)
- **Symptom:** Game disconnects or cloud save fails with 401 Unauthorized.
- **Cause:** Speedhack hooked calendar clocks (`GetSystemTimeAsFileTime`) or hooked calls from `GameAssembly.dll`, expiring BACKND JWT access tokens.
- **Fix:** Intercept only `UnityPlayer.dll` callers in `src/features/speedhack.cpp`; do NOT hook calendar clock APIs.

### Case D: ImGui Layout Reset or Stray `imgui.ini`
- **Symptom:** UI window position resets or a stray `imgui.ini` appears in the repository root.
- **Cause:** Launching the binary without switching directory, or overriding the dynamic executable path.
- **Fix:** `src/ui/CheetosGUI.cpp` explicitly sets `io.IniFilename` to `<exe_dir>/imgui.ini`. Ensure `scripts/launch_linux.sh` `cd`s into the executable's directory before invoking Wine/Proton.
