# Off-by-default MEI PCM16 streaming experiment

The ordinary MovieSprite player still uses its existing WAV path. The developer-only
ProjectSettings key `entis/experimental/mei_stream_pcm16` defaults to `false` and
is not set by the shipping project. Set the key to true in a development project
before instantiating AdvPlayer, or set that instance's
`mei_stream_pcm16_enabled` before its authored OpenMovie. This is a Linux
headless experiment and explicitly refuses other platforms, including Android,
even if the development setting is copied there.

Eligibility requires a recent codec extension and an ordinary absolute/user
storage file. All project-relative resource URIs remain in FileAccess, because
a mounted pack can shadow an otherwise-readable loose file of the same name.
The input must preflight as mono/stereo PCM16. Unsupported audio or failed
priming retries the same authored candidate as a WAV before trying another
file. Packed PCK and platform file paths still go through FileAccess. The opened
PCM16 reader and video decoder share one immutable encoded source. Audio
consumes declared samples per SoundStm (transform padding is not time). The
AudioStreamGenerator ring is primed before PlayMovie reports success, and underrun
zeros do not advance the experimental A/V source clock. Existing flags,
first-frame filter handling, NoSkip presentation limit, sprite/scene ownership
and declared-versus-stored image cursor semantics remain AdvPlayer's.

The generator currently handles one linear playback from the start. The private
preview's experimental arbitrary seek is not an AdvPlayer feature. In the actual
AdvPlayer route a late authored SeekFrame registers its existing scoped ticket,
pauses the old committed ring, asynchronously aggregates exact PCM16 from the same
immutable snapshot, uploads a detached WAV, decodes the target pictures, then
publishes audio and video together. A rejected reservation or canceled owner/scope
does not publish WAV or the stale image. Decoding/audio-data attachment are
off-thread; Godot's final packed PCM/texture and scene commit are on the main
thread. Loops, restart, explicit synchronous native API calls, and recovery from an
experimental stream fault use the existing WAV representation and may block in
the synchronous fallback. Physical latency attributable to the mixer/device,
actual Android playback, and uninterrupted every-frame display are not proven.

Validation commands (a native extension with this experiment is required):

- `--script res://tests/native_codec_smoke.gd` verifies a valid tiny 1ms-audio /
  120ms-video fixture hands off at audio EOF without hanging and presents 0, 1, 2;
  also verifies an otherwise identical PCK movie still opens as legacy WAV even
  with the dev gate enabled.
- `--script res://tests/native_mei_advplayer_stream_smoke.gd -- ORIGINAL_DIR`
  starts the real authored title and PlayMovie, tests both gate states, compares
  actual first pixels, tests pause/resume, scoped cancel, deliberately refused
  memory reservation and late seek without mutating the fixture.
- Optional `--noskip` deliberately adds the native NoSkip flag at the test
  invocation boundary; shipped authored flags are never changed. The runtime
  may fall behind to preserve sequential publication. That is different from
  the authored game's normal skip-allowed mode.
- Optional `--full` checks the real opening's natural presentation end and
  declared PCM consumption. Presentation runs report source-to-published-image
  timing, not screenshot parity or physical speaker latency.

An initial full-length standalone A/V preview decoded all 5,556,600 declared
44.1kHz samples, observed no pre-EOS ring underrun and matched the known PCM
oracle bytes. That preview's 1,730 sampled display transitions were not evidence
that all 2,520 stored images were presented; the real AdvPlayer route separately
counts published indexes. Store copyrighted fixtures outside Git.

Video-only streams use native deferred open and elapsed playback under both
gate states. There is no WAV, generator, synthetic sample count, or audio
clock. The optional `--script res://tests/native_mei_video_only_smoke.gd --
PATH_TO_VENDOR_GAMMA_MEI PATH_TO_ORIGINAL_RGB_JSON` runs a real vendor-written
7-picture Gamma clip, verifies all published RGB hashes, and observes
application suspend, scoped seek/rewind and natural end. Keep the clip and
reference pixels in a separate approved work directory, not in the sources.

### Scheduling from a bursty mixer cursor

The audio generator consumes source samples in engine-sized batches. Treating
the end of each batch as a simultaneous presentation deadline collapses
multiple frames into one even when all required pictures are already queued.
The experimental presentation clock smooths only **already confirmed**
source progress. It never grants additional samples on an underrun, app
pause, or canceled scope. The deliberately small synthetic control exercises
92.9ms mixer bursts at a 50ms picture cadence; the full authored control
remains necessary for real performance measurement. It is not a direct
physical speaker timestamp or a device recommendation.
