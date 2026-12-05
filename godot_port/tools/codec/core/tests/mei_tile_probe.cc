// SPDX-License-Identifier: GPL-3.0-or-later
#include "container.h"
#include "mei_frame.h"

#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <mutex>
#include <string_view>
#include <thread>
#include <utility>
#include <vector>

namespace {

using namespace yzk::codec;
using Bytes = std::vector<uint8_t>;
using Clock = std::chrono::steady_clock;

// This probe owns exactly one auxiliary lane, reuses it across every frame,
// and joins it before destroying the scheduler. Production supplies its own
// executor; it does not acquire a thread from this test helper.
class TwoLane {
    std::mutex mutex_;
    std::condition_variable signal_;
    MeiTileExecutor::Task task_ = nullptr;
    void *input_ = nullptr;
    size_t first_ = 0;
    size_t end_ = 0;
    bool ready_ = false;
    bool stopping_ = false;
    size_t jobs_ = 0;
    std::thread thread_;

    void worker() noexcept {
        std::unique_lock lock(mutex_);
        for (;;) {
            signal_.wait(lock, [&] { return stopping_ || ready_; });
            if (stopping_)
                return;
            const auto task = task_;
            void *const input = input_;
            const size_t first = first_, end = end_;
            lock.unlock();
            task(input, first, end);
            lock.lock();
            ++jobs_;
            ready_ = false;
            signal_.notify_one();
        }
    }

    void run(size_t rows, MeiTileExecutor::Task task, void *input) noexcept {
        if (rows < 2) {
            task(input, 0, rows);
            return;
        }
        const size_t split = rows / 2;
        {
            std::lock_guard lock(mutex_);
            task_ = task;
            input_ = input;
            first_ = split;
            end_ = rows;
            ready_ = true;
        }
        signal_.notify_one();
        task(input, 0, split);
        std::unique_lock lock(mutex_);
        signal_.wait(lock, [&] { return !ready_; });
    }

public:
    TwoLane() : thread_([this] { worker(); }) {}
    ~TwoLane() {
        {
            std::lock_guard lock(mutex_);
            stopping_ = true;
        }
        signal_.notify_one();
        thread_.join();
    }
    size_t jobs() const { return jobs_; } // Called only on owner after run() synchronizes.
    MeiTileExecutor executor() {
        return {[](void *scheduler, size_t rows, MeiTileExecutor::Task task, void *input) noexcept {
            static_cast<TwoLane *>(scheduler)->run(rows, task, input);
        }, this};
    }
};

ByteView view(const Bytes &data) { return {data.data(), data.size()}; }
const Bytes &reference(const DecodedMeiFrame &frame) {
    return frame.reference_rgba.empty() ? frame.rgba : frame.reference_rgba;
}

bool same(const DecodedMeiFrame &a, const DecodedMeiFrame &b) {
    return a.entropy_decoded == b.entropy_decoded
        && a.coefficients == b.coefficients
        && a.rgba == b.rgba && a.reference_rgba == b.reference_rgba
        && a.minimum_luma == b.minimum_luma && a.maximum_luma == b.maximum_luma;
}

template <class Int>
bool parse(std::string_view arg, Int &value) {
    const auto parsed = std::from_chars(arg.data(), arg.data() + arg.size(), value);
    return parsed.ec == std::errc{} && parsed.ptr == arg.data() + arg.size();
}

int run(const char *path, uint32_t flags, size_t limit) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    const auto length = file.tellg();
    if (length <= 0 || length > 128 * 1024 * 1024)
        return 2;
    Bytes source(static_cast<size_t>(length));
    if (!file.seekg(0) || !file.read(reinterpret_cast<char *>(source.data()), length))
        return 2;
    const auto inspected = inspect_mei(view(source));
    if (!inspected) {
        std::cerr << inspected.status.message() << '\n';
        return 2;
    }
    const auto &movie = inspected.value;
    TwoLane worker;
    std::array<std::vector<double>, 2> timings;
    size_t decoded = 0;
    const auto decode = [&](size_t index, ByteView previous, ByteView next, DecodedMeiFrame &out) {
        const auto &record = movie.frames[index];
        const ByteView payload{source.data() + record.offset, record.payload_size};
        Result<DecodedMeiFrame> samples[2];
        for (size_t turn = 0; turn < 2; ++turn) {
            const size_t mode = (decoded + turn) % 2;
            const auto start = Clock::now();
            samples[mode] = decode_mei_frame(payload, movie.width, movie.height, record, previous, next,
                flags, mode ? worker.executor() : MeiTileExecutor{});
            const auto stop = Clock::now();
            if (!samples[mode]) {
                std::cerr << "Frame " << index << ": " << samples[mode].status.message() << '\n';
                return false;
            }
            if (decoded >= 8)
                timings[mode].push_back(std::chrono::duration<double, std::milli>(stop - start).count());
        }
        if (!same(samples[0].value, samples[1].value)) {
            std::cerr << "Parallel output differs at frame " << index << '\n';
            return false;
        }
        ++decoded;
        out = std::move(samples[0].value);
        return true;
    };
    DecodedMeiFrame anchor;
    if (movie.frames.empty() || movie.frames.front().picture_type != 'I' || !decode(0, {}, {}, anchor))
        return 1;
    const size_t end = limit == 0 ? movie.frames.size() : std::min(limit, movie.frames.size());
    for (size_t first = 1; first < end;) {
        size_t next = first;
        while (next < movie.frames.size() && movie.frames[next].picture_type == 'B')
            ++next;
        if (next == movie.frames.size())
            return 1;
        DecodedMeiFrame following;
        const ByteView previous = view(reference(anchor));
        if (!decode(next, movie.frames[next].picture_type == 'I' ? ByteView{} : previous, {}, following))
            return 1;
        for (size_t b = first; b < std::min(end, next); ++b) {
            DecodedMeiFrame discarded;
            if (!decode(b, previous, view(reference(following)), discarded))
                return 1;
        }
        first = next + 1;
        anchor = std::move(following);
    }
    if (movie.height > 16 && worker.jobs() != decoded)
        return 1;
    std::cout << "PASS MEI serial/2-lane exact: flags=" << flags << " decoded=" << decoded
        << " aux_jobs=" << worker.jobs();
    if (!timings[0].empty()) {
        std::cout << " median decoder ms [serial,two-lane]";
        for (auto &series : timings) {
            std::sort(series.begin(), series.end());
            std::cout << ' ' << series[series.size() / 2];
        }
    }
    std::cout << '\n';
    return 0;
}

} // namespace

int main(int argc, char **argv) {
    uint32_t flags = 0;
    size_t limit = 0;
    if (argc < 2 || argc > 4 || (argc > 2 && !parse(argv[2], flags))
        || (argc > 3 && !parse(argv[3], limit))) {
        std::cerr << "usage: codec_mei_tile_probe /explicit/licensed/input.mei [decimal-flags] [frame-limit]\n";
        return 2;
    }
    return run(argv[1], flags, limit);
}
