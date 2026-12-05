// SPDX-License-Identifier: GPL-3.0-or-later
#include "mei_frame.h"
#include "codec_limits.h"
#include "../defined_integer.h"
#include "../entis_gamma.h"
#include "../mei_legacy_math.h"

#if defined(YZK_CODEC_LOT_REFERENCE) || defined(YZK_CODEC_LOT_CORE_API)
#include "research/lot_i_reference.h"
#include "research/lot_playback.h"
#endif

#include "dec/entis/common/huffman_tree.h"

#include <algorithm>
#include <array>
#include <cstring>
#include <limits>
#include <new>
#include <string>
#include <utility>

namespace yzk::codec {
namespace {

// Values from Entis ERISADecoder::DecodeFlag in erisaimage.h.
constexpr uint32_t kMeiPlayNoLoopFilter = 0x0400;
constexpr uint32_t kMeiPlayUseLoopFilter = 0x0800;

constexpr int16_t kLegacyIdctBasis[8][8] = {
    {16385,16069,15137,13623,11585,9103,6271,3197},
    {16385,13623,6271,-3196,-11585,-16069,-15137,-9102},
    {16385,9103,-6270,-16069,-11585,3197,15137,13623},
    {16385,3197,-15137,-9102,11585,13623,-6270,-16069},
    {16385,-3196,-15137,9103,11585,-13623,-6270,16069},
    {16385,-9102,-6270,16069,-11585,-3196,15137,-13623},
    {16385,-13623,6271,3197,-11585,16069,-15137,9103},
    {16385,-16069,15137,-13623,11585,-9102,6271,-3196}
};

class MeiBitReader {
public:
    MeiBitReader(const uint8_t *bytes, size_t size) : bytes_(bytes), size_(size) {}
    bool read(unsigned count, uint32_t &value) {
        if (count > 32 || count > remaining()) return false;
        value = 0;
        for (unsigned i = 0; i < count; ++i) {
            value = (value << 1) | ((bytes_[bit_ >> 3] >> (7 - (bit_ & 7))) & 1);
            ++bit_;
        }
        return true;
    }
    size_t remaining() const { return size_ * 8 - bit_; }
private:
    const uint8_t *bytes_;
    size_t size_;
    size_t bit_ = 0;
};

bool mei_gamma(MeiBitReader &bits, uint32_t limit, uint32_t &value) {
    return yzk::read_entis_gamma([&](uint32_t &bit) { return bits.read(1, bit); }, limit, value);
}

bool mei_huffman(MeiBitReader &bits, au::dec::entis::common::HuffmanTree &tree,
    uint32_t gamma_limit, int &value) {
    using namespace au::dec::entis::common;
    if (tree.escape != HuffmanNodes::Null) {
        int entry = HuffmanNodes::Root;
        uint32_t child = tree.nodes[entry].code;
        while (!(child & HuffmanFlags::Code)) {
            uint32_t branch = 0;
            if (!bits.read(1, branch)) return false;
            entry = static_cast<int>(child) + static_cast<int>(branch);
            child = tree.nodes[entry].code;
        }
        if (tree.nodes[HuffmanNodes::Root].weight < 0x3fff)
            tree.increase_occurrences(entry);
        const uint32_t code = child & ~HuffmanFlags::Code;
        if (code != HuffmanFlags::Escape) { value = static_cast<int>(code); return true; }
    }
    uint32_t raw = 0;
    if (gamma_limit) {
        if (!mei_gamma(bits, gamma_limit, raw)) return false;
    } else if (!bits.read(8, raw)) return false;
    value = static_cast<int>(raw);
    tree.add_new_entry(value);
    return true;
}

bool mei_gamma_bytes(MeiBitReader &bits, size_t count, std::vector<int8_t> &decoded,
    std::string &error) {
    decoded.assign(count, 0);
    uint32_t zero_flag = 0;
    if (!bits.read(1, zero_flag)) {
        error = "First MEI frame gamma-coded table is truncated.";
        return false;
    }
    bool zero_run = zero_flag == 0;
    size_t cursor = 0;
    while (cursor < decoded.size()) {
        uint32_t run = 0;
        if (!mei_gamma(bits, static_cast<uint32_t>(decoded.size() - cursor), run)) {
            error = "First MEI frame gamma-coded run is invalid.";
            return false;
        }
        if (zero_run) {
            cursor += run;
        } else {
            for (size_t i = 0; i < run; ++i) {
                uint32_t sign = 0, magnitude = 0;
                if (!bits.read(1, sign) || !mei_gamma(bits, sign ? 128U : 127U, magnitude)) {
                    error = "First MEI frame gamma-coded value is invalid.";
                    return false;
                }
                decoded[cursor++] = yzk::wrap_s8(sign
                    ? -static_cast<int>(magnitude) : static_cast<int>(magnitude));
            }
        }
        zero_run = !zero_run;
    }
    return true;
}

bool decode_mei_i_frame_coefficients(const uint8_t *frame, size_t frame_size,
    size_t width, size_t height, size_t blocks_per_macroblock, std::vector<int8_t> &coefficients,
    std::array<uint8_t, 128> &quantization, std::vector<int8_t> &operations,
    std::vector<int8_t> &motion_flags, std::vector<int8_t> &motion_vectors,
    std::string &error, uint8_t required_encoding = 1) {
    using namespace au::dec::entis::common;
    if (!frame || frame_size < 4 || frame[0] != 0x28
        || frame[2] != required_encoding || frame[3] != 8 || width == 0 || height == 0) {
        error = "First MEI image frame has unsupported ERI parameters.";
        return false;
    }
    MeiBitReader bits(frame + 4, frame_size - 4);
    uint32_t reserved = 0;
    if (!bits.read(1, reserved) || reserved != 0) {
        error = "First MEI image frame has invalid reserved bits.";
        return false;
    }
    const size_t block_width = (width + 15) / 16;
    const size_t block_height = (height + 15) / 16;
    const size_t coefficients_per_macroblock = blocks_per_macroblock * 64;
    if (block_width > SIZE_MAX / block_height / coefficients_per_macroblock) {
        error = "First MEI frame coefficient count exceeds bounds.";
        return false;
    }
    const size_t total = block_width * block_height * coefficients_per_macroblock;
    HuffmanTree initial_tree;
    for (uint8_t &item : quantization) {
        int symbol = 0;
        if (!mei_huffman(bits, initial_tree, 0, symbol) || symbol < 0 || symbol > 255) {
            error = "First MEI frame quantization table is truncated.";
            return false;
        }
        item = static_cast<uint8_t>(symbol);
    }
    const size_t op_count = block_width * block_height * 2;
    if (!mei_gamma_bytes(bits, op_count, operations, error)) return false;
    if ((frame[1] & 0x01) != 0) {
        const size_t macroblocks = block_width * block_height;
        if (!mei_gamma_bytes(bits, macroblocks, motion_flags, error)
            || !mei_gamma_bytes(bits, macroblocks * 4, motion_vectors, error))
            return false;
    } else {
        motion_flags.clear();
        motion_vectors.clear();
    }
    // ERINA's image stream has independent adaptive trees from the initial table.
    HuffmanTree data_tree, length_tree;
    coefficients.clear();
    coefficients.reserve(total);
    while (coefficients.size() < total) {
        int symbol = 0;
        if (!mei_huffman(bits, data_tree, 0, symbol) || symbol < 0 || symbol > 255) {
            error = "First MEI frame ERINA coefficient stream is truncated.";
            return false;
        }
        if (symbol == 0) {
            int run = 0;
            const size_t remaining = total - coefficients.size();
            if (!mei_huffman(bits, length_tree, static_cast<uint32_t>(remaining), run)
                || run <= 0 || static_cast<size_t>(run) > remaining) {
                error = "First MEI frame ERINA zero run is invalid.";
                return false;
            }
            coefficients.insert(coefficients.end(), static_cast<size_t>(run), 0);
        } else {
            coefficients.push_back(yzk::wrap_s8(symbol));
        }
    }
    return true;
}

uint8_t mei_clamp_byte(int value) {
    return static_cast<uint8_t>(std::clamp(value, 0, 255));
}

void mei_filter_421_region(std::vector<uint8_t> &rgba, size_t image_width,
    size_t x_begin, size_t y_begin, size_t region_width, size_t region_height) {
    if (region_width < 2 || region_height < 2) return;
    std::vector<uint8_t> horizontal(region_width * region_height * 4);
    const auto source_offset = [=](size_t x, size_t y, size_t channel) {
        return ((y_begin + y) * image_width + x_begin + x) * 4 + channel;
    };
    // The vendor dispatches the 486 byte-average path for odd canvas
    // widths, even when the CPU has SSE. This applies to local regions
    // as well: it selects the filter before splitting the canvas.
    const bool round_up = (image_width & 1U) == 0;
    const auto average = [round_up](int a, int b) {
        return (a + b + (round_up ? 1 : 0)) / 2;
    };
    // The 486 horizontal tail stores the retained penultimate sample.
    const size_t last_source_x = region_width - (round_up ? 1 : 2);
    for (size_t y = 0; y < region_height; ++y) {
        for (size_t channel = 0; channel < 4; ++channel) {
            horizontal[(y * region_width) * 4 + channel] = rgba[source_offset(0, y, channel)];
            horizontal[(y * region_width + region_width - 1) * 4 + channel]
                = rgba[source_offset(last_source_x, y, channel)];
            for (size_t x = 1; x + 1 < region_width; ++x) {
                const int neighbors = average(
                    rgba[source_offset(x - 1, y, channel)],
                    rgba[source_offset(x + 1, y, channel)]);
                horizontal[(y * region_width + x) * 4 + channel]
                    = static_cast<uint8_t>(average(
                        rgba[source_offset(x, y, channel)], neighbors));
            }
        }
    }
    for (size_t y = 1; y + 1 < region_height; ++y) {
        for (size_t x = 0; x < region_width; ++x) {
            for (size_t channel = 0; channel < 4; ++channel) {
                const size_t dst = source_offset(x, y, channel);
                const int neighbors = average(
                    horizontal[((y - 1) * region_width + x) * 4 + channel],
                    horizontal[((y + 1) * region_width + x) * 4 + channel]);
                rgba[dst] = static_cast<uint8_t>(average(
                    horizontal[(y * region_width + x) * 4 + channel], neighbors));
            }
        }
    }
    for (size_t x = 0; x < region_width; ++x) {
        for (size_t channel = 0; channel < 4; ++channel) {
            rgba[source_offset(x, 0, channel)] = horizontal[x * 4 + channel];
            rgba[source_offset(x, region_height - 1, channel)]
                = horizontal[((region_height - 1) * region_width + x) * 4 + channel];
        }
    }
}

void mei_apply_local_loop_filter_421(std::vector<uint8_t> &rgba,
    size_t width, size_t height, const std::vector<int8_t> *motion_flags) {
    const size_t blocks_wide = (width + 15) / 16;
    const size_t blocks_high = (height + 15) / 16;
    if (!motion_flags || motion_flags->empty()) {
        mei_filter_421_region(rgba, width, 0, 0, width, height);
        return;
    }
    for (size_t by = 0; by < blocks_high; ++by) {
        size_t bx = 0;
        while (bx < blocks_wide) {
            const size_t block_index = by * blocks_wide + bx;
            if (block_index >= motion_flags->size() || (*motion_flags)[block_index] != 0) {
                ++bx;
                continue;
            }
            const size_t begin = bx;
            do {
                ++bx;
            } while (bx < blocks_wide
                && by * blocks_wide + bx < motion_flags->size()
                && (*motion_flags)[by * blocks_wide + bx] == 0);
            const size_t x_begin = begin * 16;
            const size_t x_end = std::min(width, bx * 16);
            const size_t y_begin = by * 16;
            const size_t y_end = std::min(height, y_begin + 16);
            mei_filter_421_region(rgba, width, x_begin, y_begin,
                x_end - x_begin, y_end - y_begin);
        }
    }
}

void mei_finish_filter(std::vector<uint8_t> &rgba, size_t width, size_t height,
    const std::vector<int8_t> *motion_flags, int operation_flags,
    uint32_t play_mode_flags, std::vector<uint8_t> *reference_rgba) {
    if ((play_mode_flags & kMeiPlayNoLoopFilter) == 0) {
        if ((operation_flags & 0x04) != 0 || (play_mode_flags & kMeiPlayUseLoopFilter) != 0) {
            if (reference_rgba)
                *reference_rgba = rgba;
            mei_filter_421_region(rgba, width, 0, 0, width, height);
        } else if ((operation_flags & 0x08) != 0) {
            // Authored local filtering updates the prediction surface in
            // place. With no separate reference buffer, callers reuse the
            // filtered display for subsequent P/B prediction.
            mei_apply_local_loop_filter_421(rgba, width, height, motion_flags);
        }
    }
}

bool reconstruct_mei_frame_pixels(size_t width, size_t height, MeiChromaSampling chroma, bool alpha,
    const std::vector<int8_t> &coefficients,
    const std::array<uint8_t, 128> &quantization,
    const std::vector<int8_t> &operations, std::vector<uint8_t> &rgba,
    int &minimum_luma, int &maximum_luma,
    std::string &error, bool differential = false,
    const std::vector<uint8_t> *reference = nullptr,
    const std::vector<int8_t> *motion_flags = nullptr,
    const std::vector<int8_t> *motion_vectors = nullptr,
    const std::vector<uint8_t> *next_reference = nullptr,
    bool allow_bidirectional = false, int operation_flags = 0,
    uint32_t play_mode_flags = 0,
    std::vector<uint8_t> *reference_rgba = nullptr) {
    const size_t block_width = (width + 15) / 16;
    const size_t block_height = (height + 15) / 16;
    const size_t blocks_per_macroblock = mei_blocks_per_macroblock(chroma, alpha);
    const bool full_chroma = chroma == MeiChromaSampling::yuv444;
    const size_t alpha_block_offset = full_chroma ? 12 : 6;
    if (coefficients.size() != block_width * block_height * blocks_per_macroblock * 64
        || operations.size() != block_width * block_height * 2) {
        error = "MEI frame reconstruction buffers have invalid dimensions.";
        return false;
    }
    const size_t macroblock_count = block_width * block_height;
    if (differential && ((!reference || reference->size() != width * height * 4)
        && (!next_reference || next_reference->size() != width * height * 4))) {
        error = "Differential MEI frame is missing its reference image.";
        return false;
    }
    if (differential && (!motion_flags || motion_flags->size() != macroblock_count
        || !motion_vectors || motion_vectors->size() != macroblock_count * 4)) {
        error = "Differential MEI frame is missing its reference image or motion tables.";
        return false;
    }
    constexpr size_t kBlockArea = 64;
    rgba.assign(width * height * 4, differential ? 0 : 255);
    std::array<std::array<int8_t, kBlockArea>, 16> spatial{};
    std::array<std::array<int16_t, kBlockArea>, 16> spectrum{};
    std::array<std::array<int16_t, kBlockArea>, 16> horizontal{};
    minimum_luma = 255;
    maximum_luma = 0;
    std::vector<int32_t> cumulative_vectors;
    if (differential) {
        cumulative_vectors.resize(motion_vectors->size());
        for (size_t i = 0; i < motion_vectors->size(); ++i)
            cumulative_vectors[i] = (*motion_vectors)[i];
        // Motion deltas are accumulated vertically, then horizontally,
        // wrapping each component back into a signed octet at each step.
        for (size_t y = 1; y < block_height; ++y) {
            for (size_t x = 0; x < block_width; ++x) {
                const size_t current = (y * block_width + x) * 4;
                const size_t above = current - block_width * 4;
                for (size_t component = 0; component < 4; ++component)
                    cumulative_vectors[current + component] = yzk::wrap_s8(
                        cumulative_vectors[current + component] + cumulative_vectors[above + component]);
            }
        }
        for (size_t y = 0; y < block_height; ++y) {
            for (size_t x = 1; x < block_width; ++x) {
                const size_t current = (y * block_width + x) * 4;
                const size_t previous = current - 4;
                for (size_t component = 0; component < 4; ++component)
                    cumulative_vectors[current + component] = yzk::wrap_s8(
                        cumulative_vectors[current + component] + cumulative_vectors[previous + component]);
            }
        }
    }
    for (size_t by = 0; by < block_height; ++by) {
        for (size_t bx = 0; bx < block_width; ++bx) {
            const size_t macroblock = by * block_width + bx;
            const size_t coefficient_base = macroblock * blocks_per_macroblock * kBlockArea;
            if (differential) {
                const int reference_mode = (*motion_flags)[macroblock];
                if ((reference_mode == 2 || reference_mode == -1) && !allow_bidirectional) {
                    error = "Bidirectional MEI frame requires both previous and next references.";
                    return false;
                }
                if ((reference_mode != 0 && reference_mode != 1
                    && reference_mode != 2 && reference_mode != -1)
                    || (reference_mode == 1 && !reference)
                    || ((reference_mode == -1 || reference_mode == 2) && !next_reference)) {
                    error = "MEI motion flag requests a missing or unsupported reference.";
                    return false;
                }
                const size_t dst_x = bx * 16;
                const size_t dst_y = by * 16;
                const size_t vector_index = macroblock * 4;
                auto reference_origin = [&](size_t component) {
                    int sx = static_cast<int>(dst_x) + static_cast<int>(yzk::floor_shift(cumulative_vectors[vector_index + component], 1));
                    int sy = static_cast<int>(dst_y) + static_cast<int>(yzk::floor_shift(cumulative_vectors[vector_index + component + 1], 1));
                    if (sx < 0 || sy < 0 || sx + 16 > static_cast<int>(width)
                        || sy + 16 > static_cast<int>(height)) {
                        sx = static_cast<int>(dst_x);
                        sy = static_cast<int>(dst_y);
                    }
                    return std::pair<int, int>(sx, sy);
                };
                const auto previous_origin = reference_mode == 1 || reference_mode == 2
                    ? reference_origin(0) : std::pair<int, int>(0, 0);
                const auto next_origin = reference_mode == -1 || reference_mode == 2
                    ? reference_origin(2) : std::pair<int, int>(0, 0);
                auto predicted_reference_pixel = [&](const std::vector<uint8_t> *image,
                    const std::pair<int, int> &origin, size_t component,
                    size_t local_x, size_t local_y, size_t channel) {
                    if (!image) return 0;
                    const bool horizontal_half =
                        (static_cast<uint8_t>(cumulative_vectors[vector_index + component]) & 1U) != 0;
                    const bool vertical_half =
                        (static_cast<uint8_t>(cumulative_vectors[vector_index + component + 1]) & 1U) != 0;
                    const auto sample = [&](size_t x, size_t y) {
                        const size_t source_x = std::min<size_t>(
                            static_cast<size_t>(origin.first) + x, width - 1);
                        const size_t source_y = std::min<size_t>(
                            static_cast<size_t>(origin.second) + y, height - 1);
                        return static_cast<int>((*image)[(source_y * width + source_x) * 4 + channel]);
                    };
                    const int top_left = sample(local_x, local_y);
                    if (!horizontal_half && !vertical_half) return top_left;
                    const int top_right = horizontal_half ? sample(local_x + 1, local_y) : top_left;
                    const int top = horizontal_half ? (top_left + top_right + 1) >> 1 : top_left;
                    if (!vertical_half) return top;
                    const int bottom_left = sample(local_x, local_y + 1);
                    const int bottom_right = horizontal_half
                        ? sample(yzk::mei_legacy::diagonal_lower_neighbor_x(local_x), local_y + 1)
                        : bottom_left;
                    const int bottom = horizontal_half
                        ? (bottom_left + bottom_right + 1) >> 1 : bottom_left;
                    return (top + bottom + 1) >> 1;
                };
                for (size_t local_y = 0; local_y < 16 && dst_y + local_y < height; ++local_y) {
                    for (size_t local_x = 0; local_x < 16 && dst_x + local_x < width; ++local_x) {
                        const size_t dst_pixel = ((dst_y + local_y) * width + dst_x + local_x) * 4;
                        for (size_t channel = 0; channel < 4; ++channel) {
                            const int previous_value = (reference_mode == 1 || reference_mode == 2)
                                ? predicted_reference_pixel(reference, previous_origin, 0, local_x, local_y, channel) : 0;
                            const int next_value = (reference_mode == -1 || reference_mode == 2)
                                ? predicted_reference_pixel(next_reference, next_origin, 2, local_x, local_y, channel) : 0;
                            if (reference_mode == 2)
                                rgba[dst_pixel + channel] = static_cast<uint8_t>((previous_value + next_value + 1) >> 1);
                            else if (reference_mode == 1)
                                rgba[dst_pixel + channel] = static_cast<uint8_t>(previous_value);
                            else if (reference_mode == -1)
                                rgba[dst_pixel + channel] = static_cast<uint8_t>(next_value);
                            else
                                rgba[dst_pixel + channel] = channel == 3 && !alpha ? 255 : 0;
                        }
                    }
                }
            }
            for (size_t block = 0; block < blocks_per_macroblock; ++block) {
                const bool alpha_block = alpha && block >= alpha_block_offset;
                const bool unsigned_intra = (block < 4 || alpha_block) && !differential;
                const bool chroma_block = block >= 4 && !alpha_block;
                const size_t operation_index = macroblock * 2 + (chroma_block ? 1 : 0);
                const int8_t operation = operations[operation_index];
                const size_t quant_base = chroma_block ? 64 : 0;
                spectrum[block].fill(0);
                static constexpr int zigzag[64] = {
                    0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,
                    12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,
                    35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,
                    58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63
                };
                for (size_t index = 0; index < kBlockArea; ++index) {
                    // Each zigzag coefficient is interleaved across all
                    // subblocks. For each four-block plane, its first DC
                    // predicts the three remaining DCs modulo signed octet.
                    int8_t coefficient = coefficients[coefficient_base + index * blocks_per_macroblock + block];
                    if (index == 0) {
                        const size_t dc_anchor = alpha_block ? alpha_block_offset : block & ~size_t{3};
                        if (block != dc_anchor && (full_chroma || block < 4 || alpha_block))
                            coefficient = yzk::wrap_s8(coefficient + coefficients[coefficient_base + dc_anchor]);
                    }
                    spectrum[block][zigzag[index]] = (full_chroma || alpha)
                        ? yzk::mei_legacy::dequantize_general(coefficient, quantization[quant_base + index], operation)
                        : yzk::mei_legacy::dequantize(coefficient, quantization[quant_base + index], operation);
                }
                // Preserve the Entis integer IDCT's asymmetric pass shifts:
                // the row pass shifts by 14 and the column pass by 16. Their
                // combined scale is unchanged by 15/15, but the intermediate
                // truncation changes decoded pixels when using 15/15.
                for (size_t y = 0; y < 8; ++y) {
                    for (size_t x = 0; x < 8; ++x) {
                        int64_t sum = 0;
                        for (size_t frequency = 0; frequency < 8; ++frequency)
                            sum += static_cast<int64_t>(spectrum[block][y * 8 + frequency])
                                * kLegacyIdctBasis[x][frequency];
                        horizontal[block][y * 8 + x] = yzk::clamp_s16(yzk::floor_shift(sum, 14));
                    }
                }
                for (size_t y = 0; y < 8; ++y) {
                    for (size_t x = 0; x < 8; ++x) {
                        int64_t sum = 0;
                        for (size_t frequency = 0; frequency < 8; ++frequency)
                            sum += static_cast<int64_t>(horizontal[block][frequency * 8 + x])
                                * kLegacyIdctBasis[y][frequency];
                        const int value = yzk::clamp_s16(yzk::floor_shift(sum, 16));
                        spatial[block][y * 8 + x] = unsigned_intra
                            ? yzk::wrap_s8(mei_clamp_byte(value))
                            : static_cast<int8_t>(std::clamp(value, -128, 127));
                    }
                }
            }
            // Only the 4:1:1 profile interpolates signed chroma. 4:4:4
            // takes each chroma sample directly from its matching 8x8 tile.
            for (size_t local_y = 0; local_y < 16; ++local_y) {
                const size_t y_block = local_y / 8;
                const size_t y_in_block = local_y % 8;
                for (size_t local_x = 0; local_x < 16; ++local_x) {
                    const size_t x_block = local_x / 8;
                    const size_t x_in_block = local_x % 8;
                    const size_t y_index = y_block * 2 + x_block;
                    const int y_value = differential
                        ? static_cast<int>(spatial[y_index][y_in_block * 8 + x_in_block])
                        : static_cast<int>(static_cast<uint8_t>(spatial[y_index][y_in_block * 8 + x_in_block]));
                    const size_t pos = y_in_block * 8 + x_in_block;
                    const int u = full_chroma ? spatial[4 + y_index][pos]
                        : yzk::mei_legacy::upsample_chroma(spatial[4], local_x, local_y);
                    const int v = full_chroma ? spatial[8 + y_index][pos]
                        : yzk::mei_legacy::upsample_chroma(spatial[5], local_x, local_y);
                    const size_t x = bx * 16 + local_x;
                    const bool delta_tail = differential && x >= (width & ~size_t{3});
                    // The vendor's 1–3 pixel tail converts luma as unsigned,
                    // saturates RGB to bytes, then reinterprets those bytes
                    // as signed residuals before AddImage doubles them.
                    auto rgb = yzk::mei_legacy::convert_rgb(
                        delta_tail ? static_cast<uint8_t>(y_value) : y_value, u, v);
                    if (delta_tail) {
                        rgb.red = yzk::wrap_s8(mei_clamp_byte(rgb.red));
                        rgb.green = yzk::wrap_s8(mei_clamp_byte(rgb.green));
                        rgb.blue = yzk::wrap_s8(mei_clamp_byte(rgb.blue));
                    }
                    minimum_luma = std::min(minimum_luma, y_value);
                    maximum_luma = std::max(maximum_luma, y_value);
                    const size_t y = by * 16 + local_y;
                    if (x >= width || y >= height) continue;
                    const size_t pixel = (y * width + x) * 4;
                    if (differential) {
                        // Legacy AddImage doubles the rounded RGB residuals,
                        // then saturates after adding them to the predictor.
                        rgba[pixel] = mei_clamp_byte(static_cast<int>(rgba[pixel]) + 2 * rgb.red);
                        rgba[pixel + 1] = mei_clamp_byte(static_cast<int>(rgba[pixel + 1]) + 2 * rgb.green);
                        rgba[pixel + 2] = mei_clamp_byte(static_cast<int>(rgba[pixel + 2]) + 2 * rgb.blue);
                        rgba[pixel + 3] = alpha ? mei_clamp_byte(
                            static_cast<int>(rgba[pixel + 3]) + 2 * spatial[alpha_block_offset + y_index][pos]) : 255;
                    } else {
                        rgba[pixel] = mei_clamp_byte(rgb.red);
                        rgba[pixel + 1] = mei_clamp_byte(rgb.green);
                        rgba[pixel + 2] = mei_clamp_byte(rgb.blue);
                        if (alpha) rgba[pixel + 3] = static_cast<uint8_t>(spatial[alpha_block_offset + y_index][pos]);
                    }
                }
            }
        }
    }
    mei_finish_filter(rgba, width, height, motion_flags, operation_flags, play_mode_flags, reference_rgba);
    return true;
}

Result<DecodedMeiFrame> decode_frame(ByteView payload, std::size_t width, std::size_t height,
    const MeiFrameRecord &record, ByteView previous, ByteView next, std::uint32_t flags,
    bool initial_preview) noexcept try {
    if (!payload.data || payload.size < 4 || payload.size != record.payload_size
        || payload.size > kMaxCodecInputBytes || width == 0 || height == 0
        || width > 16384 || height > 16384 || width > kMaxCodecOutputBytes / 4 / height)
        return {{}, {ErrorCode::invalid_input, "MEI frame dimensions or payload are outside supported bounds."}};
    const bool differential = !initial_preview && record.picture_type != 'I';
    const bool allow_bidir = differential && record.picture_type == 'B';
    if (!initial_preview &&
        (!differential ? record.record_type != "ImageFrm"
            : (record.record_type != "DiffeFrm" || (record.picture_type != 'P' && !allow_bidir))))
        return {{}, {ErrorCode::invalid_input, "MEI frame type and container record do not agree."}};
    const size_t blocks_per_macroblock = mei_blocks_per_macroblock(record.chroma, record.video_has_alpha);
    if (blocks_per_macroblock == 0)
        return {{}, {ErrorCode::unsupported, "Unsupported MEI DCT chroma layout."}};
    const auto pixel_bytes = width * height * 4;
    if (differential && (!previous.data || previous.size != pixel_bytes))
        return {{}, {ErrorCode::invalid_input, "Previous MEI reference frame has invalid dimensions."}};
    if (allow_bidir && (!next.data || next.size != pixel_bytes))
        return {{}, {ErrorCode::invalid_input, "MEI B-frame reference images have invalid dimensions."}};

    // Standalone callers also get an allocation bound. The outer extension
    // retained the tighter whole-session calculation (includes compressed
    // movie and metadata) in its owning adapter.
    const std::uint64_t coefficient_bytes = static_cast<std::uint64_t>((width + 15) / 16)
        * ((height + 15) / 16) * blocks_per_macroblock * 64;
    const std::uint64_t frame_live = payload.size
        + static_cast<std::uint64_t>(pixel_bytes) * (initial_preview ? 6 : 12)
        + coefficient_bytes * 4 + (initial_preview ? 0 : 2ULL * 1024ULL * 1024ULL)
        + (differential ? previous.size : 0) + (allow_bidir ? next.size : 0);
    if (frame_live > kMaxMeiWorkingSetBytes)
        return {{}, {ErrorCode::exhausted, "MEI frame estimated live working set would exceed the 256 MiB session budget."}};

    DecodedMeiFrame output;
    std::vector<std::int8_t> operations, motion_flags, motion_vectors;
    std::array<std::uint8_t, 128> quantization{};
    std::string error;
    output.entropy_decoded = decode_mei_i_frame_coefficients(payload.data, payload.size, width, height,
        blocks_per_macroblock, output.coefficients, quantization, operations, motion_flags, motion_vectors, error);
    if (!output.entropy_decoded)
        return {std::move(output), {ErrorCode::invalid_input, error.c_str()}};

    // Keep input copies and filter/reference order identical to A. Any
    // buffer lifetime/zero-copy change requires its separate measurement.
    std::vector<std::uint8_t> previous_copy, next_copy;
    if (differential) previous_copy.assign(previous.data, previous.data + previous.size);
    if (allow_bidir) next_copy.assign(next.data, next.data + next.size);
    const bool reconstructed = reconstruct_mei_frame_pixels(width, height, record.chroma, record.video_has_alpha,
        output.coefficients,
        quantization, operations, output.rgba, output.minimum_luma, output.maximum_luma, error,
        differential, differential ? &previous_copy : nullptr, differential ? &motion_flags : nullptr,
        differential ? &motion_vectors : nullptr, allow_bidir ? &next_copy : nullptr, allow_bidir,
        record.operation_flags, flags, &output.reference_rgba);
    if (!reconstructed)
        return {std::move(output), {ErrorCode::invalid_input, error.c_str()}};
    return {std::move(output), {}};
} catch (const std::bad_alloc &) {
    return {{}, {ErrorCode::allocation_failure, "Cannot allocate MEI frame buffers."}};
} catch (const std::exception &error) {
    return {{}, {ErrorCode::internal_error, error.what()}};
} catch (...) {
    return {{}, {ErrorCode::internal_error, "Unknown native codec error."}};
}

} // namespace

#if defined(YZK_CODEC_LOT_REFERENCE) || defined(YZK_CODEC_LOT_CORE_API)
#include "research/lot_i_reference.inc"
#endif

Result<DecodedMeiFrame> decode_mei_frame(ByteView encoded_frame, std::size_t width,
    std::size_t height, const MeiFrameRecord &record, ByteView previous_rgba,
    ByteView next_rgba, std::uint32_t flags) noexcept {
    return decode_frame(encoded_frame, width, height, record, previous_rgba, next_rgba, flags, false);
}

Result<DecodedMeiFrame> decode_mei_first_frame(ByteView encoded_frame,
    std::size_t width, std::size_t height, const MeiFrameRecord &record) noexcept {
    return decode_frame(encoded_frame, width, height, record, {}, {}, 0, true);
}

#if defined(YZK_CODEC_LOT_REFERENCE) || defined(YZK_CODEC_LOT_CORE_API)
namespace research {

Result<LotMixedPicture> decode_lot_mixed_picture(ByteView payload,
    std::size_t width, std::size_t height, const MeiFrameRecord &record,
    ByteView previous, ByteView next, std::uint32_t flags) noexcept try {
    if (!payload.data || payload.size < 4 || payload.size != record.payload_size
        || payload.size > 2U * 1024U * 1024U || width == 0 || height == 0
        || width > 1024 || height > 1024 || (width % 16) != 0 || (height % 16) != 0
        || record.video_has_alpha || mei_blocks_per_macroblock(record.chroma) == 0
        || payload.data[0] != 0x28 || payload.data[3] != 8
        || payload.data[1] != record.operation_flags || payload.data[2] != record.encode_type
        || (flags != 0 && flags != kMeiPlayNoLoopFilter && flags != kMeiPlayUseLoopFilter))
        return {{}, {ErrorCode::invalid_input, "Unsupported LOT mixed picture."}};

    if (record.picture_type != 'I') {
        if (record.encode_type != 1 || record.record_type != "DiffeFrm"
            || !((record.picture_type == 'P' && record.operation_flags == 5)
                || (record.picture_type == 'B' && record.operation_flags == 7)))
            return {{}, {ErrorCode::unsupported, "LOT research admits only DCT delta pictures."}};
        auto frame = decode_mei_frame(payload, width, height, record, previous, next, flags);
        if (!frame) return {{}, frame.status};
        return {{std::move(frame.value.rgba), std::move(frame.value.reference_rgba)}, {}};
    }
    if (record.encode_type != 0 || record.record_type != "ImageFrm" || record.operation_flags != 4)
        return {{}, {ErrorCode::unsupported, "LOT research admits only LOT anchors."}};

    auto image = decode_lot_i(payload, width, height, record.chroma, false);
    if (!image) return {{}, image.status};
    LotMixedPicture output;
    output.rgba.resize(width * height * 4, 255);
    for (std::size_t pixel = 0; pixel < width * height; ++pixel)
        std::copy_n(image.value.rgb.data() + 3 * pixel, 3, output.rgba.data() + 4 * pixel);
    // Predictions use the raw anchor. Filtering only its displayed copy
    // also matches the ordinary DCT full-picture filter contract.
    mei_finish_filter(output.rgba, width, height, nullptr, record.operation_flags,
        flags, &output.reference_rgba);
    return {std::move(output), {}};
} catch (const std::bad_alloc &) {
    return {{}, {ErrorCode::allocation_failure, "Cannot allocate LOT mixed picture buffers."}};
} catch (...) {
    return {{}, {ErrorCode::internal_error, "Unknown LOT mixed picture error."}};
}

} // namespace research
#endif

} // namespace yzk::codec
