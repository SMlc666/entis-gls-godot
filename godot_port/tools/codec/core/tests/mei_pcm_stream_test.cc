// SPDX-License-Identifier: GPL-3.0-or-later
#include "entis_fixture.h"
#include "mei_pcm_stream.h"

#include <algorithm>
#include <iostream>
#include <stdexcept>

using namespace yzk::codec;

static void check(bool condition, const char *label) {
    if (!condition)
        throw std::runtime_error(label);
}

int main() try {
    auto source = std::make_shared<const ImmutableMeiSource>(test_fixture::make_mei(6));
    auto opened = MeiPcmStream::open(source, 4U * 1024U * 1024U);
    check(static_cast<bool>(opened), opened.status.message());
    check(opened.value->format().frames == 24 && opened.value->format().channels == 1 &&
          opened.value->format().sample_rate == 8000, "wrong declared PCM metadata");
    check(opened.value->accounted_bytes() > source->view().size, "working memory excluded");
    auto &stream = *opened.value;
    struct Expected {
        std::uint64_t first;
        std::uint64_t count;
        bool accept;
        unsigned calls = 0;
    } expected{0, 4, false};
    const auto verify = [](void *state, const MeiPcmBlock &block) {
        auto &expected = *static_cast<Expected *>(state);
        ++expected.calls;
        check(block.first_frame == expected.first && block.frame_count == expected.count, "wrong block range");
        check(block.interleaved_s16le.size == block.frame_count * 2, "wrong sample width");
        check(std::all_of(block.interleaved_s16le.data,
                          block.interleaved_s16le.data + block.interleaved_s16le.size,
                          [](auto b) { return b == 0; }), "generated stream must be silent");
        return expected.accept;
    };
    auto result = stream.pull({verify, &expected});
    check(result && result.value == PcmPull::back_pressure && stream.next_frame() == 0, "pressure advanced cursor");
    const auto stop = [](const void *) noexcept { return true; };
    result = stream.pull({verify, &expected}, {stop, nullptr});
    check(result && result.value == PcmPull::cancelled && expected.calls == 1, "cancel published pending block");
    expected.accept = true;
    result = stream.pull({verify, &expected});
    check(result && result.value == PcmPull::delivered && stream.next_frame() == 4, "stream did not retry same block");

    auto outside_budget = stream.seek(15, 1);
    check(!outside_budget && outside_budget.status.code == ErrorCode::exhausted && stream.next_frame() == 4,
          "pre-roll exhaustion changed cursor");
    unsigned checks = 0;
    // Count calls without throwing: cancel after at least one decoded chunk.
    const auto cancel_midway = [](const void *state) noexcept {
        auto &count = *const_cast<unsigned *>(static_cast<const unsigned *>(state));
        return ++count >= 3;
    };
    auto cancelled = stream.seek(15, 3, {cancel_midway, &checks});
    check(cancelled && cancelled.value == PcmSeek::cancelled && stream.next_frame() == 4,
          "transactional cancellation replaced the live decoder");
    auto seek = stream.seek(15, 0, {}, PcmWarmup::validated_initializers);
    check(seek && seek.value == PcmSeek::positioned && stream.next_frame() == 15, "exact restart failed");
    expected = {15, 1, true};
    result = stream.pull({verify, &expected});
    check(result && result.value == PcmPull::delivered && stream.next_frame() == 16,
          "mid-chunk seek range wrong");
    seek = stream.seek(24, 0);
    check(seek && seek.value == PcmSeek::positioned &&
          stream.pull({verify, &expected}).value == PcmPull::end, "declared end must not produce extra samples");
    seek = stream.seek(0, 0);
    check(seek && seek.value == PcmSeek::positioned && stream.next_frame() == 0, "rewind after EOF failed");
    std::cout << "PASS contiguous PCM, held block, bounded transactional seek and EOF\n";
} catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
}
