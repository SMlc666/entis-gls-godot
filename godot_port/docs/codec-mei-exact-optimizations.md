# MEI exact-kernel candidate

On a fresh **native Linux x86-64** build where the compiler exposes SSE2,
the IDCT, rolling-row filter, and motion prediction/borrowed references
options default ON. All other targets (including Android, AArch64, cross-builds,
and toolchains without SSE2) keep the scalar defaults. This adds no thread
and does not enable xsimd. Existing CMake cache selections are kept.

Set `-DYZK_CODEC_EXPERIMENTAL_MEI_PREDICTION=OFF` to use scalar motion and
copied references. IDCT and filter opt-outs are independent:
`-DYZK_CODEC_EXPERIMENTAL_MEI_IDCT=OFF -DYZK_CODEC_EXPERIMENTAL_MEI_FILTER=OFF`.
No compiler-wide ISA flags are added. This scoped default does not change
other SDK profiles or qualify Android performance.

- `-DYZK_CODEC_EXPERIMENTAL_MEI_IDCT=ON`: perform exact DC-only inverse transform
  when every dequantized AC coefficient is zero. The IDCT programs use SSE2 on
  x86-64 and NEON on AArch64 when the compiler exposes the baseline ISA. Other
  targets use the exact sparse/scalar path, not a target-wide ISA flag.
- `-DYZK_CODEC_EXPERIMENTAL_MEI_FILTER=ON`: preserve each filter output byte
  using three reusable horizontal scanlines per frame rather than a full region
  surface per invocation. Keep reference sampling, filter dispatch, order,
  authored boundaries and display-vs-reference distinction unchanged.
- `-DYZK_CODEC_EXPERIMENTAL_MEI_PREDICTION=ON`: keep the original ceiling
  average order for horizontal half-pixel, vertical half-pixel and B-frame
  blending; vectorize only taps wholly inside a source row. Use synchronous
  immutable views for previous and next reference surfaces, avoiding one
  full image copy for P and two for B without changing ownership outside the call.


## Arithmetic properties

The 8×8 transform retains the asymmetric row/column shifts 14/16 and its
intermediate signed 16-bit saturation. For each matrix row, a compile-time
check verifies the absolute sum of each group of four weights is less than
65536. Products and each four-term subtotal therefore fit in signed 32 bits
for any signed 16-bit coefficient. The combined subtotal can exceed signed
32 bits and is never added directly. SIMD computes its floored right shift
using two arithmetic shifts and a carry from their low-bit remainders.
The final signed output saturates only after the exact shift. Pixel signedness
and clipping remain the adapter's existing behavior.

The legacy MEI profile takes the signed low 16 bits of inverse-quantization
before shifting, accumulates motion in wrapped signed bytes, rounds signed
chroma averages upward (vertical before horizontal), and doubles RGB
residuals only after color conversion and rounding. Scalar and accelerated
paths share those rules. Diagonal motion also keeps the two last bottom
taps of every eight-pixel group on the left; the top taps still go right,
even when the bottom row is edge-clamped to the top row.

The 4:2:1 movie filter uses nested upward-rounded byte averages. SSE2
`pavgb` and NEON `vrhaddq_u8` directly implement that rule; the separate
Godot sprite Shading filter is not changed. Borders and odd-width tails
remain scalar, with no loads beyond the source row. The in-place vertical
result reads only finalized horizontal rows held in the three-row scratch
ring.

## Tests and gates

From the repository root (a C++17 compiler is sufficient, no Godot required):

```sh
godot_port/tests/run_codec_mei_exact_math.sh test
godot_port/tests/run_codec_mei_exact_math.sh scalar
godot_port/tests/run_codec_mei_exact_math.sh sanitized
godot_port/tests/run_codec_mei_exact_math.sh bench
```

The exact tests compare to the independent division/remainder arithmetic
reference and full-horizontal two-pass scalar filter. Cases cover all 65,536
signed DCs, dense and irregular 8×8 blocks, intermediate horizontal output,
unaligned SIMD loads, narrow images, a range of byte tails, subregions,
edges, all RGBA channels and retained scratch over disjoint filter runs.
Standalone measured 82,448 8×8 transforms and 6,257 filter subregions on
Linux x86-64; default native, forced portable and ASan/UBSan runs passed.
The motion witness additionally exercised 65,472 valid pixel rows, across
four reference-selection modes, all half-pixel combinations, clipped origins
and unaligned output. All three kernels also cross-built and executed with
the NEON path in QEMU user-mode emulation for a Cortex-A53 target. These
emulated tests are not Android or physical ARM throughput evidence.

One standalone run measured a mixed-block median of 376.0 ns (scalar) vs
36.8 ns (native plus DC), and 800×600 rolling filter scratch was 9,600 bytes
against 1,920,000 bytes in the full-horizontal reference. Synthetic kernel
timings exclude parser, allocation outside the measured call, Godot, audio,
rendering and frame pacing; they cannot be extrapolated to game FPS.
Port-to-port MEI equivalence should additionally compare ordered display
RGBA, reference RGBA and PCM with identical private real inputs, including
flags 0, 0x0400, 0x0800 and 0x0C00. Run against the original SDK golden
corpus before changing defaults. Physical AArch64 and Android execution
are separate acceptance gates.

## Optional macroblock scheduling

`decode_mei_frame` accepts a host-provided synchronous `MeiTileExecutor`.
Default playback still passes no executor and starts no extra threads.
After serial entropy decode and cumulative motion vectors, each dispatched
row range owns its output rows and luma extrema. All ranges must finish
before the fixed-order luma reduction, reference publication, or either pass
of the loop filter begins. References are borrowed only for the synchronous
call and must remain immutable until it returns.

Build `codec_mei_tile_probe` with CMake `YZK_CODEC_CORE_TESTS=ON`. Run it
with an explicit licensed local MEI path, decimal flags, and optional frame
limit. It owns and joins one reusable auxiliary thread, compares serial vs
two-lane coefficient bytes, display/reference RGBA, and luma bounds, and
reports decoder-call medians. It is intentionally not an asset-free CTest.
Using a licensed real opening, the 160-frame prefix passed all four flag
combinations (640 two-lane frame calls including I/P/B). Medians were mixed
under shared Linux CPU load: 8.0→7.8 ms (default), 7.7→7.1 ms (filter
disabled), 8.4→8.8 ms (filter forced), and 9.1→7.8 ms (both flags). These
measurements do not justify enabling an extra worker for default playback.
Production scheduler integration should first prove that the additional lane
fits its single-session memory/thread budget and improves physical-device
frame pacing.


## Optional xsimd byte backend

`-DYZK_CODEC_MEI_XSIMD=ON` selects xsimd 13.2.0 instead of the intrinsic
implementations for the **byte** operations used by the rolling filter and
motion prediction. Enable the relevant filter and prediction options
separately. A clean default build does not fetch xsimd or change the existing
platform policies. CMake's `FETCHCONTENT_SOURCE_DIR_YZK_XSIMD` can point to
an already extracted, trusted copy of that exact pinned release for an
offline build; the caller must verify that copy against the CMake archive
pin before overriding the download.

Both paths use a fixed 128-bit group. In motion prediction this preserves
the original diagonal lower-neighbor pattern of eight pixels rather than
mistaking the pattern for arbitrary SIMD lanes. They share one loop and one
scalar edge/tail path. The byte backend rounds both averages upwards; a
single algebraically simplified four-tap average is not equivalent. SSE2
and AArch64 NEON are enabled only when the compiler already targets them;
the option does not add CPU flags or substitute an untested wider backend.

The signed IDCT still uses its existing widened/saturating exact kernels.
Changing the byte backend does not qualify an alternative IDCT, change the
selected motion prediction policy, or enable additional macroblock workers.


## Opt-in caller-owned adaptive tile scheduling

`media/mei_adaptive_tiles.h` supplies a reusable, opt-in scheduler for the
core's existing synchronous disjoint macroblock-row contract. The current
decode stays on its existing worker; a shared pool adds **at most one**
persistent helper across its callers. It accepts only frames with multiple
rows, a caller-selected macroblock threshold, a spare lane in the allocator's
whole decode budget, and an uncontended pool. A missed lease falls back to
the existing serial path, without allocating reconstruction scheduler state.
Do not launch a pool per movie. The caller must stop and join users of the
pool before destruction, and must budget other runnable media work as well.

Neither the game adapter nor Android enables a pool by default. The
positive worker-budget test includes tiny, odd-sized, and whole-frame-filtered
pictures, lease contention, and 64 repeated exact disjoint dispatches.
The licensed-stream probe compares serial and adaptive modes per frame and
reports separate median and p95 decoder times, excluding input and hashing;
it is not an end-to-end playback, power, or frame-pacing test.


## Linux x86-64 motion default evidence

The optional intrinsic and xsimd byte backends, with IDCT and rolling
filter enabled, both match the independent Windows legacy decoder on
2,519 display and reference RGB pairs for each of default, no-filter and
forced-filter playback. They also match all 23 original reference pairs
for the independently authored local-filter case. Against the scalar
port, all 2,520 active RGBA pairs and the 48-picture local-case prefix
for each tested flag are bit-exact. See the format audit for coverage
limits; this is not independent parity for every SDK profile.

In four order-alternating trials pinned to one shared-cloud logical CPU,
the exact native motion plus immutable views reduced summed decoder
time on the first 276 timed opening pictures: paired median speedup
1.22× at default (range 1.11–1.32×) and 1.10× with forced filtering
(range 0.96–1.16×). The p95 for default P pictures varied with load. The
xsimd implementation was not uniformly faster than the intrinsic
baseline, so it remains opt-in. These are not frame pacing or GPU results.
