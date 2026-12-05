// SPDX-License-Identifier: GPL-3.0-or-later
// In-process native codec shared library for Godot Yosuga no Sora port.
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <algorithm>
#include <chrono>
#include <cstring>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "codec/core/container.h"
#include "codec/core/codec_limits.h"
#include "codec/core/shading.h"
#include "codec/core/erisan.h"
#include "codec/core/mei_audio.h"
#include "codec/core/mei_frame.h"
#include "codec/core/still_audio.h"

#include <godot_cpp/classes/ref_counted.hpp>
#include <godot_cpp/core/class_db.hpp>
#include <godot_cpp/core/defs.hpp>
#include <godot_cpp/godot.hpp>
#include <godot_cpp/variant/dictionary.hpp>
#include <godot_cpp/variant/array.hpp>
#include <godot_cpp/variant/packed_byte_array.hpp>

#if defined(_WIN32)
#define YZK_EXPORT __declspec(dllexport)
#else
#define YZK_EXPORT __attribute__((visibility("default")))
#endif

extern "C" YZK_EXPORT int yzk_decode_erisan(const uint8_t *, size_t, uint8_t *, size_t);

namespace {

namespace codec = yzk::codec;
using codec::kMaxCodecInputBytes;
using codec::kMaxCodecOutputBytes;
using codec::kMaxMeiWorkingSetBytes;
using codec::MeiFrameRecord;

godot::Dictionary codec_failure(const char *message) {
    godot::Dictionary result;
    result["ok"] = false;
    result["error"] = godot::String::utf8(message);
    return result;
}

godot::Dictionary codec_failure(const std::string &message) {
    return codec_failure(message.c_str());
}

uint8_t *allocate_packed_output(godot::PackedByteArray &output, size_t count) {
    if (count > static_cast<size_t>(std::numeric_limits<int64_t>::max())
        || output.resize(static_cast<int64_t>(count)) != godot::OK)
        throw std::runtime_error("Cannot allocate codec output.");
    if (count == 0) return nullptr;
    uint8_t *destination = output.ptrw();
    if (!destination)
        throw std::runtime_error("Cannot access codec output.");
    return destination;
}

godot::PackedByteArray copy_packed_output(const void *source, size_t count) {
    godot::PackedByteArray output;
    uint8_t *destination = allocate_packed_output(output, count);
    if (count != 0) std::memcpy(destination, source, count);
    return output;
}

codec::ByteView bytes(const godot::PackedByteArray &input) {
    return {input.ptr(), static_cast<size_t>(input.size())};
}

uint8_t *allocate_sink(void *state, size_t size) {
    return allocate_packed_output(*static_cast<godot::PackedByteArray *>(state), size);
}

} // namespace

namespace godot {

class YzkCodec final : public RefCounted {
    GDCLASS(YzkCodec, RefCounted)

    struct MeiMovieIndex : codec::MeiIndexMetadata {
        PackedByteArray source;
        bool attempted = false;
        bool valid = false;
        std::string error;
        uint64_t build_count = 0;
        uint64_t reuse_count = 0;
        uint64_t validation_us = 0;
    };

    mutable std::mutex mei_index_mutex_;
    mutable MeiMovieIndex mei_index_;

    bool get_or_build_mei_index(const PackedByteArray &input, std::string &error) const {
        // Holding this snapshot keeps the backing allocation alive. Godot's
        // PackedByteArray copy-on-write makes writes detach from the shared
        // storage, so a live snapshot plus size/pointer identity is a stable
        // immutable-content key without rescanning a large movie on every seek.
        if (mei_index_.attempted && mei_index_.source.size() == input.size()
            && mei_index_.source.ptr() == input.ptr()) {
            ++mei_index_.reuse_count;
            error = mei_index_.error;
            return mei_index_.valid;
        }

        // Publish only a completed validation attempt. If allocation or
        // validation throws, callers receive the exception at the API boundary
        // and a subsequent request never reuses an incomplete index.
        MeiMovieIndex candidate;
        candidate.build_count = mei_index_.build_count + 1;
        candidate.reuse_count = mei_index_.reuse_count;
        candidate.validation_us = mei_index_.validation_us;
        candidate.attempted = true;
        candidate.source = input;
        const auto started = std::chrono::steady_clock::now();
        auto parsed = codec::inspect_mei({input.ptr(), static_cast<size_t>(input.size())});
        if (parsed.status.code == codec::ErrorCode::allocation_failure
            || parsed.status.code == codec::ErrorCode::internal_error) {
            // As before, transient errors never publish an attempted cache key.
            error = parsed.status.message();
            return false;
        }
        candidate.valid = static_cast<bool>(parsed);
        if (candidate.valid)
            static_cast<codec::MeiIndexMetadata &>(candidate) = std::move(parsed.value);
        else
            candidate.error = parsed.status.message();
        const auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now() - started).count();
        candidate.validation_us += static_cast<uint64_t>(std::max<int64_t>(elapsed, 0));
        error = candidate.error;
        mei_index_ = std::move(candidate);
        return mei_index_.valid;
    }

protected:
    static void _bind_methods();

public:
    Dictionary decode_erisan(const PackedByteArray &input, int64_t expected_size) const;
    Dictionary encode_native_context(const PackedByteArray &input) const;
    Dictionary decode_native_context(const PackedByteArray &input, int64_t expected_size) const;
    Dictionary decode_eri(const PackedByteArray &input) const;
    Dictionary decode_mio(const PackedByteArray &input) const;
    Dictionary decode_mei(const PackedByteArray &input) const;
    Dictionary get_mei_index_stats() const;
    Dictionary decode_mei_i_frame(const PackedByteArray &input, int64_t frame_index,
        int64_t play_mode_flags = 0) const;
    Dictionary decode_mei_p_frame(const PackedByteArray &input, int64_t frame_index,
        const PackedByteArray &previous_rgba, int64_t play_mode_flags = 0) const;
    Dictionary decode_mei_b_frame(const PackedByteArray &input, int64_t frame_index,
        const PackedByteArray &previous_rgba, const PackedByteArray &next_rgba,
        int64_t play_mode_flags = 0) const;
    Array build_shading_levels(const PackedByteArray &rgba, int64_t width, int64_t height) const;
};

void YzkCodec::_bind_methods() {
    ClassDB::bind_method(D_METHOD("decode_erisan", "input", "expected_size"), &YzkCodec::decode_erisan);
    ClassDB::bind_method(D_METHOD("encode_native_context", "input"), &YzkCodec::encode_native_context);
    ClassDB::bind_method(D_METHOD("decode_native_context", "input", "expected_size"), &YzkCodec::decode_native_context);
    ClassDB::bind_method(D_METHOD("decode_eri", "input"), &YzkCodec::decode_eri);
    ClassDB::bind_method(D_METHOD("decode_mio", "input"), &YzkCodec::decode_mio);
    ClassDB::bind_method(D_METHOD("decode_mei", "input"), &YzkCodec::decode_mei);
    ClassDB::bind_method(D_METHOD("get_mei_index_stats"), &YzkCodec::get_mei_index_stats);
    ClassDB::bind_method(D_METHOD("decode_mei_i_frame", "input", "frame_index", "play_mode_flags"), &YzkCodec::decode_mei_i_frame, DEFVAL(0));
    ClassDB::bind_method(D_METHOD("decode_mei_p_frame", "input", "frame_index", "previous_rgba", "play_mode_flags"), &YzkCodec::decode_mei_p_frame, DEFVAL(0));
    ClassDB::bind_method(D_METHOD("decode_mei_b_frame", "input", "frame_index", "previous_rgba", "next_rgba", "play_mode_flags"), &YzkCodec::decode_mei_b_frame, DEFVAL(0));
    ClassDB::bind_method(D_METHOD("build_shading_levels", "rgba", "width", "height"), &YzkCodec::build_shading_levels);
}

Dictionary YzkCodec::get_mei_index_stats() const try {
    std::lock_guard<std::mutex> index_lock(mei_index_mutex_);
    Dictionary result;
    result["attempted"] = mei_index_.attempted;
    result["valid"] = mei_index_.valid;
    result["frame_count"] = static_cast<int64_t>(mei_index_.frames.size());
    result["input_size"] = mei_index_.source.size();
    result["build_count"] = static_cast<int64_t>(mei_index_.build_count);
    result["reuse_count"] = static_cast<int64_t>(mei_index_.reuse_count);
    result["validation_us"] = static_cast<int64_t>(mei_index_.validation_us);
    return result;
} catch (const std::exception &error) {
    return codec_failure(error.what());
} catch (...) {
    return codec_failure("Unknown native codec error.");
}

Array YzkCodec::build_shading_levels(const PackedByteArray &rgba, int64_t width, int64_t height) const try {
    Array staged;
    const auto sink = [](void *state, const uint8_t *data, size_t size) {
        static_cast<Array *>(state)->push_back(copy_packed_output(data, size));
        return true;
    };
    const auto status = codec::build_shading_levels(
        {rgba.ptr(), static_cast<size_t>(rgba.size())}, width, height, sink, &staged);
    return status ? staged : Array{};
} catch (...) {
    // This utility returns an empty array on failure by contract.
    return Array{};
}

Dictionary YzkCodec::encode_native_context(const PackedByteArray &input) const try {
    const auto encoded = codec::encode_native_context(bytes(input));
    if (!encoded) return codec_failure(encoded.status.message());
    const PackedByteArray output = copy_packed_output(encoded.value.data(), encoded.value.size());
    Dictionary result;
    result["ok"] = true;
    result["data"] = output;
    return result;
} catch (...) {
    return codec_failure("Native context ERISA-N encoding failed or input exceeds its bound.");
}

Dictionary YzkCodec::decode_native_context(const PackedByteArray &input, int64_t expected_size) const try {
    constexpr auto mode = codec::ErisanMode::native_context;
    const auto count = expected_size > 0 && static_cast<uint64_t>(expected_size) <= SIZE_MAX
        ? static_cast<size_t>(expected_size) : 0;
    const auto checked = codec::validate_erisan_buffers(bytes(input), count, mode);
    if (!checked) return codec_failure(checked.message());
    PackedByteArray output;
    const auto status = codec::decode_erisan_into(bytes(input),
        {allocate_packed_output(output, count), count}, mode);
    if (!status) return codec_failure(status.message());
    Dictionary result;
    result["ok"] = true;
    result["data"] = output;
    return result;
} catch (...) {
    return codec_failure("Native context ERISA-N decoding failed.");
}

Dictionary YzkCodec::decode_erisan(const PackedByteArray &input, int64_t expected_size) const try {
    constexpr auto mode = codec::ErisanMode::noa_archive;
    const auto count = expected_size > 0 && static_cast<uint64_t>(expected_size) <= SIZE_MAX
        ? static_cast<size_t>(expected_size) : 0;
    const auto checked = codec::validate_erisan_buffers(bytes(input), count, mode);
    if (!checked) {
        Dictionary result = codec_failure(checked.message());
        result["code"] = -1;
        return result;
    }
    PackedByteArray output;
    uint8_t *destination = allocate_packed_output(output, count);
    const int code = yzk_decode_erisan(input.ptr(), static_cast<size_t>(input.size()), destination, count);
    if (code != 0) {
        Dictionary result = codec_failure(code == -4
            ? "ERISAN stream ended before its declared output size."
            : "ERISAN decoding failed; inspect the returned error code.");
        result["code"] = code;
        return result;
    }
    Dictionary result;
    result["ok"] = true;
    result["data"] = output;
    return result;
} catch (const std::exception &error) {
    return codec_failure(error.what());
} catch (...) {
    return codec_failure("Unknown native codec error.");
}

Dictionary YzkCodec::decode_eri(const PackedByteArray &input) const try {
    PackedByteArray pixels;
    const auto decoded = codec::decode_eri(bytes(input), {allocate_sink, &pixels});
    if (!decoded) return codec_failure(decoded.status.message());
    Dictionary result;
    result["ok"] = true;
    result["width"] = static_cast<int64_t>(decoded.value.width);
    result["height"] = static_cast<int64_t>(decoded.value.height);
    result["data"] = pixels;
    return result;
} catch (const std::exception &error) {
    return codec_failure(error.what());
} catch (...) {
    return codec_failure("Unknown native ERI decoder error.");
}

Dictionary YzkCodec::decode_mio(const PackedByteArray &input) const try {
    PackedByteArray samples;
    const auto decoded = codec::decode_mio_into(bytes(input), {allocate_sink, &samples});
    if (!decoded) return codec_failure(decoded.status.message());
    Dictionary result;
    result["ok"] = true;
    result["channels"] = static_cast<int64_t>(decoded.value.channels);
    result["sample_rate"] = static_cast<int64_t>(decoded.value.sample_rate);
    result["bits_per_sample"] = static_cast<int64_t>(decoded.value.bits_per_sample);
    result["pcm_encoding"] = decoded.value.bits_per_sample == 8 ? "pcm_u8" : "pcm_s16le";
    result["data"] = samples;
    return result;
} catch (const std::exception &error) {
    return codec_failure(error.what());
} catch (...) {
    return codec_failure("Unknown native MIO decoder error.");
}

Dictionary YzkCodec::decode_mei(const PackedByteArray &input) const {
    try {
        std::lock_guard<std::mutex> index_lock(mei_index_mutex_);
        if (input.size() < 64 || static_cast<size_t>(input.size()) > kMaxCodecInputBytes)
            return codec_failure("MEI input size is outside the supported bounds.");
        std::string validation_error;
        if (!get_or_build_mei_index(input, validation_error))
            return codec_failure(validation_error);
        const MeiMovieIndex &index = mei_index_;
        const size_t width = index.width, height = index.height;
        const std::vector<MeiFrameRecord> &frame_records = index.frames;
        const uint32_t declared_frames = index.declared_frames;
        const uint32_t duration_ms = index.duration_ms;
        const uint32_t declared_samples = index.declared_samples;
        const uint32_t channels = index.channels;
        const uint32_t sample_rate = index.sample_rate;
        const uint32_t bits_per_sample = index.bits_per_sample;
        PackedByteArray samples;
        const auto audio_status = codec::detail::decode_mei_audio_preflighted(
            bytes(input), index, {allocate_sink, &samples});
        if (!audio_status) return codec_failure(audio_status.message());
        const MeiFrameRecord &first_frame = frame_records.front();
        const auto decoded_first = codec::decode_mei_first_frame(
            {input.ptr() + first_frame.offset, first_frame.payload_size}, width, height, first_frame);
        if (decoded_first.status.code == codec::ErrorCode::allocation_failure
            || decoded_first.status.code == codec::ErrorCode::internal_error)
            return codec_failure(decoded_first.status.message());
        const auto &first = decoded_first.value;
        const bool first_frame_entropy_decoded = first.entropy_decoded;
        const bool first_frame_decoded = static_cast<bool>(decoded_first);
        Dictionary result;
        result["ok"] = true;
        result["width"] = static_cast<int64_t>(width);
        result["height"] = static_cast<int64_t>(height);
        result["frame_count"] = static_cast<int64_t>(declared_frames);
        result["frame_record_count"] = static_cast<int64_t>(frame_records.size());
        Array frame_info;
        if (frame_info.resize(static_cast<int64_t>(frame_records.size())) != OK)
            return codec_failure("Cannot allocate MEI frame metadata.");
        for (size_t index = 0; index < frame_records.size(); ++index) {
            const MeiFrameRecord &frame = frame_records[index];
            Dictionary item;
            item["index"] = static_cast<int64_t>(index);
            item["record_type"] = frame.record_type.c_str();
            item["picture_type"] = String::utf8(&frame.picture_type, 1);
            item["payload_size"] = static_cast<int64_t>(frame.payload_size);
            item["eri_version"] = frame.eri_version;
            item["operation_flags"] = frame.operation_flags;
            item["encode_type"] = frame.encode_type;
            item["bit_count"] = frame.bit_count;
            frame_info[static_cast<int64_t>(index)] = item;
        }
        result["video_frame_info"] = frame_info;
        result["duration_ms"] = static_cast<int64_t>(duration_ms);
        result["video_has_alpha"] = index.video_has_alpha;
        result["sample_count_per_channel"] = static_cast<int64_t>(declared_samples);
        result["channels"] = static_cast<int64_t>(channels);
        result["sample_rate"] = static_cast<int64_t>(sample_rate);
        result["bits_per_sample"] = static_cast<int64_t>(bits_per_sample);
        result["has_audio"] = index.has_audio();
        result["pcm_encoding"] = !index.has_audio() ? "" : (bits_per_sample == 8 ? "pcm_u8" : "pcm_s16le");
        result["audio_data"] = samples;
        result["first_frame_entropy_decoded"] = first_frame_entropy_decoded;
        result["first_frame_decoded"] = first_frame_decoded;
        result["first_frame_coefficient_count"] = static_cast<int64_t>(first.coefficients.size());
        result["first_frame_min_luma"] = first.minimum_luma;
        result["first_frame_max_luma"] = first.maximum_luma;
        if (first_frame_entropy_decoded) {
            const PackedByteArray coefficient_bytes = copy_packed_output(first.coefficients.data(), first.coefficients.size());
            result["first_frame_coefficients"] = coefficient_bytes;
        }
        if (first_frame_decoded) {
            const PackedByteArray rgba = copy_packed_output(first.rgba.data(), first.rgba.size());
            result["first_frame_rgba"] = rgba;
            PackedByteArray reference_rgba;
            if (first.reference_rgba.empty()) {
                reference_rgba = rgba;
            } else {
                reference_rgba = copy_packed_output(first.reference_rgba.data(), first.reference_rgba.size());
            }
            result["first_frame_reference_rgba"] = reference_rgba;
        }
        result["video_frames_decoded"] = false;
        result["video_error"] = first_frame_decoded
            ? "First I-frame reconstructed; remaining I/P/B frames are pending."
            : String::utf8(decoded_first.status.message());
        return result;
    } catch (const std::exception &error) {
        return codec_failure(error.what());
    } catch (...) {
        return codec_failure("Unknown native MEI decoder error.");
    }
}

static Dictionary pack_mei_frame(const codec::Result<codec::DecodedMeiFrame> &decoded,
    int64_t frame_index, size_t width, size_t height) {
    if (!decoded) return codec_failure(decoded.status.message());
    const auto &frame = decoded.value;
    const PackedByteArray pixels = copy_packed_output(frame.rgba.data(), frame.rgba.size());
    const PackedByteArray reference_pixels = frame.reference_rgba.empty() ? pixels
        : copy_packed_output(frame.reference_rgba.data(), frame.reference_rgba.size());
    Dictionary result;
    result["ok"] = true;
    result["frame_index"] = frame_index;
    result["width"] = static_cast<int64_t>(width);
    result["height"] = static_cast<int64_t>(height);
    result["rgba"] = pixels;
    result["reference_rgba"] = reference_pixels;
    result["coefficient_count"] = static_cast<int64_t>(frame.coefficients.size());
    result["min_luma"] = frame.minimum_luma;
    result["max_luma"] = frame.maximum_luma;
    return result;
}

Dictionary YzkCodec::decode_mei_i_frame(const PackedByteArray &input, int64_t frame_index,
    int64_t play_mode_flags) const try {
    std::lock_guard<std::mutex> index_lock(mei_index_mutex_);
    if (input.size() < 64 || static_cast<size_t>(input.size()) > kMaxCodecInputBytes)
        return codec_failure("MEI input size is outside the supported bounds.");
    std::string validation_error;
    if (!get_or_build_mei_index(input, validation_error))
        return codec_failure(validation_error);
    const MeiMovieIndex &index = mei_index_;
    const size_t width = index.width, height = index.height;
    const std::vector<MeiFrameRecord> &frame_records = index.frames;
    if (codec::estimate_mei_frame_working_set(static_cast<size_t>(input.size()), index, 0, 0)
        > kMaxMeiWorkingSetBytes)
        return codec_failure("MEI frame estimated live working set would exceed the 256 MiB session budget.");
    if (frame_index < 0 || static_cast<uint64_t>(frame_index) >= frame_records.size())
        return codec_failure("MEI frame index is outside the stream.");
    const MeiFrameRecord &frame = frame_records[static_cast<size_t>(frame_index)];
    if (frame.picture_type != 'I' || frame.record_type != "ImageFrm")
        return codec_failure("Selected MEI frame is differential and needs reference frames.");
    return pack_mei_frame(codec::decode_mei_frame(
        {input.ptr() + frame.offset, frame.payload_size}, width, height, frame,
        {}, {}, static_cast<uint32_t>(play_mode_flags)), frame_index, width, height);
} catch (const std::exception &error) {
    return codec_failure(error.what());
} catch (...) {
    return codec_failure("Unknown native codec error.");
}

Dictionary YzkCodec::decode_mei_p_frame(const PackedByteArray &input, int64_t frame_index,
    const PackedByteArray &previous_rgba, int64_t play_mode_flags) const try {
    std::lock_guard<std::mutex> index_lock(mei_index_mutex_);
    if (input.size() < 64 || static_cast<size_t>(input.size()) > kMaxCodecInputBytes)
        return codec_failure("MEI input size is outside the supported bounds.");
    std::string validation_error;
    if (!get_or_build_mei_index(input, validation_error))
        return codec_failure(validation_error);
    const MeiMovieIndex &index = mei_index_;
    const size_t width = index.width, height = index.height;
    const std::vector<MeiFrameRecord> &frame_records = index.frames;
    if (codec::estimate_mei_frame_working_set(static_cast<size_t>(input.size()), index,
        static_cast<uint64_t>(previous_rgba.size()), 0) > kMaxMeiWorkingSetBytes)
        return codec_failure("MEI frame estimated live working set would exceed the 256 MiB session budget.");
    if (frame_index < 0 || static_cast<uint64_t>(frame_index) >= frame_records.size())
        return codec_failure("MEI frame index is outside the stream.");
    const MeiFrameRecord &frame = frame_records[static_cast<size_t>(frame_index)];
    if (frame.picture_type != 'P' || frame.record_type != "DiffeFrm")
        return codec_failure("Selected MEI frame is not a unidirectional P-frame.");
    if (width > SIZE_MAX / height / 4 || previous_rgba.size() != static_cast<int64_t>(width * height * 4))
        return codec_failure("Previous MEI reference frame has invalid dimensions.");
    return pack_mei_frame(codec::decode_mei_frame(
        {input.ptr() + frame.offset, frame.payload_size}, width, height, frame,
        bytes(previous_rgba), {}, static_cast<uint32_t>(play_mode_flags)), frame_index, width, height);
} catch (const std::exception &error) {
    return codec_failure(error.what());
} catch (...) {
    return codec_failure("Unknown native codec error.");
}

Dictionary YzkCodec::decode_mei_b_frame(const PackedByteArray &input, int64_t frame_index,
    const PackedByteArray &previous_rgba, const PackedByteArray &next_rgba,
    int64_t play_mode_flags) const try {
    std::lock_guard<std::mutex> index_lock(mei_index_mutex_);
    if (input.size() < 64 || static_cast<size_t>(input.size()) > kMaxCodecInputBytes)
        return codec_failure("MEI input size is outside the supported bounds.");
    std::string validation_error;
    if (!get_or_build_mei_index(input, validation_error))
        return codec_failure(validation_error);
    const MeiMovieIndex &index = mei_index_;
    const size_t width = index.width, height = index.height;
    const std::vector<MeiFrameRecord> &frame_records = index.frames;
    if (codec::estimate_mei_frame_working_set(static_cast<size_t>(input.size()), index,
        static_cast<uint64_t>(previous_rgba.size()), static_cast<uint64_t>(next_rgba.size()))
        > kMaxMeiWorkingSetBytes)
        return codec_failure("MEI frame estimated live working set would exceed the 256 MiB session budget.");
    if (frame_index < 0 || static_cast<uint64_t>(frame_index) >= frame_records.size())
        return codec_failure("MEI frame index is outside the stream.");
    const MeiFrameRecord &frame = frame_records[static_cast<size_t>(frame_index)];
    if (frame.picture_type != 'B' || frame.record_type != "DiffeFrm")
        return codec_failure("Selected MEI frame is not a bidirectional B-frame.");
    if (width > SIZE_MAX / height / 4
        || previous_rgba.size() != static_cast<int64_t>(width * height * 4)
        || next_rgba.size() != static_cast<int64_t>(width * height * 4))
        return codec_failure("MEI B-frame reference images have invalid dimensions.");
    return pack_mei_frame(codec::decode_mei_frame(
        {input.ptr() + frame.offset, frame.payload_size}, width, height, frame,
        bytes(previous_rgba), bytes(next_rgba), static_cast<uint32_t>(play_mode_flags)), frame_index, width, height);
} catch (const std::exception &error) {
    return codec_failure(error.what());
} catch (...) {
    return codec_failure("Unknown native codec error.");
}

static void yzk_codec_initialize(ModuleInitializationLevel level) {
    if (level == MODULE_INITIALIZATION_LEVEL_SCENE) {
        GDREGISTER_CLASS(YzkCodec);
    }
}

static void yzk_codec_deinitialize(ModuleInitializationLevel) {}

} // namespace godot

extern "C" {

YZK_EXPORT int yzk_codec_version() {
    return 100;
}

YZK_EXPORT GDExtensionBool GDE_EXPORT yzk_codec_init(
    GDExtensionInterfaceGetProcAddress get_proc_address,
    GDExtensionClassLibraryPtr library,
    GDExtensionInitialization *initialization) {
	godot::GDExtensionBinding::InitObject init_object(get_proc_address, library, initialization);
    init_object.register_initializer(godot::yzk_codec_initialize);
    init_object.register_terminator(godot::yzk_codec_deinitialize);
	init_object.set_minimum_library_initialization_level(godot::MODULE_INITIALIZATION_LEVEL_SCENE);
    return init_object.init();
}

YZK_EXPORT int yzk_decode_erisan(const uint8_t* in_data, size_t in_size, uint8_t* out_data, size_t out_size) {
    const auto status = codec::decode_erisan_into({in_data, in_size}, {out_data, out_size},
        codec::ErisanMode::noa_archive);
    using codec::ErrorCode;
    switch (status.code) {
        case ErrorCode::ok: return 0;
        case ErrorCode::invalid_input: return -1;
        case ErrorCode::checksum_mismatch: return -2;
        case ErrorCode::incomplete_stream: return -4;
        default: return -3;
    }
}

YZK_EXPORT void yzk_free(void* ptr) {
    std::free(ptr);
}

}
