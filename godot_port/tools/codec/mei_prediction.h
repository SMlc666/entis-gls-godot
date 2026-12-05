// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__x86_64__) && defined(__SSE2__)
#include <emmintrin.h>
#elif !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__aarch64__) && defined(__ARM_NEON)
#include <arm_neon.h>
#endif

namespace yzk::mei_prediction {

struct Reference {
    // A validated, immutable contiguous RGBA surface. The caller owns its
    // backing memory for this synchronous operation.
    const uint8_t *rgba;
    size_t x;
    size_t y;
    bool half_x;
    bool half_y;
};

constexpr uint8_t average(uint8_t a, uint8_t b) {
    return static_cast<uint8_t>((static_cast<unsigned>(a) + b + 1U) / 2U);
}

struct Row {
    const uint8_t *top;
    const uint8_t *bottom;
    size_t x;
    bool half_x;
};

inline Row reference_row(Reference ref, size_t image_width, size_t image_height, size_t local_y) {
    const size_t top_y = std::min(ref.y + local_y, image_height - 1);
    const size_t bottom_y = ref.half_y ? std::min(top_y + 1, image_height - 1) : top_y;
    return {ref.rgba + top_y * image_width * 4,
        ref.rgba + bottom_y * image_width * 4, ref.x, ref.half_x};
}

inline uint8_t sample(Row row, size_t width, size_t column, size_t channel) {
    const size_t x = std::min(row.x + column, width - 1);
    const size_t offset = x * 4 + channel;
    uint8_t top = row.top[offset];
    uint8_t bottom = row.bottom[offset];
    if (row.half_x && x + 1 < width) {
        top = average(top, row.top[offset + 4]);
        bottom = average(bottom, row.bottom[offset + 4]);
    }
    return average(top, bottom);
}

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__x86_64__) && defined(__SSE2__)
using Vec = __m128i;
inline Vec load(const uint8_t *source) {
    return _mm_loadu_si128(reinterpret_cast<const __m128i *>(source));
}
inline void store(uint8_t *destination, Vec value) {
    _mm_storeu_si128(reinterpret_cast<__m128i *>(destination), value);
}
inline Vec average(Vec a, Vec b) { return _mm_avg_epu8(a, b); }
#elif !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__aarch64__) && defined(__ARM_NEON)
using Vec = uint8x16_t;
inline Vec load(const uint8_t *source) { return vld1q_u8(source); }
inline void store(uint8_t *destination, Vec value) { vst1q_u8(destination, value); }
inline Vec average(Vec a, Vec b) { return vrhaddq_u8(a, b); }
#endif

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && ((defined(__x86_64__) && defined(__SSE2__)) || (defined(__aarch64__) && defined(__ARM_NEON)))
inline Vec load_pixels(Row row, size_t x) {
    const size_t offset = (row.x + x) * 4;
    auto top = load(row.top + offset);
    if (row.half_x)
        top = average(top, load(row.top + offset + 4));
    if (row.top == row.bottom)
        return top;
    auto bottom = load(row.bottom + offset);
    if (row.half_x)
        bottom = average(bottom, load(row.bottom + offset + 4));
    return average(top, bottom);
}
#endif

// Assemble one visible destination row. Ref origins, clipping dimensions and
// count have already been validated by the caller; a non-null input is required
// for each requested reference. No interpolation load can cross a row end.
inline void predict_row(uint8_t *destination, size_t count, size_t width, size_t height,
    size_t local_y, const Reference *previous, const Reference *next) {
    if (!previous && !next) {
        for (size_t i = 0; i < count; ++i) {
            destination[i * 4] = destination[i * 4 + 1] = destination[i * 4 + 2] = 0;
            destination[i * 4 + 3] = 255;
        }
        return;
    }
    if (!previous) {
        previous = next;
        next = nullptr;
    }
    const Row p = reference_row(*previous, width, height, local_y);
    const Row n = next ? reference_row(*next, width, height, local_y) : p;
    if (!next && !p.half_x && p.top == p.bottom && count <= width - p.x) {
        std::memcpy(destination, p.top + p.x * 4, count * 4);
        return;
    }
    size_t column = 0;
#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && ((defined(__x86_64__) && defined(__SSE2__)) || (defined(__aarch64__) && defined(__ARM_NEON)))
    const size_t previous_interior = width - p.x - static_cast<size_t>(p.half_x);
    const size_t next_interior = width - n.x - static_cast<size_t>(n.half_x);
    const size_t interior = std::min({count, previous_interior, next_interior});
    for (; interior - column >= 4; column += 4) {
        const auto a = load_pixels(p, column);
        store(destination + column * 4, next ? average(a, load_pixels(n, column)) : a);
    }
#endif
    for (; column < count; ++column) {
        for (size_t channel = 0; channel < 4; ++channel) {
            const uint8_t a = sample(p, width, column, channel);
            destination[column * 4 + channel] = next ? average(a, sample(n, width, column, channel)) : a;
        }
    }
}

} // namespace yzk::mei_prediction
