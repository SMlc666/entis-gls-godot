// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "container.h"
#include "output_sink.h"

#if defined(YZK_CODEC_LOT_CORE_API)
namespace yzk::codec::lot {

enum class PacketTransform { lapped_intra, ordinary_dct };
enum class FilterMode : std::uint32_t { authored_default = 0, disabled = 1024, forced = 2048 };

struct Picture {
    std::vector<std::uint8_t> display;
    // Empty means the display surface is the reference. B never anchors.
    std::vector<std::uint8_t> reference;
};

struct MemoryQuote {
    std::uint64_t source_bytes = 0;
    std::uint64_t index_bytes = 0;
    std::uint64_t surface_bytes = 0;
    std::uint64_t parser_peak_bytes = 0;
    std::uint64_t lapped_picture_peak_bytes = 0;
    std::uint64_t dct_picture_peak_bytes = 0;
    std::uint64_t pcm_peak_bytes = 0;
    std::uint64_t peak_bytes = 0;
};

namespace detail {
MemoryQuote quote_for_owned_index(std::size_t source_size, std::size_t source_capacity,
    const MeiIndexMetadata &index);
}

// Explicitly request the qualified profile. The ordinary MEI inspect/load
// paths always remain DCT-only. Input is copied to an owned snapshot; public
// decode operations cannot supply or mutate offset/length/format records.
// The quote covers one operation and up to two supplied prediction surfaces.
// Other caller-retained buffers, queued results and overlapping operations
// need separate owner reservations.
class LotMovie {
public:
    static constexpr std::size_t kMaxDimension = 512;
    // Shared by immutable container preflight and native frame admission.
    static constexpr bool admits_canvas(std::size_t width, std::size_t height,
        MeiChromaSampling chroma) noexcept {
        // Some valid 4:4:4 SDK samples with a final 1–3-pixel tile
        // fail the current lapped-entropy contract. Do not generalize
        // that gap to other odd dimensions; both odd axes can be exact.
        const auto tiny_edge = [](std::size_t size) {
            const auto tail = size % 16;
            return tail > 0 && tail < 4;
        };
        return width > 0 && height > 0 && width <= kMaxDimension && height <= kMaxDimension
            && !(chroma == MeiChromaSampling::yuv444 && (tiny_edge(width) || tiny_edge(height)));
    }
    static constexpr std::size_t kMaxEncodedBytes = 2U * 1024U * 1024U;
    static constexpr std::uint64_t kMaxWorkingBytes = 32ULL * 1024ULL * 1024ULL;

    static Result<LotMovie> open(ByteView input,
        std::uint64_t working_limit = kMaxWorkingBytes) noexcept;

    const MeiIndexMetadata &metadata() const noexcept { return index_; }
    const MemoryQuote &memory_quote() const noexcept { return quote_; }
    // Only for a valid metadata().frames position.
    Result<PacketTransform> transform_at(std::size_t i) const noexcept;
    Result<Picture> decode(std::size_t i, FilterMode filter,
        ByteView previous = {}, ByteView next = {}) const noexcept;
    Status read_pcm(AllocateOutput output) const noexcept;

    LotMovie() noexcept = default;
    LotMovie(LotMovie &&) noexcept = default;
    LotMovie &operator=(LotMovie &&) noexcept = default;
    LotMovie(const LotMovie &) = delete;
    LotMovie &operator=(const LotMovie &) = delete;

private:
    std::vector<std::uint8_t> source_;
    MeiIndexMetadata index_;
    MemoryQuote quote_;
};

} // namespace yzk::codec::lot
#endif
