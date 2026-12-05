# Native MEI background decoding

During a cooperative CSX OpenMovie, the VM suspends the member call after
evaluating its arguments. The result is pushed once, on the original
continuation, after a successful open (or confirmed failure). The native worker
reads the file, validates it, decodes the PCM and reconstructs the first picture.
The prepared encoded source stays in the native codec, avoiding a full packed
copy on the Godot thread. The existing Godot pool prepares one exclusive,
detached WAV resource before publication. [Godot 4.7's WAV data setter](https://github.com/godotengine/godot/blob/4.7-stable/scene/resources/audio_stream_wav.cpp#L487-L494)
takes the audio-driver lock; scene/audio-node operations stay on the main thread.
Explicit synchronous callers retain their contract.

Playback prepares one display-ordered reference group ahead, through the same
standalone scalar core as the synchronous path. Predictors and display pixels
remain distinct. Automatic rewinds supersede pending work by generation; a
completed rewind installs its picture, continuation frames and audio clock on
the SceneTree owner. A stale rewind is not publishable. Close clears rendered
and audio state immediately and cancels outstanding work; final teardown joins
the thread. Application pause freezes presentation and the owned audio stream,
and resume keeps the existing display position. The codec thread never calls
Godot APIs; only the separate detached WAV task above touches an engine resource.

The 256 MiB ceiling is a conservative codec reservation, not a hard cap on
process, renderer or device memory. It covers encoded source, working decode,
known retained video/PCM, and the packed transfer. While a canceled open is still
decoding a native audio unit, the next open waits for its reservation. The
synchronous compatibility path is retained for older extensions and unsupported
prefetch working sets. PCM is not streamed in this version, and device-level
A/V sync, physical Android pause/resume and GPU/process memory still require measurement.

Asset-free checks: run tests/run_native_media_worker_smoke.sh for standalone
threading and frame-order tests, and the native-codec allowlist for generated
valid async MEI input. With a licensed game copy, point the following at the
original opening.mei (no assets are copied into the repository):

    godot --headless --path godot_port --script res://tests/native_mei_background_open.gd -- /path/to/opening.mei
    godot --headless --path godot_port --script res://tests/native_mei_background_playback.gd -- /path/to/opening.mei
    godot --headless --path godot_port --script res://tests/native_mei_background_parity.gd -- /path/to/opening.mei

The parity script separately hashes displayed pixels, predictor pixels and PCM,
then compares B-frame seeks across filter-flag combinations. A/B against the
port is not a substitute for an independent original witness.
