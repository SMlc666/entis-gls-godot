# MEI native streaming PCM candidate

The shipping setting is unchanged. Enable `entis/experimental/mei_stream_pcm16`
in a local qualification project, or set `mei_stream_pcm16_enabled` on an
AdvPlayer before authored OpenMovie. The historical setting name now covers
unsigned PCM8 and signed PCM16, mono and stereo. It is currently qualified
only for the tested Linux builds and requires native transport ABI 1.
Disable the candidate flag to compare the old WAV baseline. **An opted-in
movie never changes to WAV**, including on failure, seek, replay or packed
open. The candidate is not approved as a default by these tests.

## Playback contract

- The codec consumes bounded PCM from the same immutable encoded source as
  video. PCM8 expands to signed mixer samples only in each bounded native
  packet. Transform padding contributes no media time. Audio failures are
  reported and stop the affected playback, not played as synthetic silence.
- Packed and resource-prefixed paths use the engine's FileAccess priority.
  A detached task reads the bounded encoded file; native code retains the
  input under its admission budget and copies it once into immutable worker
  storage. Native and engine owners retire independently without publishing
  data after cancellation. Encoded material is never uploaded by the tests.
- Authored OpenMovie, playback/rewind controls and late seeks keep the exact
  owner and command-scope continuation. Staged sample and picture output
  commit together. Further work is needed on platforms and synchronous
  contexts not covered by the cooperative VM path.
- Exact looping can append the next period to the *same running mixer ring*.
  A bounded image checkpoint retains only already-published source pixels,
  their decoded reference anchor and ordered pending pictures. A separate
  monotonic mixer cursor distinguishes issued samples from source wrap.
  Retain only one bounded successor. If the exact successor cannot be ready
  by the boundary, buffer the next exact PCM range without WAV; this is not
  an uninterrupted seam. The source can legitimately have a silent tail.
- Video-only media use elapsed picture time: no audio ring or fabricated
  audio output. The guarded LOT option supports only the format subset in
  its separate proof and remains off by default.

## Release evidence and limits

- The whole original Opening under NoSkip published 2,520 stored images,
  played 5,556,600 sample frames, and recorded no underrun in the software
  mixer. This does not measure real device A/V drift or power.
- At 44.1 kHz Godot software-mixer capture, an independently decoded SDK
  witness matched 260,416 consecutive stereo frames across two real
  Opening loops [1840,1900), on the same playback object with no underrun
  or buffered restart. That operating point does not establish all very
  short loops, sample-rate conversions, suspended-device timing, or Android.
- The independent SDK cases cover PCM8 and PCM16, each in mono and stereo,
  through complete playback, exact mid-packet offsets, final partial packet,
  and EOF. In guarded LOT, the audible clip's 11,200 samples and eight seeks
  matched the independent SDK, including via packed open.
- No physical Android result or blanket source parity is inferred from
  native ARM64 builds or the Linux mixer. Keep SDK binaries, original game
  files, and private fixture-derived waveforms out of Git.

## Reproducible routes

Use a matching built GDExtension and an isolated writable project when a
test needs to build a PCK or save fixture state. Keep originals read-only.

- `native_codec_smoke.gd`: generated positive PCM/short-raster cases, PCK
  overlay precedence, bounded native admission and EOF.
- `native_mei_advplayer_stream_smoke.gd -- ORIGINAL_DIR`: actual Title/Opening
  comparison, cancellation, packed mixer ownership. Add `--full --noskip`
  for complete stored-image publication and exact audio drain.
- `native_mei_pcm_transport_smoke.gd -- OPENING SDK_PCM`: original source in
  actual cooperative scope, loop, seek, replay. The forced real media control
  need not have been called by the original title.
- `native_mei_pcm_cyclic_smoke.gd -- OPENING SDK_PCM` at an engine mix rate of
  44,100 Hz: capture and compare the real samples across two loop seams.
- `native_lot_sdk_preview_smoke.gd -- SDK_CLIPS...`: all pinned guarded
  filter profiles and authored seeks. Use `--packed SDK_CLIP` for an audible
  PCK path. `native_lot_pcm_stream_smoke.gd` additionally checks complete
  decoded PCM, exact seeks, admission and retirement.
