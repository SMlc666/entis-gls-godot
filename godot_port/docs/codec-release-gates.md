# Codec release gates: A–E

## What each result proves

| Lane | Positive evidence | Does not imply |
| --- | --- | --- |
| Public Runtime CI | Generated media, normal and instrumented Linux runtime checks, explicit native ARM64 scalar/Highway comparison | Private asset coverage or original-decoder compatibility |
| Private Golden | On the declared commit tree, ordered independent ERI and MEI display/reference hashes and the complete PCM hash; original sources unchanged | Future HEADs, missing cases, or phone playback |
| ASan/UBSan | Instrumented results for the media and paths actually listed; plain guards and bounded, valid-input regression corpus | Whole-program instrumentation, LSan, or automated malformed-media fuzzing |
| TSan | Actual instrumented worker and publication paths under the reported workload, with successful runtime startup | Any uninstrumented mixer, driver, extension, or whole-game guarantee |
| Android Bionic runner | Android-target static codec programs running on native ARM64 | An APK, Android framework integration, sound, frame pacing, or GPU performance |
| APK and device | A signed and verified package; separately, playback observations on an identified physical device | Treating package verification, emulator runs, or ELF alignment as device validation |

## Pin an exact private rerun

Record the remote PR head, tree ID, local revision, Godot/compiler/backend,
fixture/reference IDs and the coverage manifest. If the local and remote
commit IDs differ, verify the tree ID before reusing the same result. Don't
substitute a previously green commit for a new HEAD. Summarize absent cases as
missing, not skipped passes. Keep proprietary inputs and decoded output in the
approved private workspace; verify input hashes again before closing the run.
Report render/publication parity separately from neutral codec parity.

## Playback, pressure and supported formats

- `entis/experimental/mei_stream_pcm16` is off by default and applies to
  qualifying Linux development runs. Use WAV for unsupported platforms and
  modes as documented in [the streaming experiment](mei-streaming-experiment.md).
  Check pause, seek, fallback, cancellation and EOS before proposing a default.
- Measure process PSS independently from logical codec reservations and
  driver-reported GPU memory. Record cold, steady, peak and retired phases.
  Measure power on the named device when a suitable hardware counter exists;
  container CPU time is not power. State renderer, temperature or test setup
  constraints for any device comparison.
- Qualified opaque standalone DCT ERI stills are not proof of ERI reference-base
  support. The guarded LOT reference branch does not enable it in Godot.
  Require independent reference-picture, seek, cancellation, PCM timing and
  resource-ownership evidence for any future runtime admission.
