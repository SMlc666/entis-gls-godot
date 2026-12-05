// SPDX-License-Identifier: GPL-3.0-or-later
// No encoded inputs: compare the full MEI dequantization domain with an
// independent mathematical reference using exact powers of two.
#include "../tools/codec/defined_integer.h"

#include <cmath>
#include <iostream>
#include <limits>

int main() {
    for (int coefficient = -128; coefficient < 128; ++coefficient) {
        for (int quantization = 0; quantization < 256; ++quantization) {
            for (int op = -128; op < 128; ++op) {
                const int exponent = static_cast<int>(std::floor(op / 2.0));
                const bool odd = op % 2 != 0;
                const long double scaled = std::ldexp(static_cast<long double>(
                    coefficient * (quantization + 1) * (odd && exponent >= 0 ? 3 : 1)),
                    exponent - (odd ? 1 : 0));
                const int16_t expected = static_cast<int16_t>(
                    std::clamp(std::floor(scaled), -32768.L, 32767.L));
                if (yzk::dequantize_mei(static_cast<int8_t>(coefficient),
                    static_cast<uint8_t>(quantization), static_cast<int8_t>(op)) != expected) {
                    std::cerr << "MEI dequantization mismatch: "
                        << coefficient << ' ' << quantization << ' ' << op << '\n';
                    return 1;
                }
            }
        }
    }
    constexpr auto minimum = std::numeric_limits<int64_t>::min();
    constexpr auto maximum = std::numeric_limits<int64_t>::max();
    for (unsigned bits = 0; bits < 128; ++bits) {
        if (yzk::floor_shift(minimum, bits) != (bits >= 63 ? -1 : minimum / (int64_t{1} << bits))
            || yzk::floor_shift(maximum, bits) != (bits >= 63 ? 0 : maximum / (int64_t{1} << bits))
            || yzk::floor_shift(-3, bits) != (bits == 0 ? -3 : bits == 1 ? -2 : -1)) {
            std::cerr << "Signed shift mismatch: " << bits << '\n';
            return 1;
        }
    }
    for (int value = -256; value < 256; ++value) {
        const int wrapped = yzk::wrap_s8(value);
        if ((value - wrapped) % 256 != 0 || wrapped < -128 || wrapped > 127) {
            std::cerr << "Signed octet mismatch: " << value << '\n';
            return 1;
        }
    }
    std::cout << "PASS: all 16777216 MEI dequantization combinations and signed shift/octet checks\n";
}
