# MEI PCM streaming boundary

The optional native reader owns an immutable encoded snapshot and uses the
existing preflight's SoundStm ranges. It decodes at most one chunk per pull,
prospectively budgets native scratch and two predictor states during a seek,
slices each chunk down to its declared PCM frames, and offers a borrowed
interleaved signed-16 block. Backpressure retains that block without
redecoding or advancing the sample cursor. Cancellation and failed pre-roll
discard a provisional context rather than replacing the active decoder.

Strict seeks replay from the stream start unless the caller explicitly chooses
already validated authored initializers. The original opening's 835 chunks
qualify under the current backend: all 835 selected exact in-block positions
match corrected aggregate PCM, with at most four earlier chunks needed. This
does not license using the initializer shortcut for other game, transform or
decoder profiles; use actual corpus qualification or conservative replay.

This does not replace the default Godot WAV playback path. The active
opt-in engine uses a bounded sample ring, a confirmed sample clock and
underflow accounting; physical device verification for pause, seek,
route changes and audio/display skew is still missing. The native
reservation is not a hard process or GPU limit. Android NDK checks are
distinct from Android frame pacing and sound delivered on a device.

## Optional engine preview

The experimental engine preview builds a primed Godot AudioStreamGenerator
ring before exposing its playback to the AudioStreamPlayer. The clock is
`first_sample + accepted_frames - ring_occupancy`, so explicit injected
underrun silence does not advance the real-sample cursor. [The pinned
Godot implementation](https://github.com/godotengine/godot/blob/4.7-stable/servers/audio/effects/audio_stream_generator.cpp#L145-L177)
advances its built-in elapsed counter even for underrun zeros; do not use it as
the media source clock. Ring consumption is still ahead of the physical audio
device by an engine/device-dependent amount.

Native code pulls at most one codec chunk per packet operation, sends bounded
PCM16 blocks to Godot, and does not invoke engine objects from the worker.
An epoch is ready only once the replacement ring is primed. Underflow is
reported separately from decode failure; seek and close invalidate stale work.
This path supports only mono/stereo PCM16. Existing MovieSprite defaults
remain FullClip/WAV, and keep the existing FileAccess path for packed or
virtual sources.

    godot --headless --path godot_port --script res://tests/mei_pcm_generator_smoke.gd
    godot --headless --path godot_port --script res://tests/mei_pcm_playback_preview_smoke.gd -- /path/to/opening.mei

The real witness asserts PCM bytes against the aggregate decoder before they
enter the engine ring. It checks consumed generator samples and dummy-mixer
timing, not speaker output or physical A/V sync.

An explicit combined A/V preview loads the original video once and starts the
PCM reader on the same native immutable snapshot; the opening does not
aggregate audio. Video groups and PCM retain separate worker lifetimes but
charge their working buffers against the shared codec reservation. A
superseding seek first primes both the selected picture and its PCM epoch,
then commits the display and sample origin together. Measured source-clock
versus displayed PTS is not physical audio/monitor skew.

    godot --headless --path godot_port --script res://tests/mei_av_playback_preview_smoke.gd -- /path/to/opening.mei
    godot --headless --path godot_port --script res://tests/mei_av_fullstream_preview_smoke.gd -- /path/to/opening.mei

## Authored AdvPlayer path (explicitly enabled only)

The normal AdvPlayer has integration, but
`entis/experimental/mei_stream_pcm16` defaults to false. With the option
explicitly enabled, the qualified engine path currently requires desktop
Linux, the matching native prepared-PCM extension, a loose native MEI
file, eligible mono/stereo PCM16, and forward one-shot playback from the
start. Android, PCK/virtual media and other unsupported cases continue
through the existing engine route; unsupported seeks and loops do not
silently use an unqualified streaming initializer.

During a background late seek on that streaming path, native work stages
the selected video picture and independent aggregate WAV. Audio remains
on the prior generator until both outputs are ready and the VM
continuation, scope and pending generation still match. On native
budget refusal or stale completion, the prior picture and audio
remain; a successful handoff seeks the replacement WAV to the selected
time. Some other loop/restart compatibility paths may synchronously
promote to WAV. Being present in the runtime is not the same as being
on by default or supporting every playback mode as a stream.

For the actual authored path, use the licensed read-only game directory,
not just a standalone opening path:

```sh
godot --headless --path godot_port --script res://tests/native_mei_advplayer_stream_smoke.gd -- "$GAME_ROOT"
godot --headless --path godot_port --script res://tests/native_mei_advplayer_stream_smoke.gd -- "$GAME_ROOT" --full
godot --headless --path godot_port --script res://tests/native_mei_advplayer_stream_smoke.gd -- "$GAME_ROOT" --full-wav
```

Those runs exercise source consumption and the authored VM path. The
stream timing field compares raw samples consumed by Godot's mixer
against the displayed picture timestamp; its WAV comparison uses
Godot's playback clock and reported output latency. They are diagnostics,
not directly interchangeable measures of physical A/V deviation. Keep
the default unchanged until measurable device-output, latency and
pause/route-change behavior has been verified.

### Exact E runtime checkpoint

Linux x86-64, pinned Godot 4.7, Dummy mixer, E tree
`501b168cf53ddf0f2e5d9a387b8a41605b787fe4`, real read-only opening:

- Short authored switching test: WAV open about 755 ms, streaming
  about 230 ms; first RGBA and authored flags unchanged. The native
  refusal and canceled replacement retained the prior timeline. The
  allowed late seek at frame 1600 switched atomically to a WAV with
  the independent original PCM hash. It took 1.58 s total in this
  run, with 41 μs dispatch and a worst observed 9.56 ms poll.
- Independent full authored sessions reached stored frame 2519. The
  opted-in path consumed all 5,556,600 stereo frames with no underrun
  and displayed 2,516 pictures (four allowed skips). The WAV run
  displayed 2,520 and held the complete 22,226,400-byte PCM clip.
  Raw mixer-vs-display P95 was 118 ms in the streaming run, as defined
  above. These single-run numbers depend on host load and timing and
  are not real output-device skew.
- A separate native PCM preview stress consumed and hashed the exact
  final 26,460 sample frames after superseding a seek, and reported/
  recovered from intentionally induced starvation. That preview uses
  the specifically qualified opening initializers; it does not imply
  the authored route can stream all seeks.

A future fully streaming seek should stage a separate target PCM context
and a primed target ring alongside the selected video frame. Use strict
bounded replay where no authored initializer is certified; a shortcut
requires its own exact reference evidence. Admit both old and staged rings,
decoder states and video buffers for the overlap, and retain the active
timeline on refusal, cancellation or a stale owner. Keep WAV as explicit
compatibility fallback for unavailable formats/platforms instead of
claiming the current aggregate handoff is a production streaming seek.
For promotion compare device-output capture against displayed timestamps,
including short startup, slow seek, induced starvation, suspend/resume and a
device route/rate change.
