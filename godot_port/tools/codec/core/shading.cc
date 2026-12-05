// SPDX-License-Identifier: GPL-3.0-or-later
#include "shading.h"

#include <cstring>
#include <new>
#include <vector>

namespace yzk::codec {

Status build_shading_levels(ByteView rgba,
    std::int64_t width, std::int64_t height, ShadingSink sink, void *state) noexcept
try {
    if (rgba.data == nullptr || sink == nullptr
        || width <= 0 || height <= 0 || width > 8192 || height > 8192
        || width * height > 33554432 || rgba.size != static_cast<std::size_t>(width * height * 4))
        return {ErrorCode::invalid_input, "Shading dimensions, input bytes, or output sink are invalid."};

    const std::size_t w = static_cast<std::size_t>(width);
    const std::size_t h = static_cast<std::size_t>(height);
    std::vector<std::uint8_t> current(rgba.size);
    std::memcpy(current.data(), rgba.data, current.size());
    if (!sink(state, rgba.data, current.size()))
        return {ErrorCode::sink_rejected, "Shading output sink rejected a level."};

    // Keep integer rounds, edge handling and separate allocations exactly as
    // the pre-extraction scalar path. Buffer reuse/SIMD is deliberately not part of extraction.
    auto average = [](std::uint8_t a, std::uint8_t b) -> std::uint8_t {
        return static_cast<std::uint8_t>((static_cast<unsigned>(a) + static_cast<unsigned>(b)) >> 1);
    };
    for (int level = 0; level < 4; ++level) {
        for (int pass = 0; pass < 16; ++pass) {
            std::vector<std::uint8_t> horizontal(current.size());
            std::memcpy(horizontal.data(), current.data(), current.size());
            if (w > 2) {
                for (std::size_t y = 0; y < h; ++y) {
                    for (std::size_t x = 1; x + 1 < w; ++x) {
                        const std::size_t p = (y * w + x) * 4;
                        for (std::size_t c = 0; c < 4; ++c)
                            horizontal[p + c] = average(current[p + c], average(current[p - 4 + c], current[p + 4 + c]));
                    }
                }
            }
            std::vector<std::uint8_t> vertical(horizontal.size());
            std::memcpy(vertical.data(), horizontal.data(), horizontal.size());
            if (h > 2) {
                for (std::size_t y = 1; y + 1 < h; ++y) {
                    for (std::size_t x = 0; x < w; ++x) {
                        const std::size_t p = (y * w + x) * 4;
                        for (std::size_t c = 0; c < 4; ++c)
                            vertical[p + c] = average(horizontal[p + c], average(horizontal[p - w * 4 + c], horizontal[p + w * 4 + c]));
                    }
                }
            }
            current.swap(vertical);
        }
        if (!sink(state, current.data(), current.size()))
            return {ErrorCode::sink_rejected, "Shading output sink rejected a level."};
    }
    return {};
} catch (const std::bad_alloc &) {
    return {ErrorCode::allocation_failure, "Cannot allocate the shading working buffers."};
} catch (...) {
    return {ErrorCode::internal_error, "Shading level generation failed."};
}

} // namespace yzk::codec
