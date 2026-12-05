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
    // ERISA 1.07e's 4:4:4 LOT encoder groups rounded-up 8-pixel
    // blocks in pairs *before* adding the lapped block. The decoder
    // rounds directly to 16 pixels, so an odd 8-pixel block count can
    // produce fewer serialized operations and coefficients than it asks
    // for. 4:1:1 rounds the pair count up and has no such disagreement.
    static constexpr bool has_ambiguous_tail(std::size_t width, std::size_t height,
        MeiChromaSampling chroma) noexcept {
        const auto unpaired_half = [](std::size_t size) {
            const auto tail = size % 16;
            return tail > 0 && tail <= 8;
        };
        return chroma == MeiChromaSampling::yuv444 && (unpaired_half(width) || unpaired_half(height));
    }
    // Shared by immutable container preflight and native frame admission.
    static constexpr bool admits_canvas(std::size_t width, std::size_t height,
        MeiChromaSampling chroma) noexcept {
        return width > 0 && height > 0 && width <= kMaxDimension && height <= kMaxDimension
            && !has_ambiguous_tail(width, height, chroma);
    }
    static constexpr const char *kAmbiguousTailMessage =
        "LOT 4:4:4 with an unpaired 8-pixel edge uses an unqualified lapped coefficient grid.";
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
