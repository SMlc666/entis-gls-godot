// SPDX-License-Identifier: GPL-3.0-or-later
#include "../tools/codec/mei_prediction.h"

#include <array>
#include <cstdint>
#include <iostream>
#include <vector>

using yzk::mei_prediction::Reference;

static uint8_t scalar_ref(Reference ref, size_t width, size_t height, size_t x, size_t y, size_t channel) {
    const auto sample = [&](size_t sx, size_t sy) {
        sx = std::min(ref.x + sx, width - 1);
        sy = std::min(ref.y + sy, height - 1);
        return static_cast<unsigned>(ref.rgba[(sy * width + sx) * 4 + channel]);
    };
    const unsigned top_left = sample(x, y);
    const unsigned top = ref.half_x ? (top_left + sample(x + 1, y) + 1) >> 1 : top_left;
    if (!ref.half_y)
        return static_cast<uint8_t>(top);
    const unsigned bottom_left = sample(x, y + 1);
    const unsigned bottom = ref.half_x ? (bottom_left + sample(x + 1, y + 1) + 1) >> 1 : bottom_left;
    return static_cast<uint8_t>((top + bottom + 1) >> 1);
}

int main() {
    uint32_t state = 0x45f0f832U;
    const auto rnd = [&]() {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        return state;
    };
    size_t passed = 0;
    for (size_t w = 1; w <= 33; ++w) {
        for (size_t h = 1; h <= 31; ++h) {
            std::vector<uint8_t> p(w * h * 4), n(w * h * 4);
            for (size_t i = 0; i < p.size(); ++i) {
                p[i] = static_cast<uint8_t>(rnd());
                n[i] = static_cast<uint8_t>(rnd());
            }
            for (unsigned pm = 0; pm < 4; ++pm) {
                for (unsigned nm = 0; nm < 4; ++nm) {
                    const Reference prev{p.data(), rnd() % w, rnd() % h, (pm & 1) != 0, (pm & 2) != 0};
                    const Reference next{n.data(), rnd() % w, rnd() % h, (nm & 1) != 0, (nm & 2) != 0};
                    for (unsigned mode = 0; mode < 4; ++mode) {
                        const size_t y = rnd() % 16, count = 1 + rnd() % std::min<size_t>(w, 16);
                        std::array<uint8_t, 68> buf;
                        buf.fill(0xff);
                        // +1 intentionally uses an unaligned output address.
                        yzk::mei_prediction::predict_row(buf.data() + 1, count, w, h, y,
                            mode & 1 ? &prev : nullptr, mode & 2 ? &next : nullptr);
                        for (size_t x = 0; x < count; ++x) {
                            for (size_t channel = 0; channel < 4; ++channel) {
                                uint8_t expected = channel == 3 ? 255 : 0;
                                if (mode & 1)
                                    expected = scalar_ref(prev, w, h, x, y, channel);
                                if (mode & 2) {
                                    const auto b = scalar_ref(next, w, h, x, y, channel);
                                    expected = mode == 3 ? static_cast<uint8_t>((static_cast<unsigned>(expected) + b + 1) / 2) : b;
                                }
                                if (buf[1 + x * 4 + channel] != expected) {
                                    std::cerr << "Prediction differs at case " << passed << '\n';
                                    return 1;
                                }
                            }
                        }
                        if (buf[0] != 0xff || buf[1 + count * 4] != 0xff)
                            return 2;
                        ++passed;
                    }
                }
            }
        }
    }
    std::cout << "Verified " << passed << " exact MEI prediction rows\n";
}
