// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "mei_byte_simd.h"

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <vector>

namespace yzk::mei_filter {

// Calculate the same nested upward-rounded averages lane-by-lane; source and output
// stay disjoint. Reading one vector in each input includes no padding.
inline void blend(const uint8_t *left, const uint8_t *center, const uint8_t *right,
    uint8_t *output, size_t bytes) {
    size_t byte = 0;
#if defined(YZK_CODEC_MEI_BYTE_SIMD)
    namespace simd = mei_byte_simd;
    for (; bytes - byte >= simd::bytes; byte += simd::bytes) {
        const auto a = simd::load(left + byte);
        const auto b = simd::load(center + byte);
        const auto c = simd::load(right + byte);
        simd::store(output + byte, simd::average(b, simd::average(a, c)));
    }
#endif
    for (; byte < bytes; ++byte)
        output[byte] = mei_legacy::average_pixels(center[byte], mei_legacy::average_pixels(left[byte], right[byte]));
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
