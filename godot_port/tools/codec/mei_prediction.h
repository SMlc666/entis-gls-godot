// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "mei_legacy_math.h"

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
    // The caller owns this validated, immutable contiguous RGBA surface
    // until this synchronous operation returns.
    const uint8_t *rgba;
    size_t x;
    size_t y;
    bool half_x;
    bool half_y;
};

struct Row {
    const uint8_t *top;
    const uint8_t *bottom;
    size_t x;
    bool half_x;
    bool half_y;
};

inline Row reference_row(Reference ref, size_t image_width, size_t image_height, size_t local_y) {
    const size_t top_y = std::min(ref.y + local_y, image_height - 1);
    const size_t bottom_y = ref.half_y ? std::min(top_y + 1, image_height - 1) : top_y;
    return {ref.rgba + top_y * image_width * 4,
        ref.rgba + bottom_y * image_width * 4, ref.x, ref.half_x, ref.half_y};
}

inline uint8_t sample(Row row, size_t width, size_t column, size_t channel) {
    const auto offset = [&](size_t local_x) {
        return std::min(row.x + local_x, width - 1) * 4 + channel;
    };
    const size_t origin = offset(column);
    uint8_t top = row.top[origin];
    if (row.half_x)
        top = mei_legacy::average_pixels(top, row.top[offset(column + 1)]);
    if (!row.half_y)
        return top;
    uint8_t bottom = row.bottom[origin];
    if (row.half_x) {
        const size_t neighbor = mei_legacy::diagonal_lower_neighbor_x(column);
        bottom = mei_legacy::average_pixels(bottom, row.bottom[offset(neighbor)]);
    }
    return mei_legacy::average_pixels(top, bottom);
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
inline Vec diagonal_neighbor(Vec right, Vec left) {
    const auto mask = _mm_set_epi32(-1,-1,0,0);
    return _mm_or_si128(_mm_andnot_si128(mask,right),_mm_and_si128(mask,left));
}
#elif !defined(YZK_CODEC_PORTABLE_MATH_TEST) && defined(__aarch64__) && defined(__ARM_NEON)
using Vec = uint8x16_t;
inline Vec load(const uint8_t *source) { return vld1q_u8(source); }
inline void store(uint8_t *destination, Vec value) { vst1q_u8(destination, value); }
inline Vec average(Vec a, Vec b) { return vrhaddq_u8(a, b); }
inline Vec diagonal_neighbor(Vec right, Vec left) {
    const auto mask = vcombine_u8(vdup_n_u8(0),vdup_n_u8(255));
    return vbslq_u8(mask,left,right);
}
#endif

#if !defined(YZK_CODEC_PORTABLE_MATH_TEST) && ((defined(__x86_64__) && defined(__SSE2__)) || (defined(__aarch64__) && defined(__ARM_NEON)))
inline Vec load_pixels(Row row, size_t column) {
    const size_t offset = (row.x + column) * 4;
    auto top = load(row.top + offset);
    if (row.half_x)
        top = average(top, load(row.top + offset + 4));
    if (!row.half_y)
        return top;
    auto bottom = load(row.bottom + offset);
    if (row.half_x) {
        auto neighbor = load(row.bottom + offset + 4);
        // Vectors cover columns 0..3 or 4..7 within an eight-pixel tile.
        // Only the latter case contains left-neighbor lanes; column>=4
        // guarantees the vector loaded at offset-4 remains inside the row.
        if (mei_legacy::diagonal_lower_neighbor_x(column + 3) < column + 3)
            neighbor = diagonal_neighbor(neighbor, load(row.bottom + offset - 4));
        bottom = average(bottom, neighbor);
    }
    return average(top, bottom);
}
#endif

// Emitting one visible RGBA row shares coordinates, status and scalar tails
// across the two engines. Source origins and positive frame dimensions were
// validated by the caller. No interpolation load can cross a row end.
template <bool Vectorize>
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
    if constexpr (Vectorize) {
        const size_t previous_interior = width - p.x - static_cast<size_t>(p.half_x);
        const size_t next_interior = width - n.x - static_cast<size_t>(n.half_x);
        const size_t interior = std::min({count, previous_interior, next_interior});
        for (; interior - column >= 4; column += 4) {
            const auto a = load_pixels(p, column);
            store(destination + column * 4, next ? average(a, load_pixels(n, column)) : a);
        }
    }
#endif
    for (; column < count; ++column) {
        for (size_t channel = 0; channel < 4; ++channel) {
            const uint8_t a = sample(p, width, column, channel);
            destination[column * 4 + channel] = next
                ? mei_legacy::average_pixels(a, sample(n, width, column, channel)) : a;
        }
    }
}

} // namespace yzk::mei_prediction
