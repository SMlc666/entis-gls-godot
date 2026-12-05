// SPDX-License-Identifier: GPL-3.0-or-later
#include "still_audio.h"
#include "mei_frame.h"
#include "pcm_output.h"
#include "vendor/arc_memory.h"

#include "dec/entis/eri_image_decoder.h"
#include "dec/entis/mio_audio_decoder.h"
#include "io/file.h"
#include "logger.h"
#include "res/audio.h"
#include "res/image.h"

#include <cstring>
#include <new>

namespace yzk::codec {

Result<EriDecodeShape> decode_eri(ByteView input, AllocateOutput output) noexcept {
    if (!output.call)
        return {{}, {ErrorCode::invalid_input, "ERI output destination is missing."}};
    const auto preflight = detail::inspect_eri_read_plan(input);
    if (!preflight) return {{}, preflight.status};
    return detail::decode_eri_preflighted(input, preflight.value, output);
}

Result<EriDecodeShape> detail::decode_eri_preflighted(ByteView input, const EriReadPlan &plan,
    AllocateOutput output) noexcept try {
    if (!output.call || !input.data || input.size == 0)
        return {{}, {ErrorCode::invalid_input, "Validated ERI input or output destination is missing."}};
    if (plan.dct_frame_size != 0) {
        if (plan.dct_frame_offset > input.size || plan.dct_frame_size > input.size - plan.dct_frame_offset)
            return {{}, {ErrorCode::invalid_input, "ERI DCT plan is outside its input."}};
        // The plan is tied to this immutable input. A still is an independent
        // intra image; it does not acquire a movie source or playback state.
        MeiFrameRecord frame;
        frame.payload_size = plan.dct_frame_size;
        frame.chroma = plan.chroma;
        const auto decoded = decode_mei_first_frame(
            {input.data + plan.dct_frame_offset, plan.dct_frame_size},
            plan.shape.width, plan.shape.height, frame);
        if (!decoded) return {{}, decoded.status};
        const auto bytes = plan.shape.width * plan.shape.height * 4;
        if (decoded.value.rgba.size() != bytes)
            return {{}, {ErrorCode::internal_error, "Decoded ERI DCT raster size differs from its preflight."}};
        auto *destination = output.call(output.state, bytes);
        if (!destination)
            return {{}, {ErrorCode::sink_rejected, "Cannot access codec output."}};
        std::memcpy(destination, decoded.value.rgba.data(), bytes);
        return {plan.shape, {}};
    }
    au::io::File file("input.eri", vendor::copy_input(input));
    au::dec::entis::EriImageDecoder decoder;
    au::Logger logger;
    logger.mute();
    const au::res::Image image = decoder.decode(logger, file);
    const EriDecodeShape shape{image.width(), image.height()};
    if (shape.width != plan.shape.width || shape.height != plan.shape.height)
        return {{}, {ErrorCode::invalid_input, "Decoded ERI dimensions are outside the supported bounds."}};
    auto *destination = output.call(output.state, shape.width * shape.height * 4);
    if (!destination)
        return {{}, {ErrorCode::sink_rejected, "Cannot access codec output."}};
    std::size_t offset = 0;
    for (const au::res::Pixel &pixel : image) {
        destination[offset++] = pixel.r;
        destination[offset++] = pixel.g;
        destination[offset++] = pixel.b;
        destination[offset++] = pixel.a;
    }
    return {shape, {}};
} catch (const std::bad_alloc &) {
    return {{}, {ErrorCode::allocation_failure, "Cannot allocate codec output."}};
} catch (const std::exception &error) {
    return {{}, {ErrorCode::internal_error, error.what()}};
} catch (...) {
    return {{}, {ErrorCode::internal_error, "Unknown native ERI decoder error."}};
}

Result<AudioFormat> decode_mio_into(ByteView input, AllocateOutput output) noexcept try {
    if (!output.call)
        return {{}, {ErrorCode::invalid_input, "MIO output destination is missing."}};
    const auto preflight = inspect_mio(input);
    if (!preflight) return {{}, preflight.status};
    au::io::File file("input.mio", vendor::copy_input(input));
    au::dec::entis::MioAudioDecoder decoder;
    au::Logger logger;
    logger.mute();
    const au::res::Audio audio = decoder.decode(logger, file);
    if (audio.samples.empty() || audio.samples.size() != preflight.value.decoded_audio_bytes
        || audio.channel_count == 0 || audio.channel_count > 8
        || audio.sample_rate < 8000 || audio.sample_rate > 384000
        || audio.bits_per_sample != preflight.value.pcm_bytes_per_sample * 8)
        return {{}, {ErrorCode::invalid_input, "Decoded MIO audio is outside the supported bounds."}};
    const auto written = detail::write_declared_pcm(
        {audio.samples.get<const std::uint8_t>(), audio.samples.size()}, preflight.value, output);
    if (!written) return {{}, written};
    return {{static_cast<std::uint32_t>(audio.channel_count),
        static_cast<std::uint32_t>(audio.sample_rate),
        static_cast<std::uint32_t>(audio.bits_per_sample)}, {}};
} catch (const std::bad_alloc &) {
    return {{}, {ErrorCode::allocation_failure, "Cannot allocate codec output."}};
} catch (const std::exception &error) {
    return {{}, {ErrorCode::internal_error, error.what()}};
} catch (...) {
    return {{}, {ErrorCode::internal_error, "Unknown native MIO decoder error."}};
}

Result<AudioFormat> decode_mio(ByteView input, ConsumeOutput output) noexcept try {
    if (!output.call)
        return {{}, {ErrorCode::invalid_input, "MIO output destination is missing."}};
    detail::StagedPcm staged;
    auto result = decode_mio_into(input, staged.destination());
    if (result && !staged.consume(output))
        return {{}, {ErrorCode::sink_rejected, "MIO output destination rejected the PCM data."}};
    return result;
} catch (const std::bad_alloc &) {
    return {{}, {ErrorCode::allocation_failure, "Cannot allocate codec output."}};
} catch (...) {
    return {{}, {ErrorCode::internal_error, "Unknown native MIO decoder error."}};
}

} // namespace yzk::codec
