// SPDX-License-Identifier: GPL-3.0-or-later
#include "still_audio.h"
#include "pcm_output.h"
#include "vendor/arc_memory.h"

#include "dec/entis/eri_image_decoder.h"
#include "dec/entis/mio_audio_decoder.h"
#include "io/file.h"
#include "logger.h"
#include "res/audio.h"
#include "res/image.h"

#include <new>

namespace yzk::codec {

Result<EriDecodeShape> decode_eri(ByteView input, AllocateOutput output) noexcept try {
    if (!output.call)
        return {{}, {ErrorCode::invalid_input, "ERI output destination is missing."}};
    const auto preflight = inspect_eri(input);
    if (!preflight) return {{}, preflight.status};
    au::io::File file("input.eri", vendor::copy_input(input));
    au::dec::entis::EriImageDecoder decoder;
    au::Logger logger;
    logger.mute();
    const au::res::Image image = decoder.decode(logger, file);
    const EriDecodeShape shape{image.width(), image.height()};
    if (shape.width != preflight.value.width || shape.height != preflight.value.height)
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
        || (audio.bits_per_sample != 8 && audio.bits_per_sample != 16
            && audio.bits_per_sample != 24 && audio.bits_per_sample != 32))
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
