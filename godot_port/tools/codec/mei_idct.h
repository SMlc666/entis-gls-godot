// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "defined_integer.h"

#include <array>
#include <cstddef>
#include <cstdint>

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__x86_64__) && defined(__SSE2__)
#include <emmintrin.h>
#elif !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__aarch64__) && defined(__ARM_NEON)
#include <arm_neon.h>
#endif

namespace yzk::mei_idct {

using Block = std::array<int16_t, 64>;

inline constexpr int16_t matrix[8][8] = {
    {16385,16069,15137,13623,11585,9103,6271,3197},
    {16385,13623,6271,-3196,-11585,-16069,-15137,-9102},
    {16385,9103,-6270,-16069,-11585,3197,15137,13623},
    {16385,3197,-15137,-9102,11585,13623,-6270,-16069},
    {16385,-3196,-15137,9103,11585,-13623,-6270,16069},
    {16385,-9102,-6270,16069,-11585,-3196,15137,-13623},
    {16385,-13623,6271,3197,-11585,16069,-15137,9103},
    {16385,-16069,15137,-13623,11585,-9102,6271,-3196}
};

constexpr bool simd_halves_fit() {
    for (const auto &row : matrix) {
        for (size_t half = 0; half < 2; ++half) {
            int magnitude = 0;
            for (size_t tap = half * 4; tap < half * 4 + 4; ++tap)
                magnitude += row[tap] < 0 ? -row[tap] : row[tap];
            // Strictly less than 2^31 even for four int16_t values at -32768.
            if (magnitude >= 65536)
                return false;
        }
    }
    return true;
}
static_assert(simd_halves_fit());

constexpr bool has_constant_dc_basis() {
    for (const auto &row : matrix)
        if (row[0] != matrix[0][0])
            return false;
    return true;
}
static_assert(has_constant_dc_basis());

// Entis clips after each asymmetric pass: rounding only once after both
// passes or using 15/15 creates a different decoder.
inline void scalar_horizontal(const Block &spectrum, Block &horizontal) {
    for (size_t y = 0; y < 8; ++y) {
        for (size_t x = 0; x < 8; ++x) {
            int64_t sum = 0;
            for (size_t tap = 0; tap < 8; ++tap)
                sum += static_cast<int64_t>(spectrum[y * 8 + tap]) * matrix[x][tap];
            horizontal[y * 8 + x] = clamp_s16(floor_shift(sum, 14));
        }
    }
}

inline void scalar_vertical(const Block &horizontal, Block &samples) {
    for (size_t y = 0; y < 8; ++y) {
        for (size_t x = 0; x < 8; ++x) {
            int64_t sum = 0;
            for (size_t tap = 0; tap < 8; ++tap)
                sum += static_cast<int64_t>(horizontal[tap * 8 + x]) * matrix[y][tap];
            samples[y * 8 + x] = clamp_s16(floor_shift(sum, 16));
        }
    }
}

inline void scalar_transform(const Block &spectrum, Block &samples) {
    Block horizontal;
    scalar_horizontal(spectrum, horizontal);
    scalar_vertical(horizontal, samples);
}

// A nonzero DC may still saturate at the intermediate pass boundary.
inline int16_t dc_transform(int16_t dc) {
    const int16_t horizontal = clamp_s16(floor_shift(static_cast<int64_t>(dc) * matrix[0][0], 14));
    return clamp_s16(floor_shift(static_cast<int64_t>(horizontal) * matrix[0][0], 16));
}

// Skip zero rows and apply row-only DC fill when the rest of that row is zero.
// If row zero alone survives pass 1, every result row is the same in pass 2.
inline void sparse_transform(const Block &spectrum, Block &samples) {
    Block horizontal;
    bool ac_y = false;
    for (size_t y = 0; y < 8; ++y) {
        const int16_t *row = spectrum.data() + y * 8;
        const bool ac_x = std::any_of(row + 1, row + 8, [](int16_t value) { return value != 0; });
        ac_y |= y != 0 && (row[0] != 0 || ac_x);
        if (!ac_x) {
            const auto value = clamp_s16(floor_shift(static_cast<int64_t>(row[0]) * matrix[0][0], 14));
            std::fill_n(horizontal.data() + y * 8, 8, value);
            continue;
        }
        for (size_t x = 0; x < 8; ++x) {
            int64_t sum = 0;
            for (size_t tap = 0; tap < 8; ++tap)
                sum += static_cast<int64_t>(row[tap]) * matrix[x][tap];
            horizontal[y * 8 + x] = clamp_s16(floor_shift(sum, 14));
        }
    }
    if (ac_y) {
        scalar_vertical(horizontal, samples);
    } else {
        for (size_t x = 0; x < 8; ++x)
            samples[x] = clamp_s16(floor_shift(static_cast<int64_t>(horizontal[x]) * matrix[0][0], 16));
        for (size_t y = 1; y < 8; ++y)
            std::copy_n(samples.data(), 8, samples.data() + y * 8);
    }
}

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__x86_64__) && defined(__SSE2__)

inline constexpr bool has_native_backend = true;
using Vec = __m128i;

inline void transpose(Vec (&a)[8]) {
    Vec b[8], c[8];
    for (size_t i = 0; i < 4; ++i) {
        b[2 * i] = _mm_unpacklo_epi16(a[2 * i], a[2 * i + 1]);
        b[2 * i + 1] = _mm_unpackhi_epi16(a[2 * i], a[2 * i + 1]);
    }
    for (size_t i = 0; i < 8; i += 4) {
        c[i] = _mm_unpacklo_epi32(b[i], b[i + 2]);
        c[i + 1] = _mm_unpackhi_epi32(b[i], b[i + 2]);
        c[i + 2] = _mm_unpacklo_epi32(b[i + 1], b[i + 3]);
        c[i + 3] = _mm_unpackhi_epi32(b[i + 1], b[i + 3]);
    }
    for (size_t i = 0; i < 4; ++i) {
        a[2 * i] = _mm_unpacklo_epi64(c[i], c[i + 4]);
        a[2 * i + 1] = _mm_unpackhi_epi64(c[i], c[i + 4]);
    }
}

// a+b can exceed signed 32 bits. floor((a+b)/2^N) is the sum of
// floor(a/2^N), floor(b/2^N) and a carry from their nonnegative remainders.
template <unsigned N>
inline Vec merge_floor_shift(Vec a, Vec b) {
    static_assert(N == 14 || N == 16);
    const Vec mask = _mm_set1_epi32((1 << N) - 1);
    const Vec carry = _mm_srli_epi32(_mm_add_epi32(_mm_and_si128(a, mask), _mm_and_si128(b, mask)), N);
    return _mm_add_epi32(_mm_add_epi32(_mm_srai_epi32(a, N), _mm_srai_epi32(b, N)), carry);
}

template <unsigned N>
inline void native_pass(const Vec (&a)[8], Vec (&out)[8]) {
    Vec low[4], high[4];
    for (size_t pair = 0; pair < 4; ++pair) {
        low[pair] = _mm_unpacklo_epi16(a[2 * pair], a[2 * pair + 1]);
        high[pair] = _mm_unpackhi_epi16(a[2 * pair], a[2 * pair + 1]);
    }
    for (size_t i = 0; i < 8; ++i) {
        Vec L[4], H[4];
        for (size_t pair = 0; pair < 4; ++pair) {
            const int16_t first = matrix[i][2 * pair], second = matrix[i][2 * pair + 1];
            const Vec weights = _mm_set_epi16(second, first, second, first, second, first, second, first);
            L[pair] = _mm_madd_epi16(low[pair], weights);
            H[pair] = _mm_madd_epi16(high[pair], weights);
        }
        const Vec shifted_l = merge_floor_shift<N>(_mm_add_epi32(L[0], L[1]), _mm_add_epi32(L[2], L[3]));
        const Vec shifted_h = merge_floor_shift<N>(_mm_add_epi32(H[0], H[1]), _mm_add_epi32(H[2], H[3]));
        out[i] = _mm_packs_epi32(shifted_l, shifted_h);
    }
}

inline void load(const Block &source, Vec (&rows)[8]) {
    for (size_t i = 0; i < 8; ++i)
        rows[i] = _mm_loadu_si128(reinterpret_cast<const __m128i *>(source.data() + i * 8));
}

inline void store(const Vec (&rows)[8], Block &destination) {
    for (size_t i = 0; i < 8; ++i)
        _mm_storeu_si128(reinterpret_cast<__m128i *>(destination.data() + i * 8), rows[i]);
}

#elif !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__aarch64__) && defined(__ARM_NEON)

inline constexpr bool has_native_backend = true;
using Vec = int16x8_t;

inline void transpose(Vec (&a)[8]) {
    // Pairwise lane transposes at increasing granularity: halfword, word, doubleword.
    int16x8_t b[8];
    int32x4_t c[8];
    for (size_t i = 0; i < 8; i += 2) {
        b[i] = vtrn1q_s16(a[i], a[i + 1]);
        b[i + 1] = vtrn2q_s16(a[i], a[i + 1]);
    }
    for (size_t i = 0; i < 8; i += 4) {
        for (size_t lane = 0; lane < 2; ++lane) {
            const auto left = vreinterpretq_s32_s16(b[i + lane]);
            const auto right = vreinterpretq_s32_s16(b[i + lane + 2]);
            c[i + lane] = vtrn1q_s32(left, right);
            c[i + lane + 2] = vtrn2q_s32(left, right);
        }
    }
    for (size_t i = 0; i < 4; ++i) {
        const auto left = vreinterpretq_s64_s32(c[i]);
        const auto right = vreinterpretq_s64_s32(c[i + 4]);
        a[i] = vreinterpretq_s16_s64(vtrn1q_s64(left, right));
        a[i + 4] = vreinterpretq_s16_s64(vtrn2q_s64(left, right));
    }
}

template <unsigned N>
inline int32x4_t merge_floor_shift(int32x4_t a, int32x4_t b) {
    static_assert(N == 14 || N == 16);
    const int32x4_t mask = vdupq_n_s32((1 << N) - 1);
    const int32x4_t carry = vshrq_n_s32(vaddq_s32(vandq_s32(a, mask), vandq_s32(b, mask)), N);
    return vaddq_s32(vaddq_s32(vshrq_n_s32(a, N), vshrq_n_s32(b, N)), carry);
}

template <unsigned N>
inline void native_pass(const Vec (&a)[8], Vec (&out)[8]) {
    for (size_t i = 0; i < 8; ++i) {
        int32x4_t l1 = vmull_n_s16(vget_low_s16(a[0]), matrix[i][0]);
        int32x4_t h1 = vmull_high_n_s16(a[0], matrix[i][0]);
        int32x4_t l2 = vmull_n_s16(vget_low_s16(a[4]), matrix[i][4]);
        int32x4_t h2 = vmull_high_n_s16(a[4], matrix[i][4]);
        for (size_t tap = 1; tap < 4; ++tap) {
            l1 = vmlal_n_s16(l1, vget_low_s16(a[tap]), matrix[i][tap]);
            h1 = vmlal_high_n_s16(h1, a[tap], matrix[i][tap]);
            l2 = vmlal_n_s16(l2, vget_low_s16(a[tap + 4]), matrix[i][tap + 4]);
            h2 = vmlal_high_n_s16(h2, a[tap + 4], matrix[i][tap + 4]);
        }
        out[i] = vqmovn_high_s32(vqmovn_s32(merge_floor_shift<N>(l1, l2)), merge_floor_shift<N>(h1, h2));
    }
}

inline void load(const Block &source, Vec (&rows)[8]) {
    for (size_t i = 0; i < 8; ++i)
        rows[i] = vld1q_s16(source.data() + i * 8);
}

inline void store(const Vec (&rows)[8], Block &destination) {
    for (size_t i = 0; i < 8; ++i)
        vst1q_s16(destination.data() + i * 8, rows[i]);
}

#else

inline constexpr bool has_native_backend = false;

inline void native_horizontal(const Block &spectrum, Block &horizontal) {
    scalar_horizontal(spectrum, horizontal);
}

inline void native_transform(const Block &spectrum, Block &samples) {
    sparse_transform(spectrum, samples);
}

#endif

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && ((defined(__x86_64__) && defined(__SSE2__)) || (defined(__aarch64__) && defined(__ARM_NEON)))
inline void native_horizontal(const Block &spectrum, Vec (&horizontal)[8]) {
    Vec input[8];
    load(spectrum, input);
    transpose(input);
    native_pass<14>(input, horizontal);
    transpose(horizontal);
}

inline void native_horizontal(const Block &spectrum, Block &horizontal) {
    Vec rows[8];
    native_horizontal(spectrum, rows);
    store(rows, horizontal);
}

inline void native_transform(const Block &spectrum, Block &samples) {
    Vec horizontal[8], result[8];
    native_horizontal(spectrum, horizontal);
    native_pass<16>(horizontal, result);
    store(result, samples);
}
#endif

} // namespace yzk::mei_idct
