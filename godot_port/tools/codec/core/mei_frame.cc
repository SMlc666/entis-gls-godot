// SPDX-License-Identifier: GPL-3.0-or-later
#include "mei_frame.h"
#include "limits.h"
#include "../defined_integer.h"
#include "../mei_idct.h"
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_PREDICTION)
#include "../mei_prediction.h"
#endif
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_FILTER)
#include "../mei_filter.h"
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

bool mei_gamma(MeiBitReader &bits, uint32_t &value) {
    uint32_t bit = 0;
    if (!bits.read(1, bit)) return false;
    if (!bit) { value = 1; return true; }
    uint32_t base = 2, code = 0;
    for (unsigned n = 0; n < 31; ++n) {
        if (!bits.read(1, bit)) return false;
        code = (code << 1) | bit;
        if (!bits.read(1, bit)) return false;
        if (!bit) { value = code + base; return true; }
        if (base > (UINT32_MAX >> 1)) return false;
        base <<= 1;
    }
    return false;
}

bool mei_huffman(MeiBitReader &bits, au::dec::entis::common::HuffmanTree &tree,
    bool gamma_escape, int &value) {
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
    if (gamma_escape) {
        if (!mei_gamma(bits, raw)) return false;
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
        if (!mei_gamma(bits, run) || run == 0) {
            error = "First MEI frame gamma-coded run is invalid.";
            return false;
        }
        const size_t run_size = std::min<size_t>(run, decoded.size() - cursor);
        if (zero_run) {
            cursor += run_size;
        } else {
            for (size_t i = 0; i < run_size; ++i) {
                uint32_t sign = 0, magnitude = 0;
                if (!bits.read(1, sign) || !mei_gamma(bits, magnitude)
                    || magnitude == 0 || magnitude > 128) {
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
    size_t width, size_t height, std::vector<int8_t> &coefficients,
    std::array<uint8_t, 128> &quantization, std::vector<int8_t> &operations,
    std::vector<int8_t> &motion_flags, std::vector<int8_t> &motion_vectors,
    std::string &error) {
    using namespace au::dec::entis::common;
    if (!frame || frame_size < 4 || frame[0] != 0x28
        || frame[2] != 1 || frame[3] != 8 || width == 0 || height == 0) {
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
    if (block_width > SIZE_MAX / block_height / 384) {
        error = "First MEI frame coefficient count exceeds bounds.";
        return false;
    }
    const size_t total = block_width * block_height * 384;
    HuffmanTree initial_tree;
    for (uint8_t &item : quantization) {
        int symbol = 0;
        if (!mei_huffman(bits, initial_tree, false, symbol) || symbol < 0 || symbol > 255) {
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
    size_t pending_zeros = 0;
    while (coefficients.size() < total) {
        if (pending_zeros) {
            const size_t count = std::min(pending_zeros, total - coefficients.size());
            coefficients.insert(coefficients.end(), count, 0);
            pending_zeros -= count;
            continue;
        }
        int symbol = 0;
        if (!mei_huffman(bits, data_tree, false, symbol) || symbol < 0 || symbol > 255) {
            error = "First MEI frame ERINA coefficient stream is truncated.";
            return false;
        }
        if (symbol == 0) {
            int run = 0;
            if (!mei_huffman(bits, length_tree, true, run) || run <= 0 || static_cast<size_t>(run) > total) {
                error = "First MEI frame ERINA zero run is invalid.";
                return false;
            }
            pending_zeros = static_cast<size_t>(run);
        } else {
            coefficients.push_back(yzk::wrap_s8(symbol));
        }
    }
    return true;
}

uint8_t mei_clamp_byte(int value) {
    return static_cast<uint8_t>(std::clamp(value, 0, 255));
}

#if !defined(YZK_CODEC_EXPERIMENTAL_MEI_FILTER)
int mei_average_byte(int left, int right) {
    // Matches the rounded byte average used by Entis' 486 loop-filter path.
    return ((left >> 1) & 0x7f) + ((right >> 1) & 0x7f) + (left & right & 1);
}

void mei_filter_421_region(std::vector<uint8_t> &rgba, size_t image_width,
    size_t x_begin, size_t y_begin, size_t region_width, size_t region_height) {
    if (region_width < 2 || region_height < 2) return;
    std::vector<uint8_t> horizontal(region_width * region_height * 4);
    const auto source_offset = [=](size_t x, size_t y, size_t channel) {
        return ((y_begin + y) * image_width + x_begin + x) * 4 + channel;
    };
    for (size_t y = 0; y < region_height; ++y) {
        for (size_t channel = 0; channel < 4; ++channel) {
            horizontal[(y * region_width) * 4 + channel] = rgba[source_offset(0, y, channel)];
            horizontal[(y * region_width + region_width - 1) * 4 + channel]
                = rgba[source_offset(region_width - 1, y, channel)];
            for (size_t x = 1; x + 1 < region_width; ++x) {
                const int neighbors = mei_average_byte(
                    rgba[source_offset(x - 1, y, channel)],
                    rgba[source_offset(x + 1, y, channel)]);
                horizontal[(y * region_width + x) * 4 + channel]
                    = static_cast<uint8_t>(mei_average_byte(
                        rgba[source_offset(x, y, channel)], neighbors));
            }
        }
    }
    for (size_t y = 1; y + 1 < region_height; ++y) {
        for (size_t x = 0; x < region_width; ++x) {
            for (size_t channel = 0; channel < 4; ++channel) {
                const size_t dst = source_offset(x, y, channel);
                const int neighbors = mei_average_byte(
                    horizontal[((y - 1) * region_width + x) * 4 + channel],
                    horizontal[((y + 1) * region_width + x) * 4 + channel]);
                rgba[dst] = static_cast<uint8_t>(mei_average_byte(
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

#endif

struct MeiLoopFilterScratch {
    void apply(std::vector<uint8_t> &rgba, size_t image_width,
        size_t x_begin, size_t y_begin, size_t region_width, size_t region_height) {
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_FILTER)
        if (region_width < 2 || region_height < 2) return;
        yzk::mei_filter::filter_region(rgba.data() + (y_begin * image_width + x_begin) * 4,
            image_width, region_width, region_height, scratch_);
#else
        mei_filter_421_region(rgba, image_width, x_begin, y_begin, region_width, region_height);
#endif
    }
private:
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_FILTER)
    std::vector<uint8_t> scratch_;
#endif
};

void mei_apply_local_loop_filter_421(std::vector<uint8_t> &rgba,
    size_t width, size_t height, const std::vector<int8_t> *motion_flags,
    MeiLoopFilterScratch &scratch) {
    const size_t blocks_wide = (width + 15) / 16;
    const size_t blocks_high = (height + 15) / 16;
    if (!motion_flags || motion_flags->empty()) {
        scratch.apply(rgba, width, 0, 0, width, height);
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
            scratch.apply(rgba, width, x_begin, y_begin,
                x_end - x_begin, y_end - y_begin);
        }
    }
}

bool reconstruct_mei_frame_pixels(size_t width, size_t height,
    const std::vector<int8_t> &coefficients,
    const std::array<uint8_t, 128> &quantization,
    const std::vector<int8_t> &operations, std::vector<uint8_t> &rgba,
    int &minimum_luma, int &maximum_luma,
    std::string &error, bool differential = false,
    ByteView reference = {},
    const std::vector<int8_t> *motion_flags = nullptr,
    const std::vector<int8_t> *motion_vectors = nullptr,
    ByteView next_reference = {},
    bool allow_bidirectional = false, int operation_flags = 0,
    uint32_t play_mode_flags = 0,
    std::vector<uint8_t> *reference_rgba = nullptr, MeiTileExecutor executor = {}) {
    const size_t block_width = (width + 15) / 16;
    const size_t block_height = (height + 15) / 16;
    if (coefficients.size() != block_width * block_height * 384
        || operations.size() != block_width * block_height * 2) {
        error = "MEI frame reconstruction buffers have invalid dimensions.";
        return false;
    }
    const size_t macroblock_count = block_width * block_height;
    if (differential && ((!reference.data || reference.size != width * height * 4)
        && (!next_reference.data || next_reference.size != width * height * 4))) {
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
    minimum_luma = 255;
    maximum_luma = 0;
    std::vector<int32_t> cumulative_vectors;
    if (differential) {
        cumulative_vectors.resize(motion_vectors->size());
        for (size_t i = 0; i < motion_vectors->size(); ++i)
            cumulative_vectors[i] = (*motion_vectors)[i];
        for (size_t y = 1; y < block_height; ++y) {
            for (size_t x = 0; x < block_width; ++x) {
                const size_t current = (y * block_width + x) * 4;
                const size_t above = current - block_width * 4;
                for (size_t component = 0; component < 4; ++component)
                    cumulative_vectors[current + component] += cumulative_vectors[above + component];
            }
        }
        for (size_t y = 0; y < block_height; ++y) {
            for (size_t x = 1; x < block_width; ++x) {
                const size_t current = (y * block_width + x) * 4;
                const size_t previous = current - 4;
                for (size_t component = 0; component < 4; ++component)
                    cumulative_vectors[current + component] += cumulative_vectors[previous + component];
            }
        }
    }
    if (differential) {
        for (int reference_mode : *motion_flags) {
            if ((reference_mode == 2 || reference_mode == -1) && !allow_bidirectional) {
                error = "Bidirectional MEI frame requires both previous and next references.";
                return false;
            }
            if ((reference_mode != 0 && reference_mode != 1
                && reference_mode != 2 && reference_mode != -1)
                || (reference_mode == 1 && !reference.data)
                || ((reference_mode == -1 || reference_mode == 2) && !next_reference.data)) {
                error = "MEI motion flag requests a missing or unsupported reference.";
                return false;
            }
        }
    }

    struct LumaRange {
        int minimum = 255;
        int maximum = 0;
    };
    const auto reconstruct_rows = [&](size_t first_row, size_t end_row,
        LumaRange *row_luma) noexcept {
        std::array<std::array<int8_t, kBlockArea>, 6> spatial;
        for (size_t by = first_row; by < end_row; ++by) {
            int &row_minimum = row_luma ? row_luma[by].minimum : minimum_luma;
            int &row_maximum = row_luma ? row_luma[by].maximum : maximum_luma;
            for (size_t bx = 0; bx < block_width; ++bx) {
                const size_t macroblock = by * block_width + bx;
                const size_t coefficient_base = macroblock * 384;
                if (differential) {
                    const int reference_mode = (*motion_flags)[macroblock];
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
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_PREDICTION)
                    namespace prediction = yzk::mei_prediction;
                    const auto make_reference = [&](ByteView image,
                        const std::pair<int, int> &origin, size_t component) {
                        return prediction::Reference{image.data,
                            static_cast<size_t>(origin.first),
                            static_cast<size_t>(origin.second),
                            (cumulative_vectors[vector_index + component] & 1) != 0,
                            (cumulative_vectors[vector_index + component + 1] & 1) != 0};
                    };
                    const auto prev = make_reference(reference, previous_origin, 0);
                    const auto next = make_reference(next_reference, next_origin, 2);
                    const bool has_prev = reference.data && (reference_mode == 1 || reference_mode == 2);
                    const bool has_next = next_reference.data && (reference_mode == -1 || reference_mode == 2);
                    const size_t dst_cols = std::min<size_t>(16, width - dst_x);
                    const size_t dst_rows = std::min<size_t>(16, height - dst_y);
                    for (size_t y = 0; y < dst_rows; ++y) {
                        // A valid bidirectional frame with only the next reference
                        // retains the baseline zero contribution from the previous.
                        // Real B-frame API requires both, but preserve this local
                        // contract if reused with just one reference.
                        if (reference_mode == 2 && !has_prev) {
                            auto *row = rgba.data() + ((dst_y + y) * width + dst_x) * 4;
                            prediction::predict_row(row, dst_cols, width, height, y, nullptr, &next);
                            for (size_t i = 0; i < dst_cols * 4; ++i)
                                row[i] = prediction::average(row[i], uint8_t{0});
                        } else {
                            prediction::predict_row(rgba.data() + ((dst_y + y) * width + dst_x) * 4,
                                dst_cols, width, height, y, has_prev ? &prev : nullptr, has_next ? &next : nullptr);
                        }
                    }
#else
                    auto predicted_reference_pixel = [&](ByteView image,
                        const std::pair<int, int> &origin, size_t component,
                        size_t local_x, size_t local_y, size_t channel) {
                        if (!image.data) return 0;
                        const int horizontal_half = cumulative_vectors[vector_index + component] & 1;
                        const int vertical_half = cumulative_vectors[vector_index + component + 1] & 1;
                        const auto sample = [&](size_t x, size_t y) {
                            const size_t source_x = std::min<size_t>(
                                static_cast<size_t>(origin.first) + x, width - 1);
                            const size_t source_y = std::min<size_t>(
                                static_cast<size_t>(origin.second) + y, height - 1);
                            return static_cast<int>(image.data[(source_y * width + source_x) * 4 + channel]);
                        };
                        const int top_left = sample(local_x, local_y);
                        if (!horizontal_half && !vertical_half) return top_left;
                        const int top_right = horizontal_half ? sample(local_x + 1, local_y) : top_left;
                        const int top = horizontal_half ? (top_left + top_right + 1) >> 1 : top_left;
                        if (!vertical_half) return top;
                        const int bottom_left = sample(local_x, local_y + 1);
                        const int bottom_right = horizontal_half
                            ? sample(local_x + 1, local_y + 1) : bottom_left;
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
                                    rgba[dst_pixel + channel] = channel == 3 ? 255 : 0;
                            }
                        }
                    }
#endif
                }
                for (size_t block = 0; block < 6; ++block) {
                    const size_t operation_index = macroblock * 2 + (block >= 4 ? 1 : 0);
                    const int8_t operation = operations[operation_index];
                    const size_t quant_base = block < 4 ? 0 : 64;
                    yzk::mei_idct::Block spectrum;
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_IDCT)
                    bool has_ac = false;
#endif
                    static constexpr int zigzag[64] = {
                        0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,
                        12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,
                        35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,
                        58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63
                    };
                    for (size_t index = 0; index < kBlockArea; ++index) {
                        // ERI's 4:1:1 stream interleaves the six blocks at each
                        // coefficient position: Y0,Y1,Y2,Y3,U,V, then the next
                        // zigzag position. The four Y blocks delta-code their DC
                        // terms against Y0's DC.
                        int8_t coefficient = coefficients[coefficient_base + index * 6 + block];
                        if (block > 0 && block < 4 && index == 0)
                            coefficient = yzk::wrap_s8(coefficient + coefficients[coefficient_base]);
                        spectrum[zigzag[index]] = yzk::dequantize_mei(
                            coefficient, quantization[quant_base + index], operation);
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_IDCT)
                        has_ac |= index != 0 && spectrum[zigzag[index]] != 0;
#endif
                    }
                    const bool unsigned_luma = block < 4 && !differential;
                    const auto convert = [unsigned_luma](int value) -> int8_t {
                        return unsigned_luma ? yzk::wrap_s8(mei_clamp_byte(value))
                            : static_cast<int8_t>(std::clamp(value, -128, 127));
                    };
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_IDCT)
                    if (!has_ac) {
                        spatial[block].fill(convert(yzk::mei_idct::dc_transform(spectrum[0])));
                        continue;
                    }
#endif
                    yzk::mei_idct::Block samples;
#if defined(YZK_CODEC_EXPERIMENTAL_MEI_IDCT)
                    yzk::mei_idct::native_transform(spectrum, samples);
#else
                    yzk::mei_idct::scalar_transform(spectrum, samples);
#endif
                    std::transform(samples.begin(), samples.end(), spatial[block].begin(), convert);
                }
                // 4:1:1 stores U and V as 8x8 planes replicated to 16x16 pixels.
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
                        const int u = spatial[4][(local_y / 2) * 8 + local_x / 2];
                        const int v = spatial[5][(local_y / 2) * 8 + local_x / 2];
                        row_minimum = std::min(row_minimum, y_value);
                        row_maximum = std::max(row_maximum, y_value);
                        const size_t x = bx * 16 + local_x;
                        const size_t y = by * 16 + local_y;
                        if (x >= width || y >= height) continue;
                        const size_t pixel = (y * width + x) * 4;
                        if (differential) {
                            // Entis scales Y/U/V before its RGB conversion and
                            // clips only after adding each residual to its
                            // reference pixel. Clipping the unscaled residual
                            // first loses odd values and overflows on saturated
                            // chroma.
                            const int y2 = y_value * 2;
                            const int u2 = u * 2;
                            const int v2 = v * 2;
                            const int u7 = u2 * 7;
                            const int u3 = u2 * 3;
                            const int v3 = v2 * 3;
                            const int blue_delta = y2 + static_cast<int>(yzk::floor_shift(u7, 2));
                            const int green_delta = y2 - static_cast<int>(yzk::floor_shift(u3 + v3 + v3, 3));
                            const int red_delta = y2 + static_cast<int>(yzk::floor_shift(v3, 1));
                            rgba[pixel] = mei_clamp_byte(static_cast<int>(rgba[pixel]) + red_delta);
                            rgba[pixel + 1] = mei_clamp_byte(static_cast<int>(rgba[pixel + 1]) + green_delta);
                            rgba[pixel + 2] = mei_clamp_byte(static_cast<int>(rgba[pixel + 2]) + blue_delta);
                            rgba[pixel + 3] = 255;
                        } else {
                            const int blue = y_value + static_cast<int>(yzk::floor_shift(u * 7, 2));
                            const int green = y_value - static_cast<int>(yzk::floor_shift(u * 3 + v * 6, 3));
                            const int red = y_value + static_cast<int>(yzk::floor_shift(v * 3, 1));
                            rgba[pixel] = mei_clamp_byte(red);
                            rgba[pixel + 1] = mei_clamp_byte(green);
                            rgba[pixel + 2] = mei_clamp_byte(blue);
                        }
                    }
                }
            }
        }
    };

    if (!executor.run || block_height < 2) {
        reconstruct_rows(0, block_height, nullptr);
    } else {
        std::vector<LumaRange> row_luma(block_height);
        auto dispatch = [&](size_t first_row, size_t end_row) noexcept {
            reconstruct_rows(first_row, end_row, row_luma.data());
        };
        const auto task = [](void *state, size_t first_row, size_t end_row) noexcept {
            (*static_cast<decltype(dispatch) *>(state))(first_row, end_row);
        };
        executor.run(executor.scheduler, block_height, task, &dispatch);
        for (const auto &row : row_luma) {
            minimum_luma = std::min(minimum_luma, row.minimum);
            maximum_luma = std::max(maximum_luma, row.maximum);
        }
    }
    if ((play_mode_flags & kMeiPlayNoLoopFilter) == 0) {
        MeiLoopFilterScratch scratch;
        if ((operation_flags & 0x04) != 0 || (play_mode_flags & kMeiPlayUseLoopFilter) != 0) {
            if (reference_rgba)
                *reference_rgba = rgba;
            scratch.apply(rgba, width, 0, 0, width, height);
        } else if ((operation_flags & 0x08) != 0) {
            if (reference_rgba)
                *reference_rgba = rgba;
            mei_apply_local_loop_filter_421(rgba, width, height, motion_flags, scratch);
        }
    }
    return true;
}

Result<DecodedMeiFrame> decode_frame(ByteView payload, std::size_t width, std::size_t height,
    const MeiFrameRecord &record, ByteView previous, ByteView next, std::uint32_t flags,
    bool initial_preview, MeiTileExecutor executor) noexcept try {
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
    const auto pixel_bytes = width * height * 4;
    if (differential && (!previous.data || previous.size != pixel_bytes))
        return {{}, {ErrorCode::invalid_input, "Previous MEI reference frame has invalid dimensions."}};
    if (allow_bidir && (!next.data || next.size != pixel_bytes))
        return {{}, {ErrorCode::invalid_input, "MEI B-frame reference images have invalid dimensions."}};

    // Standalone callers also get an allocation bound. The outer extension
    // retained the tighter whole-session calculation (includes compressed
    // movie and metadata) in its owning adapter.
    const std::uint64_t coefficient_bytes = static_cast<std::uint64_t>((width + 15) / 16)
        * ((height + 15) / 16) * 384;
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
        output.coefficients, quantization, operations, motion_flags, motion_vectors, error);
    if (!output.entropy_decoded)
        return {std::move(output), {ErrorCode::invalid_input, error.c_str()}};

    ByteView previous_pixels = differential ? previous : ByteView{};
    ByteView next_pixels = allow_bidir ? next : ByteView{};
#if !defined(YZK_CODEC_EXPERIMENTAL_MEI_PREDICTION)
    // Preserve the baseline ownership and allocation envelope on the
    // default path. The experimental path only borrows for this call.
    std::vector<std::uint8_t> previous_copy, next_copy;
    if (differential) {
        previous_copy.assign(previous.data, previous.data + previous.size);
        previous_pixels = {previous_copy.data(), previous_copy.size()};
    }
    if (allow_bidir) {
        next_copy.assign(next.data, next.data + next.size);
        next_pixels = {next_copy.data(), next_copy.size()};
    }
#endif
    const bool reconstructed = reconstruct_mei_frame_pixels(width, height, output.coefficients,
        quantization, operations, output.rgba, output.minimum_luma, output.maximum_luma, error,
        differential, previous_pixels, differential ? &motion_flags : nullptr,
        differential ? &motion_vectors : nullptr, next_pixels, allow_bidir,
        record.operation_flags, flags, &output.reference_rgba, executor);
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

Result<DecodedMeiFrame> decode_mei_frame(ByteView encoded_frame, std::size_t width,
    std::size_t height, const MeiFrameRecord &record, ByteView previous_rgba,
    ByteView next_rgba, std::uint32_t flags, MeiTileExecutor executor) noexcept {
    return decode_frame(encoded_frame, width, height, record, previous_rgba, next_rgba, flags, false, executor);
}

Result<DecodedMeiFrame> decode_mei_first_frame(ByteView encoded_frame,
    std::size_t width, std::size_t height, const MeiFrameRecord &record) noexcept {
    return decode_frame(encoded_frame, width, height, record, {}, {}, 0, true, {});
}

} // namespace yzk::codec
