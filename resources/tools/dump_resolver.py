#!/usr/bin/env python3
"""
Shared Il2CppDumper dump.cs parser.
Resolves both struct field offsets (including dynamic obfuscated classes:
SaveManager, wg, wn, StatContainer, CubeStaticFields, Monster.ExpHeuristic)
and target method RVAs for all tracked AOB signatures.
"""

import os
import re

from config_store import DUMP_FILE

CLASS_DEF_RE = re.compile(
    r"^\s*(?:public|private|protected|internal)?\s*(?:sealed|abstract|static)?\s*(?:class|struct)\s+([^:\s]+)"
)
FIELD_RE = re.compile(
    r"^\s*(?:\[[^\]]*\]\s*)?(?:(?:public|private|protected|internal|static|readonly|const|new|volatile)\s+)+"
    r"([A-Za-z0-9_<>\[\], .?]+?)\s+([^\s;]+)\s*;\s*//\s*(0x[0-9A-Fa-f]+)"
)
RVA_RE = re.compile(r"//\s*RVA:\s*(0x[0-9A-Fa-f]+)(.*)")
GENERIC_RVA_RE = re.compile(r"^\s*\|-RVA:\s*(0x[0-9A-Fa-f]+)")
METHOD_RE = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|static|virtual|override|abstract|sealed|extern|new|unsafe|async)\s+)+"
    r"([A-Za-z0-9_<>,.\[\]?]+)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)"
)

ACTK_DETECTORS = {
    "InjectionDetector",
    "SpeedHackDetector",
    "TimeCheatingDetector",
    "ObscuredCheatingDetector",
    "WallHackDetector",
}


def parse_dump_fields(dump_path=DUMP_FILE, verbose=False):
    """Parse all classes/fields from dump.cs and derive dynamic obfuscated class layouts.

    Returns (classes, dynamic_names) where:
      - classes[ClassName][FieldName] = offset_hex
      - dynamic_names = {"SaveManager": ..., "wg": ..., "wn": ..., "StatContainer": ...}
    """
    if not dump_path or not os.path.exists(dump_path):
        return None, {}

    classes = {}
    full_class_fields = {}  # full_name -> [(type_str, field_name, offset_hex)]
    backing_fields = {}  # full_name -> [(type_str, offset_hex)]

    with open(dump_path, "r", encoding="utf-8", errors="ignore") as f:
        cur_full = None
        cur_short = None
        for line in f:
            cm = CLASS_DEF_RE.search(line)
            if cm:
                cur_full = cm.group(1)
                cur_short = cur_full.split(".")[-1]
                classes.setdefault(cur_short, {})
                full_class_fields.setdefault(cur_full, [])
                continue

            if not cur_full:
                continue

            fm = FIELD_RE.match(line)
            if fm:
                ftype, fname, offset = fm.group(1).strip(), fm.group(2), fm.group(3)
                classes[cur_short][fname] = offset
                full_class_fields[cur_full].append((ftype, fname, offset))
                if "k__BackingField" in fname:
                    backing_fields.setdefault(cur_full, []).append((ftype, offset))

    # Identify dynamic obfuscated classes
    dynamic = {
        "SaveManager": None,
        "StatContainer": None,
        "wg": None,
        "wn": None,
    }

    for cls, fields in full_class_fields.items():
        types = {t for t, _, _ in fields}
        if (
            not dynamic["SaveManager"]
            and "AccountSaveData" in types
            and "PlayerSaveData" in types
        ):
            dynamic["SaveManager"] = cls
        if not dynamic["StatContainer"] and "Dictionary<StatType, float>" in types:
            dynamic["StatContainer"] = cls
        if (
            not dynamic["wg"]
            and cls != "HeroInfoData"
            and "HeroInfoData" in types
            and "Hero" in types
        ):
            dynamic["wg"] = cls

    if dynamic["StatContainer"]:
        for cls, bfields in backing_fields.items():
            for t, off in bfields:
                if t == dynamic["StatContainer"]:
                    dynamic["wn"] = cls
                    classes.setdefault("wn", {})["StatContainerBackingField"] = off
                    break
            if dynamic["wn"]:
                break

    if dynamic["SaveManager"]:
        sm_map = {}
        for t, _, off in full_class_fields[dynamic["SaveManager"]]:
            if t == "AccountSaveData":
                sm_map["AccountSaveData"] = off
            elif t == "PlayerSaveData":
                sm_map["PlayerSaveData"] = off
        classes["SaveManager"] = sm_map

    if dynamic["StatContainer"]:
        dict_offsets = [
            off
            for t, _, off in full_class_fields[dynamic["StatContainer"]]
            if t == "Dictionary<StatType, float>"
        ]
        if len(dict_offsets) >= 2:
            classes["StatContainer"] = {
                "StatsDictA": dict_offsets[0],
                "StatsDictB": dict_offsets[1],
            }

    if dynamic["wg"]:
        wg_map = {}
        for t, _, off in full_class_fields[dynamic["wg"]]:
            if t == "HeroInfoData" and "HeroInfoDataRef" not in wg_map:
                wg_map["HeroInfoDataRef"] = off
            elif t == "Hero" and "HeroBackRef" not in wg_map:
                wg_map["HeroBackRef"] = off
        classes["wg"] = wg_map

    # Monster.ExpHeuristic (last float before EStageType)
    last_float = None
    for t, _, off in full_class_fields.get("Monster", []):
        if t == "float":
            last_float = off
        elif t == "EStageType" and last_float:
            classes.setdefault("Monster", {})["ExpHeuristic"] = last_float
            break

    # CubeStaticFields (zt.Cube static fields)
    cube_fields = full_class_fields.get("zt.Cube", [])
    if cube_fields:
        cube_static = {}
        for idx, (t, _, off) in enumerate(cube_fields):
            if t == "ObscuredInt" and "CubeLevel" not in cube_static:
                cube_static["CubeLevel"] = off
            elif t == "ObscuredFloat" and "CubeExp" not in cube_static:
                cube_static["CubeExp"] = off
            elif (
                t == "int"
                and idx >= 1
                and idx + 2 < len(cube_fields)
                and cube_fields[idx - 1][0] == "float"
                and cube_fields[idx + 1][0] == "bool"
                and cube_fields[idx + 2][0] == "bool"
            ):
                cube_static["MaxCubeLevel"] = off
        if cube_static:
            classes["CubeStaticFields"] = cube_static

    if verbose:
        print(f"[*] Dynamically identified SaveManager: {dynamic['SaveManager']}")
        print(f"[*] Dynamically identified wg: {dynamic['wg']}")
        print(f"[*] Dynamically identified wn: {dynamic['wn']}")
        print(f"[*] Dynamically identified StatContainer: {dynamic['StatContainer']}")

    return classes, dynamic


def resolve_rvas_from_dump(dump_path=DUMP_FILE):
    """Resolve method RVAs for all tracked AOB signature targets from dump.cs."""
    resolved = {}
    if not dump_path or not os.path.exists(dump_path):
        return resolved

    _, dynamic = parse_dump_fields(dump_path)
    save_mgr_cls = dynamic.get("SaveManager") or "SaveManager"

    cur_cls = None
    last_rva = None
    last_rva_meta = ""
    last_calls = ""
    last_is_icf = False
    awaiting_generic_slot11 = False
    pending_generic_rva = None
    seen_abuse_is_blocked = False

    with open(dump_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            cm = CLASS_DEF_RE.search(line)
            if cm:
                cur_cls = cm.group(1)
                last_rva = None
                last_rva_meta = ""
                last_calls = ""
                last_is_icf = False
                awaiting_generic_slot11 = False
                pending_generic_rva = None
                seen_abuse_is_blocked = False
                continue

            if not cur_cls:
                continue

            # Generic instantiation for ACTkDetectorBase<object> Slot 11
            if cur_cls.startswith("ACTkDetectorBase<"):
                if "Slot: 11" in line and "RVA: -1" in line:
                    awaiting_generic_slot11 = True
                    continue
                if awaiting_generic_slot11:
                    gm = GENERIC_RVA_RE.match(line)
                    if gm:
                        pending_generic_rva = gm.group(1)
                        continue
                    if pending_generic_rva and "|-ACTkDetectorBase<object>." in line:
                        resolved.setdefault(
                            "ACTkDetectorBase_OnCheatingDetected",
                            pending_generic_rva.lower(),
                        )
                        awaiting_generic_slot11 = False
                        pending_generic_rva = None
                        continue
                    if "*/" in line:
                        awaiting_generic_slot11 = False
                        pending_generic_rva = None

            rm = RVA_RE.search(line)
            if rm:
                last_rva = rm.group(1).lower()
                last_rva_meta = rm.group(2)
                last_calls = ""
                last_is_icf = False
                continue

            if not last_rva:
                continue

            stripped = line.lstrip()
            if stripped.startswith("// Calls:"):
                last_calls = stripped
                continue
            if "Compiler-Merged Stub" in stripped:
                last_is_icf = True
                continue
            if stripped.startswith(("//", "[")):
                continue

            mm = METHOD_RE.match(line)
            if mm:
                ret_type, mname, params = mm.group(1), mm.group(2), mm.group(3).strip()

                if cur_cls == "PlayerSaveData":
                    if mname == "PreSave":
                        resolved["PlayerSaveData_PreSave"] = last_rva
                    elif mname == "PostLoad":
                        resolved["PlayerSaveData_PostLoad"] = last_rva
                elif cur_cls == save_mgr_cls:
                    if mname == "Awake":
                        resolved["SaveManager_Awake"] = last_rva
                    elif mname == "OnApplicationQuit":
                        resolved["SaveManager_OnApplicationQuit"] = last_rva
                elif cur_cls == "StageManager":
                    if mname == "Update":
                        resolved["StageManager_Update"] = last_rva
                    elif mname == "Start":
                        resolved["StageManager_Start"] = last_rva
                elif cur_cls == "Time" and mname == "set_timeScale":
                    resolved["Time_set_timeScale"] = last_rva
                elif cur_cls == "StageBoxRequestAbuseGuard":
                    if ret_type == "bool" and "out float" in params:
                        resolved["StageBoxRequestAbuseGuard_IsBlocked"] = last_rva
                        seen_abuse_is_blocked = True
                    elif (
                        seen_abuse_is_blocked
                        and "StageBoxRequestAbuseGuard_RecordRequest" not in resolved
                        and ret_type == "void"
                        and params == ""
                        and "public " in line
                    ):
                        resolved["StageBoxRequestAbuseGuard_RecordRequest"] = last_rva
                elif cur_cls in ACTK_DETECTORS:
                    if "Slot: 18" in last_rva_meta:
                        resolved[f"{cur_cls}_DetectorCore"] = last_rva
                    elif mname == "Update" and cur_cls in (
                        "SpeedHackDetector",
                        "TimeCheatingDetector",
                        "WallHackDetector",
                    ):
                        resolved[f"{cur_cls}_Update"] = last_rva
                    elif mname == "FixedUpdate" and cur_cls == "WallHackDetector":
                        resolved["WallHackDetector_FixedUpdate"] = last_rva
                    elif (
                        cur_cls == "TimeCheatingDetector"
                        and ret_type == "bool"
                        and params == ""
                        and "public " in line
                        and not last_is_icf
                        and not last_calls
                    ):
                        resolved["TimeCheatingDetector_CheckOnlineTime"] = last_rva
                    elif cur_cls == "ObscuredCheatingDetector":
                        if (
                            ret_type == "void"
                            and "object b, object c" in params
                            and "bool" not in params
                        ):
                            resolved["ObscuredCheatingDetector_OnCheatingType"] = (
                                last_rva
                            )
                        elif (
                            ret_type == "void"
                            and "bool b, object c, object d" in params
                        ):
                            resolved["ObscuredCheatingDetector_OnCheatingValue"] = (
                                last_rva
                            )
                elif cur_cls == "zt.Cube":
                    if (
                        ret_type == "int"
                        and params == ""
                        and "public static " in line
                        and "op_Implicit" in last_calls
                    ):
                        resolved.setdefault("Cube_GetLevel", last_rva)

            last_rva = None
            last_rva_meta = ""
            last_calls = ""
            last_is_icf = False

    return resolved


def resolve_class_method_rvas(dump_path=DUMP_FILE, needed_rvas=None):
    """Resolve explicit (ClassName, MethodName) RVA pairs (used by UpdateOffsets.py)."""
    result = dict(needed_rvas or {})
    if not result or not dump_path or not os.path.exists(dump_path):
        return result

    cur_cls = None
    last_rva = None
    last_rva_meta = ""

    with open(dump_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            cm = CLASS_DEF_RE.search(line)
            if cm:
                cur_cls = cm.group(1)
                last_rva = None
                last_rva_meta = ""
                continue

            if not cur_cls:
                continue

            rm = RVA_RE.search(line)
            if rm:
                last_rva = rm.group(1)
                last_rva_meta = rm.group(2)
                continue

            if not last_rva:
                continue

            if line.lstrip().startswith(("//", "[")):
                continue

            mm = METHOD_RE.match(line)
            if mm:
                mname = mm.group(2)
                if (cur_cls, mname) in result and result[(cur_cls, mname)] is None:
                    result[(cur_cls, mname)] = last_rva
                if cur_cls in ACTK_DETECTORS and "Slot: 18" in last_rva_meta:
                    if (cur_cls, "DetectorCore") in result:
                        result[(cur_cls, "DetectorCore")] = last_rva

            last_rva = None
            last_rva_meta = ""

    return result
