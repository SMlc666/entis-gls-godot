// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "container.h"

namespace yzk::codec {

struct DecodedMeiFrame {
    std::vector<std::int8_t> coefficients;
    std::vector<std::uint8_t> rgba;
    // A distinct prediction surface when required by play/filter flags.
    // Empty means this result's displayed RGBA is also its reference.
    std::vector<std::uint8_t> reference_rgba;
    bool entropy_decoded = false;
    int minimum_luma = 0;
    int maximum_luma = 0;
};

// All views are synchronous; the output owns its bytes. encoded_frame
// contains the exact payload (not the surrounding container or section).
// The caller's immutable source/index contract and movie-wide budget
// remain outside the scalar reconstruction routine.
Result<DecodedMeiFrame> decode_mei_frame(ByteView encoded_frame,
    std::size_t width, std::size_t height, const MeiFrameRecord &record,
    ByteView previous_rgba = {}, ByteView next_rgba = {},
    std::uint32_t play_mode_flags = 0) noexcept;

// Preserve the legacy open path: report entropy and any partially decoded
// coefficient count, and attempt a first-frame intra reconstruction before
// later frame dispatch verifies its recorded I/P/B kind.
Result<DecodedMeiFrame> decode_mei_first_frame(ByteView encoded_frame,
    std::size_t width, std::size_t height, const MeiFrameRecord &record) noexcept;

} // namespace yzk::codec
