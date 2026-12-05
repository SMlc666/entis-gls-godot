// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "byte_view.h"
#include "result.h"

#include <string>
#include <vector>

namespace yzk::codec {

struct EriDecodeShape {
    std::size_t width = 0;
    std::size_t height = 0; // Includes vertically stacked ImageFrm records.
};

struct MioChunkPcmRange {
    std::size_t declared_bytes;
    std::size_t padded_bytes;
    std::size_t compressed_offset;
    std::size_t compressed_bytes;
    std::uint32_t samples;
    std::uint8_t version;
    bool initial;
};

struct MioDecodeEstimate {
    std::size_t sound_info_offset = 0;
    std::uint32_t pcm_bytes_per_sample = 0;
    std::uint64_t decoded_audio_bytes = 0;
    std::uint64_t declared_audio_bytes = 0;
    std::vector<MioChunkPcmRange> pcm_ranges;
    std::uint64_t compressed_chunk_bytes = 0;
    std::uint64_t max_decoded_chunk_bytes = 0;
    std::uint64_t max_compressed_chunk_bytes = 0;
    std::uint64_t chunk_count = 0;
    std::uint64_t outer_section_count = 0;
    std::uint64_t max_nested_section_count = 0;
    std::uint32_t transformation = 0;
    std::uint32_t subband_degree = 0;
};

struct MeiFrameRecord {
    std::string record_type;
    std::size_t offset = 0;
    std::size_t payload_size = 0;
    std::uint8_t eri_version = 0;
    std::uint8_t operation_flags = 0;
    std::uint8_t encode_type = 0;
    std::uint8_t bit_count = 0;
    char picture_type = 'P';
};

// Owns its metadata but not the movie bytes. Offsets are only valid against
// the exact original immutable input and do not contain raw source pointers.
struct MeiIndexMetadata {
    std::size_t width = 0;
    std::size_t height = 0;
    std::vector<MeiFrameRecord> frames;
    std::uint32_t declared_frames = 0;
    std::uint32_t duration_ms = 0;
    std::uint32_t declared_samples = 0;
    std::uint32_t channels = 0;
    std::uint32_t sample_rate = 0;
    std::uint32_t bits_per_sample = 0;
    MioDecodeEstimate audio_estimate;
    std::uint64_t metadata_estimate_bytes = 0;

    // Video-only MEI has no SoundInf, no SoundStm, and zero PCM metadata.
    bool has_audio() const noexcept { return channels != 0; }
};

// These calculate decode bounds and metadata; they never decode payloads.
Result<EriDecodeShape> inspect_eri(ByteView input) noexcept;
Result<MioDecodeEstimate> inspect_mio(ByteView input) noexcept;
Result<MeiIndexMetadata> inspect_mei(ByteView input) noexcept;

namespace detail {
// Variables needed for internal bridge admission, not part of the public
// EriDecodeShape/result layout.
struct EriWorkspace {
    std::uint64_t padded_bytes = 0;
    std::uint64_t scratch_bytes = 0;
};
Result<EriDecodeShape> inspect_eri_working_set(ByteView input, EriWorkspace &workspace) noexcept;
} // namespace detail

} // namespace yzk::codec
