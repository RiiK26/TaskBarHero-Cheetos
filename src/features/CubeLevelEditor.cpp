#include "CubeLevelEditor.h"
#include "../core/AOBScanner.h"
#include "../core/ObscuredTypes.h"
#include "../core/Signatures.h"

#include <algorithm>
#include <cstring>
#include <iomanip>
#include <sstream>
#include <vector>

namespace
{
  std::string FormatHex(uintptr_t val)
  {
    std::ostringstream oss;
    oss << std::hex << std::uppercase << val;
    return oss.str();
  }
}  // namespace

void CubeLevelEditor::Reset()
{
  m_gameAssemblyBase = 0;
  m_staticFieldsAddr = 0;
  m_levelOffset      = CubeStaticOffsets::CubeLevel;
  m_currentLevel     = 0;
  m_currentExp       = 0.0f;
  m_maxLevel         = 100;
  m_isReady          = false;
}

bool CubeLevelEditor::ResolveStaticFields(std::string* outError)
{
  if (!m_mem.IsAttached()) {
    if (outError)
      *outError = "[Cube] Not attached to game.";
    return false;
  }

  auto modInfo = m_mem.FindModule(L"GameAssembly.dll");
  if (!modInfo) {
    if (outError)
      *outError = "[Cube] GameAssembly.dll not found.";
    return false;
  }

  // Detect process restart / ASLR relocation
  if (m_gameAssemblyBase != modInfo->base) {
    Reset();
    m_gameAssemblyBase = modInfo->base;
  }

  if (m_staticFieldsAddr != 0)
    return true;

  // 1. Locate zt.Cube.lep (Cube_GetLevel) via AOB scan, falling back to RVA
  AOBScanner scanner(m_mem);
  uintptr_t  fnAddr  = 0;
  bool       fromSig = false;

  if (Signatures::Cube_GetLevel.aob && Signatures::Cube_GetLevel.aob[0] != '\0') {
    fnAddr = scanner.ScanModulePattern(L"GameAssembly.dll", Signatures::Cube_GetLevel.aob);
    if (fnAddr != 0)
      fromSig = true;
  }
  if (fnAddr == 0 && Signatures::Cube_GetLevel.rva != 0) {
    fnAddr = m_gameAssemblyBase + Signatures::Cube_GetLevel.rva;
  }
  if (fnAddr == 0) {
    if (outError)
      *outError = "[Cube] Failed to locate Cube_GetLevel in GameAssembly.dll.";
    return false;
  }

  // 2. Read function bytes and extract RIP-relative zt.Cube_TypeInfo pointer:
  //    48 8B 05 <disp32>          ; mov rax, [rip + disp32]  (TypeInfo*)
  //    48 8B 80 B8 00 00 00       ; mov rax, [rax + 0xB8]    (static_fields*)
  constexpr size_t     kReadSize = 128;
  std::vector<uint8_t> code(kReadSize);
  if (!m_mem.ReadBytes(fnAddr, code.data(), code.size())) {
    if (outError)
      *outError = "[Cube] Failed to read Cube_GetLevel instructions.";
    return false;
  }

  uintptr_t typeInfoSlot = 0;
  size_t    matchEnd     = 0;
  for (size_t i = 0; i + 14 <= code.size(); ++i) {
    if (
      code[i] == 0x48 && code[i + 1] == 0x8B && code[i + 2] == 0x05 && code[i + 7] == 0x48 && code[i + 8] == 0x8B
      && code[i + 9] == 0x80 && code[i + 10] == 0xB8 && code[i + 11] == 0x00 && code[i + 12] == 0x00
      && code[i + 13] == 0x00
    ) {
      int32_t disp = 0;
      std::memcpy(&disp, &code[i + 3], sizeof(int32_t));
      typeInfoSlot = static_cast<uintptr_t>(static_cast<int64_t>(fnAddr + i + 7) + static_cast<int64_t>(disp));
      matchEnd     = i + 14;
      break;
    }
  }

  if (typeInfoSlot == 0) {
    if (outError)
      *outError = "[Cube] Could not extract zt.Cube TypeInfo pointer from Cube_GetLevel.";
    return false;
  }

  // Optionally cross-check ObscuredInt CubeLevel offset from `movups xmm0, [rax + disp32]` (0F 10 80 <off32>)
  m_levelOffset = CubeStaticOffsets::CubeLevel;
  for (size_t i = matchEnd; i + 7 <= code.size(); ++i) {
    if (code[i] == 0x0F && code[i + 1] == 0x10 && code[i + 2] == 0x80) {
      int32_t off = 0;
      std::memcpy(&off, &code[i + 3], sizeof(int32_t));
      if (off > 0 && off < 0x1000) {
        m_levelOffset = off;
      }
      break;
    }
  }

  // 3. Dereference TypeInfo -> static_fields
  auto typeInfoPtr = m_mem.ReadPointer(typeInfoSlot);
  if (!typeInfoPtr || *typeInfoPtr < 0x10000) {
    if (outError)
      *outError = "[Cube] zt.Cube TypeInfo is not initialized yet. Enter the game first.";
    return false;
  }

  auto staticFieldsPtr = m_mem.ReadPointer(*typeInfoPtr + Il2CppTypeInfoOffsets::StaticFields);
  if (!staticFieldsPtr || *staticFieldsPtr < 0x10000) {
    if (outError)
      *outError = "[Cube] zt.Cube static_fields not initialized yet. Enter the game first.";
    return false;
  }

  m_staticFieldsAddr = *staticFieldsPtr;
  (void) fromSig;
  return true;
}

bool CubeLevelEditor::Refresh(std::string* outMessage)
{
  std::string err;
  if (!ResolveStaticFields(&err)) {
    m_isReady = false;
    if (outMessage)
      *outMessage = err;
    return false;
  }

  ObscuredTypeHelper obscured(m_mem);

  auto levelOpt = obscured.ReadObscuredInt(m_staticFieldsAddr + m_levelOffset);
  if (!levelOpt || !levelOpt->hashValid || levelOpt->decryptedValue < 1 || levelOpt->decryptedValue > 1000) {
    // Clear cached pointer in case the game reloaded/reinitialized static fields
    m_staticFieldsAddr = 0;
    m_isReady          = false;
    if (outMessage)
      *outMessage = "[Cube] Failed to read valid Cube Level (hash mismatch or game not loaded).";
    return false;
  }

  m_currentLevel    = levelOpt->decryptedValue;

  uintptr_t expAddr = m_staticFieldsAddr + CubeStaticOffsets::CubeExp + (m_levelOffset - CubeStaticOffsets::CubeLevel);
  auto      expOpt  = obscured.ReadObscuredFloat(expAddr);
  if (expOpt && expOpt->hashValid) {
    m_currentExp = expOpt->decryptedValue;
  }

  auto maxOpt = m_mem.ReadInt32(m_staticFieldsAddr + CubeStaticOffsets::MaxCubeLevel);
  if (maxOpt && *maxOpt >= 1 && *maxOpt <= 500) {
    m_maxLevel = *maxOpt;
  }

  m_isReady = true;

  if (outMessage) {
    std::ostringstream oss;
    oss << "[Cube] Level " << m_currentLevel << " / " << m_maxLevel << " (EXP: " << std::fixed << std::setprecision(1)
        << m_currentExp << ") @ 0x" << FormatHex(m_staticFieldsAddr);
    *outMessage = oss.str();
  }
  return true;
}

std::string CubeLevelEditor::SetCubeLevel(int32_t targetLevel, bool resetExp)
{
  if (!m_isReady || m_staticFieldsAddr == 0) {
    std::string refreshMsg;
    if (!Refresh(&refreshMsg)) {
      return refreshMsg;
    }
  }

  int32_t clamped = std::clamp(targetLevel, 1, m_maxLevel);

  ObscuredTypeHelper obscured(m_mem);

  // Verify live memory is still valid before writing
  auto before = obscured.ReadObscuredInt(m_staticFieldsAddr + m_levelOffset);
  if (!before || !before->hashValid) {
    m_staticFieldsAddr = 0;
    m_isReady          = false;
    return "[Cube] Stale Cube pointer detected. Click Refresh Cube Level and try again.";
  }

  if (!obscured.WriteObscuredInt(m_staticFieldsAddr + m_levelOffset, clamped)) {
    return "[Cube] Failed to write Cube Level to memory.";
  }

  if (resetExp) {
    // Only write CubeExp if its current ObscuredFloat hash validates cleanly
    uintptr_t expAddr =
      m_staticFieldsAddr + CubeStaticOffsets::CubeExp + (m_levelOffset - CubeStaticOffsets::CubeLevel);
    auto expBefore = obscured.ReadObscuredFloat(expAddr);
    if (expBefore && expBefore->hashValid) {
      obscured.WriteObscuredFloat(expAddr, 0.0f);
    }
  }

  // Read back and verify hash integrity
  auto after = obscured.ReadObscuredInt(m_staticFieldsAddr + m_levelOffset);
  if (!after || !after->hashValid || after->decryptedValue != clamped) {
    return "[Cube] Write verification failed! Cube Level did not match expected value.";
  }

  m_currentLevel = after->decryptedValue;
  if (resetExp) {
    uintptr_t expAddr =
      m_staticFieldsAddr + CubeStaticOffsets::CubeExp + (m_levelOffset - CubeStaticOffsets::CubeLevel);
    auto expAfter = obscured.ReadObscuredFloat(expAddr);
    if (expAfter && expAfter->hashValid) {
      m_currentExp = expAfter->decryptedValue;
    }
  }

  std::ostringstream oss;
  oss << "[Cube] Set Cube Level to " << m_currentLevel << " / " << m_maxLevel
      << ". Reopen Cube UI in-game to refresh; close both game & app to sync Steam Cloud.";
  return oss.str();
}
