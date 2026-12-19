#pragma once
#include "../core/Il2CppOffsets.h"
#include "../core/ProcessMemory.h"

#include <cstdint>
#include <string>

class CubeLevelEditor
{
public:
  explicit CubeLevelEditor(ProcessMemory& mem) :
      m_mem(mem)
  {
  }

  // Clear cached pointers and state (call on detach or process restart)
  void Reset();

  // Resolve zt.Cube static_fields via Cube_GetLevel AOB (with RVA fallback)
  // and read current Cube Level, EXP, and runtime Max Cube Level.
  bool Refresh(std::string* outMessage = nullptr);

  // Set Cube Level atomically (clamped to [1, m_maxLevel]).
  // Optionally resets Cube EXP to 0.0f to prevent overflow/level-up glitches.
  std::string SetCubeLevel(int32_t targetLevel, bool resetExp = true);

  bool IsReady() const { return m_isReady; }
  int32_t GetCurrentLevel() const { return m_currentLevel; }
  float GetCurrentExp() const { return m_currentExp; }
  int32_t GetMaxLevel() const { return m_maxLevel; }
  uintptr_t GetStaticFieldsAddr() const { return m_staticFieldsAddr; }

private:
  bool ResolveStaticFields(std::string* outError);

  ProcessMemory& m_mem;
  uintptr_t      m_gameAssemblyBase = 0;
  uintptr_t      m_staticFieldsAddr = 0;
  int32_t        m_levelOffset      = CubeStaticOffsets::CubeLevel;
  int32_t        m_currentLevel     = 0;
  float          m_currentExp       = 0.0f;
  int32_t        m_maxLevel         = 100;  // Dynamically refreshed from zt.Cube.bwmh
  bool           m_isReady          = false;
};
