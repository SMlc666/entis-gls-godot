// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "mei_legacy_math.h"

#include <cstddef>
#include <cstdint>

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST)
#if (defined(__x86_64__) && defined(__SSE2__)) || (defined(__aarch64__) && defined(__ARM_NEON))
#define YZK_CODEC_MEI_BYTE_SIMD 1
#if defined(YZK_CODEC_MEI_XSIMD)
#include <xsimd/xsimd.hpp>
#elif defined(__x86_64__)
#include <emmintrin.h>
#else
#include <arm_neon.h>
#endif
#endif
#endif

namespace yzk::mei_byte_simd {

#if defined(YZK_CODEC_MEI_BYTE_SIMD)
inline constexpr size_t bytes = 16;
inline constexpr size_t rgba_pixels = bytes / 4;

#if defined(YZK_CODEC_MEI_XSIMD)
static_assert(XSIMD_VERSION_MAJOR == 13 && XSIMD_VERSION_MINOR == 2 && XSIMD_VERSION_PATCH == 0);
#if defined(__x86_64__)
using Arch = xsimd::sse2;
#else
using Arch = xsimd::neon64;
#endif
using Vec = xsimd::batch<uint8_t, Arch>;
static_assert(Vec::size == bytes, "Legacy diagonal taps are fixed to a 128-bit RGBA group");
inline Vec load(const uint8_t *source) noexcept { return Vec::load_unaligned(source); }
inline void store(uint8_t *destination, Vec value) noexcept { value.store_unaligned(destination); }
inline Vec average(Vec a, Vec b) noexcept { return xsimd::avgr(a, b); }
struct DiagonalLeftTaps {
    static constexpr bool get(size_t lane, size_t) noexcept {
        const size_t pixel = rgba_pixels + lane / 4;
        return mei_legacy::diagonal_lower_neighbor_x(pixel) < pixel;
    }
};
inline Vec diagonal_neighbor(Vec right, Vec left) noexcept {
    return xsimd::select(xsimd::make_batch_bool_constant<uint8_t, Arch, DiagonalLeftTaps>(), left, right);
}
inline constexpr const char *backend_name = "xsimd";
#elif defined(__x86_64__)
using Vec = __m128i;
inline Vec load(const uint8_t *source) noexcept {
    return _mm_loadu_si128(reinterpret_cast<const __m128i *>(source));
}
inline void store(uint8_t *destination, Vec value) noexcept {
    _mm_storeu_si128(reinterpret_cast<__m128i *>(destination), value);
}
inline Vec average(Vec a, Vec b) noexcept { return _mm_avg_epu8(a, b); }
inline Vec diagonal_neighbor(Vec right, Vec left) noexcept {
    const auto mask = _mm_set_epi32(-1, -1, 0, 0);
    return _mm_or_si128(_mm_andnot_si128(mask, right), _mm_and_si128(mask, left));
}
inline constexpr const char *backend_name = "native-sse2";
#else
using Vec = uint8x16_t;
inline Vec load(const uint8_t *source) noexcept { return vld1q_u8(source); }
inline void store(uint8_t *destination, Vec value) noexcept { vst1q_u8(destination, value); }
inline Vec average(Vec a, Vec b) noexcept { return vrhaddq_u8(a, b); }
inline Vec diagonal_neighbor(Vec right, Vec left) noexcept {
    return vbslq_u8(vcombine_u8(vdup_n_u8(0), vdup_n_u8(255)), left, right);
}
inline constexpr const char *backend_name = "native-neon";
#endif
#else
inline constexpr const char *backend_name = "scalar";
#endif

} // namespace yzk::mei_byte_simd
