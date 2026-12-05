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

// Pixels are row-major straight RGBA8. Audio returns interleaved native
// bytes: unsigned PCM8 for 8 bits, signed little-endian PCM for 16 bits.
// Playback adapters convert signedness only when their backend requires it.
Result<EriDecodeShape> decode_eri(ByteView input, AllocateOutput output) noexcept;
// The _into form writes each declared chunk directly into one output
// allocation. The consuming form stages a contiguous PCM buffer.
Result<AudioFormat> decode_mio_into(ByteView input, AllocateOutput output) noexcept;
Result<AudioFormat> decode_mio(ByteView input, ConsumeOutput output) noexcept;

namespace detail {
// Consumes only a plan validated for this exact immutable byte view. The
// bridge holds the plan's reservation before invoking the decoder.
Result<EriDecodeShape> decode_eri_preflighted(ByteView input, const EriReadPlan &plan,
    AllocateOutput output) noexcept;
} // namespace detail

} // namespace yzk::codec
