// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <vector>

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__x86_64__) && defined(__SSE2__)
#include <emmintrin.h>
#elif !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__aarch64__) && defined(__ARM_NEON)
#include <arm_neon.h>
#endif

namespace yzk::mei_filter {

constexpr uint8_t floor_average(uint8_t a, uint8_t b) {
    return static_cast<uint8_t>((static_cast<unsigned>(a) + b) >> 1);
}

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__x86_64__) && defined(__SSE2__)
inline __m128i floor_average(__m128i a, __m128i b) {
    const auto odd = _mm_and_si128(_mm_xor_si128(a, b), _mm_set1_epi8(1));
    return _mm_sub_epi8(_mm_avg_epu8(a, b), odd);
}
#endif

// Calculate the same nested floor averages lane-by-lane; source and output
// stay disjoint. Reading one vector in each input includes no padding.
inline void blend(const uint8_t *left, const uint8_t *center, const uint8_t *right,
    uint8_t *output, size_t bytes) {
    size_t byte = 0;
#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__x86_64__) && defined(__SSE2__)
    for (; bytes - byte >= 16; byte += 16) {
        const auto a = _mm_loadu_si128(reinterpret_cast<const __m128i *>(left + byte));
        const auto b = _mm_loadu_si128(reinterpret_cast<const __m128i *>(center + byte));
        const auto c = _mm_loadu_si128(reinterpret_cast<const __m128i *>(right + byte));
        _mm_storeu_si128(reinterpret_cast<__m128i *>(output + byte), floor_average(b, floor_average(a, c)));
    }
#elif !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__aarch64__) && defined(__ARM_NEON)
    for (; bytes - byte >= 16; byte += 16) {
        const auto a = vld1q_u8(left + byte);
        const auto b = vld1q_u8(center + byte);
        const auto c = vld1q_u8(right + byte);
        vst1q_u8(output + byte, vhaddq_u8(b, vhaddq_u8(a, c)));
    }
#endif
    for (; byte < bytes; ++byte)
        output[byte] = floor_average(center[byte], floor_average(left[byte], right[byte]));
}

// Filter a validated, as-stored RGBA subrectangle of the image. Each new
// source row is read before storing any overlapping result. The vertical
// blend only reads finalized horizontal rows, never partially filtered data.
// The caller may reuse scratch across disjoint subregions in the same frame.
inline void filter_region(uint8_t *region, size_t image_width, size_t w, size_t h,
    std::vector<uint8_t> &scratch) {
    if (w < 2 || h < 2)
        return;
    const size_t bytes = w * 4;
    const size_t stride = image_width * 4;
    if (scratch.size() < 3 * bytes)
        scratch.resize(3 * bytes);
    uint8_t *above = scratch.data();
    uint8_t *current = above + bytes;
    uint8_t *below = current + bytes;
    const size_t interior = bytes - 8;
    const auto horizontal = [bytes, interior](const uint8_t *source, uint8_t *out) {
        std::memcpy(out, source, 4);
        std::memcpy(out + bytes - 4, source + bytes - 4, 4);
        blend(source, source + 4, source + 8, out + 4, interior);
    };
    horizontal(region, above);
    horizontal(region + stride, current);
    std::memcpy(region, above, bytes);
    for (size_t y = 1; y + 1 < h; ++y) {
        auto *destination = region + y * stride;
        horizontal(destination + stride, below);
        blend(above, current, below, destination, bytes);
        auto *reuse = above;
        above = current;
        current = below;
        below = reuse;
    }
    std::memcpy(region + (h - 1) * stride, current, bytes);
}

} // namespace yzk::mei_filter
