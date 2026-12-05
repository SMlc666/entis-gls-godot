// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "container.h"
#include "output_sink.h"

namespace yzk::codec {

struct AudioFormat {
    std::uint32_t channels = 0;
    std::uint32_t sample_rate = 0;
    std::uint32_t bits_per_sample = 0;
};

// Pixels are row-major straight RGBA8. PCM keeps the decoder's original
// sample width, byte order, and channel ordering.
Result<EriDecodeShape> decode_eri(ByteView input, AllocateOutput output) noexcept;
// The _into form writes each declared chunk directly into one output
// allocation. The consuming form stages a contiguous PCM buffer.
Result<AudioFormat> decode_mio_into(ByteView input, AllocateOutput output) noexcept;
Result<AudioFormat> decode_mio(ByteView input, ConsumeOutput output) noexcept;

} // namespace yzk::codec
