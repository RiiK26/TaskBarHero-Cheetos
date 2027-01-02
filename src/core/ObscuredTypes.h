#pragma once

#include "ProcessMemory.h"

#include <cstdint>
#include <cstring>
#include <optional>
#include <cstdio>

/* =========================================================================
 * ACTk Obscured Types — Encrypt / Decrypt / Read / Write
 *
 * Based on reverse-engineering of CodeStage Anti-Cheat Toolkit (ACTk)
 * from il2cppDumper output:
 *
 * ObscuredLong struct layout (from il2cpp.h):
 *   int32_t hash;            // offset +0x00  (4 bytes + 4 padding)
 *   int64_t hiddenValue;     // offset +0x08  (8 bytes)
 *   int64_t currentCryptoKey;// offset +0x10  (8 bytes)
 *   int64_t fakeValue;       // offset +0x18  (8 bytes)
 *   Total: 0x20 (32 bytes)
 *
 * ObscuredInt struct layout:
 *   int32_t hash;            // offset +0x00  (4 bytes)
 *   int32_t hiddenValue;     // offset +0x04  (4 bytes)
 *   int32_t currentCryptoKey;// offset +0x08  (4 bytes)
 *   int32_t fakeValue;       // offset +0x0C  (4 bytes)
 *   Total: 0x10 (16 bytes)
 *
 * ObscuredFloat struct layout:
 *   int32_t hash;            // offset +0x00  (4 bytes)
 *   int32_t hiddenValue;     // offset +0x04  (4 bytes)
 *   int32_t currentCryptoKey;// offset +0x08  (4 bytes)
 *   float   fakeValue;       // offset +0x0C  (4 bytes)
 *   ACTkByte4 hiddenValueOldByte4; // offset +0x10 (4 bytes)
 *   Total: 0x14 (20 bytes)
 *
 * ObscuredDouble struct layout:
 *   int32_t hash;            // offset +0x00  (4 bytes + 4 padding)
 *   int64_t hiddenValue;     // offset +0x08  (8 bytes)
 *   int64_t currentCryptoKey;// offset +0x10  (8 bytes)
 *   double  fakeValue;       // offset +0x18  (8 bytes)
 *   ACTkByte8 hiddenValueOldByte8; // offset +0x20 (8 bytes)
 *   Total: 0x28 (40 bytes)
 *
 * Encryption (TaskBarHero v1.4.0 / ACTk v6.8.0):
 *   - ObscuredInt:   hidden = (plain ^ key) + key;  decrypt = (hidden - key) ^ key
 *   - ObscuredFloat: hidden = SwapBytes1And2(floatBits ^ key)
 *   - ObscuredLong:  hidden = plain ^ key (legacy)
 *   - ObscuredDouble: hidden = bits ^ key (legacy)
 *
 * Hash validation (v1.4.0 ACTk v6.8.0):
 *   - ObscuredInt / ObscuredFloat: modified 32-bit FNV-1a over the 4 value bytes
 *       init = 0x811C9DC6, prime = 0x01000192, final |= 1
 *   - ObscuredLong:   (int)(value ^ (value >> 32))
 *   - ObscuredDouble: (int)(bits ^ (bits >> 32))
 * ========================================================================= */

namespace ObscuredOffsets
{
  // ObscuredLong
  namespace Long
  {
    constexpr int Hash      = 0x00;
    constexpr int Hidden    = 0x08;
    constexpr int CryptoKey = 0x10;
    constexpr int FakeValue = 0x18;
    constexpr int Size      = 0x20;
  }  // namespace Long

  // ObscuredInt
  namespace Int
  {
    constexpr int Hash      = 0x00;
    constexpr int Hidden    = 0x04;
    constexpr int CryptoKey = 0x08;
    constexpr int FakeValue = 0x0C;
    constexpr int Size      = 0x10;
  }  // namespace Int

  // ObscuredFloat
  namespace Float
  {
    constexpr int Hash      = 0x00;
    constexpr int Hidden    = 0x04;
    constexpr int CryptoKey = 0x08;
    constexpr int FakeValue = 0x0C;
    constexpr int Size      = 0x14;
  }  // namespace Float

  // ObscuredDouble
  namespace Double
  {
    constexpr int Hash      = 0x00;
    constexpr int Hidden    = 0x08;
    constexpr int CryptoKey = 0x10;
    constexpr int FakeValue = 0x18;
    constexpr int Size      = 0x28;
  }  // namespace Double
}  // namespace ObscuredOffsets

/* -----------------------------------------------------------------------
 * Hash & cipher helpers — verified against TaskBarHero v1.4.0 (ACTk v6.8.0)
 * ----------------------------------------------------------------------- */

// ACTk v6.8.0 modified FNV-1a 32-bit hash (used by ObscuredInt & ObscuredFloat)
inline int32_t ComputeObscuredFnvHash32(uint32_t bits)
{
  uint32_t h = 0x811C9DC6u;
  h          = (h ^ (bits & 0xFFu)) * 0x01000192u;
  h          = (h ^ ((bits >> 8) & 0xFFu)) * 0x01000192u;
  h          = (h ^ ((bits >> 16) & 0xFFu)) * 0x01000192u;
  h          = (h ^ ((bits >> 24) & 0xFFu)) * 0x01000192u;
  return static_cast<int32_t>(h | 1u);
}

// ACTk v6.8.0 byte shuffle for ObscuredFloat (swaps byte 1 and byte 2)
inline uint32_t SwapObscuredFloatBytes(uint32_t v)
{
  return (v & 0xFF0000FFu) | ((v & 0x00FF0000u) >> 8) | ((v & 0x0000FF00u) << 8);
}

// Matches .NET Int64.GetHashCode() by XORing the upper and lower 32-bit halves
inline int32_t ComputeObscuredLongHash(int64_t value) { return (int32_t) (value ^ (value >> 32)); }

// ObscuredInt hash (v1.4.0 ACTk FNV-1a)
inline int32_t ComputeObscuredIntHash(int32_t value) { return ComputeObscuredFnvHash32(static_cast<uint32_t>(value)); }

// ObscuredFloat hash (v1.4.0 ACTk FNV-1a over IEEE-754 float bits)
inline int32_t ComputeObscuredFloatHash(float value)
{
  uint32_t bits = 0;
  std::memcpy(&bits, &value, sizeof(uint32_t));
  return ComputeObscuredFnvHash32(bits);
}

// .NET Double.GetHashCode(): long bits = *(long*)&value; return (int)(bits ^ (bits >> 32));
// But if value == 0, returns 0 (handles -0.0)
inline int32_t ComputeObscuredDoubleHash(double value)
{
  if (value == 0.0)
    return 0;
  int64_t bits;
  std::memcpy(&bits, &value, sizeof(int64_t));
  return (int32_t) (bits ^ (bits >> 32));
}

/* -----------------------------------------------------------------------
 * Read helpers — decrypt an ObscuredType at a given memory address
 * ----------------------------------------------------------------------- */

struct ObscuredLongResult
{
  int32_t hash;
  int64_t hiddenValue;
  int64_t cryptoKey;
  int64_t fakeValue;
  int64_t decryptedValue;
  bool    hashValid;
};

struct ObscuredIntResult
{
  int32_t hash;
  int32_t hiddenValue;
  int32_t cryptoKey;
  int32_t fakeValue;
  int32_t decryptedValue;
  bool    hashValid;
};

struct ObscuredFloatResult
{
  int32_t hash;
  int32_t hiddenValue;
  int32_t cryptoKey;
  float   fakeValue;
  float   decryptedValue;
  bool    hashValid;
};

struct ObscuredDoubleResult
{
  int32_t hash;
  int64_t hiddenValue;
  int64_t cryptoKey;
  double  fakeValue;
  double  decryptedValue;
  bool    hashValid;
};

class ObscuredTypeHelper
{
public:
  explicit ObscuredTypeHelper(ProcessMemory& mem) :
      m_mem(mem)
  {
  }

  // =====================================================================
  // ObscuredLong
  // =====================================================================

  std::optional<ObscuredLongResult> ReadObscuredLong(uintptr_t addr) const
  {
    auto hash   = m_mem.ReadInt32(addr + ObscuredOffsets::Long::Hash);
    auto hidden = m_mem.ReadInt64(addr + ObscuredOffsets::Long::Hidden);
    auto key    = m_mem.ReadInt64(addr + ObscuredOffsets::Long::CryptoKey);
    auto fake   = m_mem.ReadInt64(addr + ObscuredOffsets::Long::FakeValue);

    if (!hash || !hidden || !key || !fake)
      return std::nullopt;

    ObscuredLongResult r;
    r.hash           = *hash;
    r.hiddenValue    = *hidden;
    r.cryptoKey      = *key;
    r.fakeValue      = *fake;
    r.decryptedValue = *hidden ^ *key;  // XOR decrypt
    r.hashValid      = (*hash == ComputeObscuredLongHash(r.decryptedValue));
    return r;
  }

  bool WriteObscuredLong(uintptr_t addr, int64_t newValue) const
  {
    // Read current crypto key
    auto key = m_mem.ReadInt64(addr + ObscuredOffsets::Long::CryptoKey);
    if (!key)
      return false;

    struct
    {
      int32_t hash;
      int32_t pad;
      int64_t hidden;
      int64_t key;
      int64_t fake;
    } data;

    data.hash   = ComputeObscuredLongHash(newValue);
    data.pad    = 0;
    data.hidden = newValue ^ *key;
    data.key    = *key;
    data.fake   = newValue;

    // Write all fields atomically to prevent AntiCheat race conditions
    return m_mem.WriteBytes(addr, &data, sizeof(data));
  }

  // =====================================================================
  // ObscuredInt (ACTk v6.8.0: hidden = (plain ^ key) + key)
  // =====================================================================

  std::optional<ObscuredIntResult> ReadObscuredInt(uintptr_t addr) const
  {
    struct RawObscuredInt
    {
      int32_t hash;
      int32_t hidden;
      int32_t key;
      int32_t fake;
    } raw{};

    if (!m_mem.ReadBytes(addr, &raw, sizeof(raw)))
      return std::nullopt;

    uint32_t uHidden = static_cast<uint32_t>(raw.hidden);
    uint32_t uKey    = static_cast<uint32_t>(raw.key);
    int32_t  plain   = static_cast<int32_t>((uHidden - uKey) ^ uKey);

    ObscuredIntResult r;
    r.hash           = raw.hash;
    r.hiddenValue    = raw.hidden;
    r.cryptoKey      = raw.key;
    r.fakeValue      = raw.fake;
    r.decryptedValue = plain;
    r.hashValid      = (raw.hash == ComputeObscuredIntHash(plain));
    return r;
  }

  bool WriteObscuredInt(uintptr_t addr, int32_t newValue) const
  {
    auto existing = ReadObscuredInt(addr);
    if (!existing)
      return false;

    uint32_t uKey = static_cast<uint32_t>(existing->cryptoKey);
    if (uKey == 0)
      uKey = 0x44444444u;  // Non-zero key prevents ACTk uninitialized-struct reset

    uint32_t uVal = static_cast<uint32_t>(newValue);

    struct RawObscuredInt
    {
      int32_t hash;
      int32_t hidden;
      int32_t key;
      int32_t fake;
    } data{};

    data.hash   = ComputeObscuredIntHash(newValue);
    data.hidden = static_cast<int32_t>((uVal ^ uKey) + uKey);
    data.key    = static_cast<int32_t>(uKey);
    // Preserve fakeValue == 0 when ObscuredCheatingDetector is inactive
    data.fake = (existing->fakeValue == 0 && existing->decryptedValue != 0) ? 0 : newValue;

    return m_mem.WriteBytes(addr, &data, sizeof(data));
  }

  // =====================================================================
  // ObscuredFloat (ACTk v6.8.0: hidden = SwapBytes1And2(bits ^ key))
  // =====================================================================

  std::optional<ObscuredFloatResult> ReadObscuredFloat(uintptr_t addr) const
  {
    struct RawObscuredFloat
    {
      int32_t hash;
      int32_t hidden;
      int32_t key;
      float   fake;
    } raw{};

    if (!m_mem.ReadBytes(addr, &raw, sizeof(raw)))
      return std::nullopt;

    uint32_t decryptedBits = SwapObscuredFloatBytes(static_cast<uint32_t>(raw.hidden)) ^ static_cast<uint32_t>(raw.key);
    float    decrypted     = 0.0f;
    std::memcpy(&decrypted, &decryptedBits, sizeof(float));

    ObscuredFloatResult r;
    r.hash           = raw.hash;
    r.hiddenValue    = raw.hidden;
    r.cryptoKey      = raw.key;
    r.fakeValue      = raw.fake;
    r.decryptedValue = decrypted;
    r.hashValid      = (raw.hash == ComputeObscuredFloatHash(decrypted));
    return r;
  }

  bool WriteObscuredFloat(uintptr_t addr, float newValue) const
  {
    auto existing = ReadObscuredFloat(addr);
    if (!existing)
      return false;

    uint32_t uKey = static_cast<uint32_t>(existing->cryptoKey);
    if (uKey == 0)
      uKey = 0x44444444u;

    uint32_t newValueBits = 0;
    std::memcpy(&newValueBits, &newValue, sizeof(uint32_t));

    struct RawObscuredFloat
    {
      int32_t hash;
      int32_t hidden;
      int32_t key;
      float   fake;
    } data{};

    data.hash   = ComputeObscuredFloatHash(newValue);
    data.hidden = static_cast<int32_t>(SwapObscuredFloatBytes(newValueBits ^ uKey));
    data.key    = static_cast<int32_t>(uKey);
    data.fake   = (existing->fakeValue == 0.0f && existing->decryptedValue != 0.0f) ? 0.0f : newValue;

    // Atomic 16-byte write to avoid AntiCheat race conditions
    return m_mem.WriteBytes(addr, &data, sizeof(data));
  }

  // =====================================================================
  // ObscuredDouble
  // =====================================================================

  std::optional<ObscuredDoubleResult> ReadObscuredDouble(uintptr_t addr) const
  {
    auto hash   = m_mem.ReadInt32(addr + ObscuredOffsets::Double::Hash);
    auto hidden = m_mem.ReadInt64(addr + ObscuredOffsets::Double::Hidden);
    auto key    = m_mem.ReadInt64(addr + ObscuredOffsets::Double::CryptoKey);

    if (!hash || !hidden || !key)
      return std::nullopt;

    // Read fakeValue as double
    double fakeValue = 0.0;
    auto   fakeBytes = m_mem.ReadInt64(addr + ObscuredOffsets::Double::FakeValue);
    if (fakeBytes) {
      int64_t fb = *fakeBytes;
      std::memcpy(&fakeValue, &fb, sizeof(double));
    }

    // Decrypt: XOR the int64 representations, then reinterpret as double
    int64_t decryptedBits = *hidden ^ *key;
    double  decrypted;
    std::memcpy(&decrypted, &decryptedBits, sizeof(double));

    ObscuredDoubleResult r;
    r.hash           = *hash;
    r.hiddenValue    = *hidden;
    r.cryptoKey      = *key;
    r.fakeValue      = fakeValue;
    r.decryptedValue = decrypted;
    r.hashValid      = (*hash == ComputeObscuredDoubleHash(decrypted));
    return r;
  }

  bool WriteObscuredDouble(uintptr_t addr, double newValue) const
  {
    auto key = m_mem.ReadInt64(addr + ObscuredOffsets::Double::CryptoKey);
    if (!key)
      return false;

    int64_t newValueBits;
    std::memcpy(&newValueBits, &newValue, sizeof(int64_t));
    int64_t newHidden = newValueBits ^ *key;
    int32_t newHash   = ComputeObscuredDoubleHash(newValue);

    // Write fakeValue as raw bits
    bool ok = true;
    ok &= m_mem.WriteInt64(addr + ObscuredOffsets::Double::Hidden, newHidden);
    ok &= m_mem.WriteInt64(addr + ObscuredOffsets::Double::FakeValue, newValueBits);
    ok &= m_mem.WriteInt32(addr + ObscuredOffsets::Double::Hash, newHash);
    return ok;
  }

  // =====================================================================
  // Debug: Dump an ObscuredLong to stdout
  // =====================================================================

  void DumpObscuredLong(uintptr_t addr, const char* label = "ObscuredLong") const
  {
    auto r = ReadObscuredLong(addr);
    if (!r) {
      printf("[%s] Failed to read at 0x%llX\n", label, (unsigned long long) addr);
      return;
    }
    printf(
      "[%s @ 0x%llX] hash=%08X hidden=%lld key=%lld fake=%lld decrypted=%lld hashValid=%s\n", label,
      (unsigned long long) addr, r->hash, (long long) r->hiddenValue, (long long) r->cryptoKey,
      (long long) r->fakeValue, (long long) r->decryptedValue, r->hashValid ? "YES" : "NO"
    );
  }

  void DumpObscuredInt(uintptr_t addr, const char* label = "ObscuredInt") const
  {
    auto r = ReadObscuredInt(addr);
    if (!r) {
      printf("[%s] Failed to read at 0x%llX\n", label, (unsigned long long) addr);
      return;
    }
    printf(
      "[%s @ 0x%llX] hash=%08X hidden=%d key=%d fake=%d decrypted=%d hashValid=%s\n", label, (unsigned long long) addr,
      r->hash, r->hiddenValue, r->cryptoKey, r->fakeValue, r->decryptedValue, r->hashValid ? "YES" : "NO"
    );
  }

  void DumpObscuredDouble(uintptr_t addr, const char* label = "ObscuredDouble") const
  {
    auto r = ReadObscuredDouble(addr);
    if (!r) {
      printf("[%s] Failed to read at 0x%llX\n", label, (unsigned long long) addr);
      return;
    }
    printf(
      "[%s @ 0x%llX] hash=%08X hidden=%lld key=%lld fake=%.2f decrypted=%.2f hashValid=%s\n", label,
      (unsigned long long) addr, r->hash, (long long) r->hiddenValue, (long long) r->cryptoKey, r->fakeValue,
      r->decryptedValue, r->hashValid ? "YES" : "NO"
    );
  }

private:
  ProcessMemory& m_mem;
};
