# Process media reservation

The GDExtension has one 512 MiB admission ledger across its codec and movie
reader objects. The original 256 MiB per-MEI peak and 128 MiB PCM reader limits
remain separate. This does not enable streaming playback by default. A request
can still be refused when its estimate cannot fit while other owners are live.
This is not an OS memory limit or a guarantee of request fairness.

- **Source:** one encoded payload per admitted immutable snapshot. The prepared
  video index, seek worker and shared PCM reader borrow the same allocation.
  Two independently loaded copies are two charges, even if their bytes match.
- **PCM:** persistent streaming decoder/range/seek/transport allowances excluding
  the shared encoded source. WAV playback reserves two PCM payload sizes for the
  script byte array and an adapter/WAV backing copy (a conservative provision
  when the engine shares storage). The WAV resource retains the token, including
  during detached preparation and after seeking.
- **Frames:** owned packed initial pixels, coefficient payload and retained
  decoded RGBA/predictors. Draw/seek/queue holders pass around the same native
  token when they share a backing allocation. Scalar fallback and worker-backed
  playback both participate.
- **Scratch:** admitted peak envelopes (including in-flight native decoding and
  completion-to-engine overlap), native index tables and transient ERI/MIO work.
  An asynchronous open reserves the local MEI maximum before reading the
  source, then transfers only the retained source/index/PCM/frames out of
  that peak. This trades concurrency for a safe upper reservation on an input
  that has not been inspected yet.

The reservation travels with the worker request and completion until publish,
cancellation reap or destruction. Publication splits ownership without first
unlocking the budget. Process contention returns pending for async open, frame,
aggregate PCM and prepared reader admission. It does not switch to synchronous
decode. Native synchronous methods independently admit their own work or
return a budget error. Intrinsic format/limit checks can still use their
compatibility fallback, subject to the same admission.

YzkCodec.get_process_media_budget() reports limit_bytes, reserved_bytes,
high_water_bytes, refusals and four class totals: source_bytes, pcm_bytes,
frame_bytes, scratch_bytes. These are reservations estimated from validated
metadata (with whole-payload accounting where practical), not memory usage
measured at each vendor decoder operation.

## Scope not covered by the totals

GPU/driver textures, Godot AudioServer generator rings/playback/mixing buffers,
independent engine-side Image copies, Dictionary/Variant metadata,
object/allocator overhead and thread stacks are not counted. Neither are
external users who detach a packed value from its reservation token, decoded
ERI/MIO resources after the bridge returns, NOA/VM/scene/resource caches, the
pre-admission GDScript FileAccess read for packed/virtual movies, general RSS,
or clients calling standalone codec-core APIs without this bridge. ERI/MIO
transient scratch and output **during decoding** still compete for admission.
Do not infer device headroom or overall process memory use from these totals.

## Reproduce

Run CTest codec_media_budget_test for exact-fit/failed resize, move/share,
publication transfer and controlled in-flight cancellation. With Godot 4.7,
the native extension and a valid loose PCM16/I/P/B opening.mei, run:

    godot --headless --path godot_port --script res://tests/native_media_budget_smoke.gd -- /path/to/opening.mei

Optionally append a valid ERI and MIO path. The test uses each to establish
byte-identical output before and after two native opens fill the reservation
ledger, and verifies refusal under contention. It also checks source sharing
between playback/PCM, successful frame publication, and complete reclaim when
the final owner retires. The fixtures are read-only and not distributed.

For a qualified standalone DCT still, the loader reuses a single typed ERI
plan to select both the decode backend and the admission charge. The DCT
plan charges the original input, padded macroblock working set and packed
output before decoding; the lossless vendor keeps its separate padded
workspace estimate. Optionally pass an SDK-authored DCT ERI as the fourth
argument to the native budget smoke (after the lossless ERI and MIO). It is
only read, must be refused while two native opens hold the shared peak, and
must decode byte-identically once one of those workers releases its lease.
