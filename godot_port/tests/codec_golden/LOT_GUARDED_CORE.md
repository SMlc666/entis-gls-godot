# Explicit guarded LOT core candidate (not a Godot feature)

`YZK_CODEC_LOT_CORE_API` defaults to **OFF** and is incompatible with
`YZK_BUILD_GDEXTENSION`. It adds separate `lot::LotMovie` entry points
to the standalone native archive only. Regular `inspect_mei`, first
preview, image/audio seek and the Godot extension are unchanged. There
is no runtime vendor SDK dependency. The SDK is used only to author and
compare the private positive controls.

## Admitted scope and memory

- Snapshot cap 2 MiB. The indexed source is an owned, immutable copy;
  a caller cannot bind stale offsets to another media file. `decode`
  accepts an indexed picture and caller-supplied previous/next RGBA
  views, not caller-supplied offsets, flags or dimensions.
- RGB only, 4:1:1/4:4:4, top-down, width/height multiples of 16,
  landscape or square, max 256×256 (not a list of fixture dimensions).
  Lapped I anchor packets and ordinary DCT P/B delta packets are the
  qualified combination. The typed packet transform, picture order and
  lengths come from the validated snapshot. The input starts with I
  and cannot end on a B without its future reference.
- Either no soundtrack or lossless Huffman PCM16 mono 32 kHz with at most
  65,536 declared sample frames. The API delegates decoding to the
  existing bounded PCM path. Video-only input never calls the PCM
  destination allocator. The only audio witness is the 11,200-sample
  SDK control; no A/V timing or other soundtrack claims.
- `MemoryQuote` gives source/index/visible surface sizes and separate
  conservative parse, lapped I, DCT delta, and PCM live-set bounds.
  It accounts for one extra lapped macroblock on both dimensions, owned
  coefficients and operations, overlap state, constant decode scratch,
  staging RGB and display/reference/filter surfaces. There is no
  signed-plane trace in the runtime-shaped function. DCT uses the
  existing estimator with both predictors. The maximum admitted quote
  for **one operation** is 32 MiB. A reduced caller limit is checked
  before the parser and against the completed preflight quote. Other
  caller-held buffers, queued output, parallel calls and audio sink
  lifetimes require owner reservations. These are bounds, not RSS
  readings or a whole-player admission policy.
- The valid SDK portrait diagnostics remain excluded from this option.
  Ordinary DCT behavior for all shapes is unchanged. This does not
  claim LOT-coded deltas, odd edges, alpha, other entropy or local
  filter modes, interlacing, arbitrary released movie formats, or the
  original game program.

## Reproduce

Use the pins in [VIDEO_WITNESS.md](VIDEO_WITNESS.md). Build the test-only
witness and the guarded API together. Run the commands in
[LOT_MIXED_WITNESS.md](LOT_MIXED_WITNESS.md), with the additional
`--guarded-core` flag on both Python comparisons
(and `--diagnostic-portrait` on the visual comparison):

```sh
cmake -S ../../tools/codec -B "$LOT_BUILD" \
  -DYZK_BUILD_GDEXTENSION=OFF -DYZK_CODEC_LOT_REFERENCE=ON \
  -DYZK_CODEC_LOT_CORE_API=ON -DYZK_CODEC_CORE_TESTS=ON \
  -DAU_SOURCE_DIR="$ARC_UNPACKER_CHECKOUT"
cmake --build "$LOT_BUILD"
ctest --test-dir "$LOT_BUILD" --output-on-failure
```

The guarded call uses a smaller-than-quoted memory limit as a refusal
check on each ordinary SDK positive, then frees its input buffer after
a permitted snapshot open and compares the actual decode to the SDK.
The two RGB pure-DCT landscape controls continue to exercise the
ordinary codec, not the guarded API.

## Required before engine promotion

Use the same owned index with the actual background media open, first
picture, grouped presentation and seek workers. Verify every stored
target, including B frames adjacent to the second I, in all three
filter modes; compare each returned picture and the selected anchor
against the original SDK, not against another port call. Verify
superseded/cancelled generations and rejection under combined video,
PCM and finished queue reservations. For the soundtrack piece verify
PCM seek clocks and return provenance as well as decoded bytes. This
candidate has **not** run those paths or physical audio playback and
must not change the normal engine format admission flag.

## Standalone D worker witness

The optional `YZK_LOT_WORKER_TRANSPORT_DIR` target uses the exact
`MeiFrameSource`, `MeiWorker`, `DecodeWorker` and `MediaBudget` headers
from D commit `ed578e1ec9065c2822ef251656f83ab984d6cf72`, checked by SHA-256
when CMake enables the witness. Nothing from that tree is compiled into
Godot by this option. OpenSSL is a test-only dependency, for hashes, not
a codec dependency. The guarded LOT adapter in this witness is for the
test harness only: it exercises D's native neutral worker transport
without routing LOT through production Godot open or playback admission.

Rebuild the approved SDK positives in private storage if needed (the SDK
recipes and hashes linked above apply). The Python verifier only opens
the seven allowlisted fixture IDs (4, 5, 15, 16, 19, 20, 25) and pins
their sources before passing any to the codec. It never opens portrait
media. Reproduce, for example:

```sh
cmake -S godot_port/tools/codec -B "$LOT_WORKER_BUILD" \
  -DYZK_BUILD_GDEXTENSION=OFF -DYZK_CODEC_LOT_CORE_API=ON \
  -DYZK_LOT_WORKER_TRANSPORT_DIR="$PINNED_D/godot_port/tools/codec/media" \
  -DAU_SOURCE_DIR="$ARC_UNPACKER_CHECKOUT"
cmake --build "$LOT_WORKER_BUILD" --target codec_lot_worker_witness
python3 -B godot_port/tests/codec_golden/verify_lot_worker_witness.py \
  --candidate "$LOT_WORKER_BUILD/codec_lot_worker_witness" \
  --case "4=$SDK_LOT_411" --case "5=$SDK_LOT_444" \
  --case "15=$SDK_LOT_411_WIDE" --case "16=$SDK_LOT_444_WIDE" \
  --case "19=$SDK_LOT_411_SQUARE" --case "20=$SDK_LOT_444_SQUARE" \
  --case "25=$SDK_LOT_PCM16"
```

The independent matrix checks initial/grouped presentation, every exact
seek target and ready tail, the raw reference anchor and both predictors
actually passed to the B decoder, including either side of the second
I. Retired generations already hold real decoded pictures when canceled
or superseded. A finished video result and an active/ready PCM job remain
charged along with the retained source/index during an over-budget
request, and no output lease is left when the final owner is destroyed.
The isolated ledger's working-set quotes are not RSS or whole-engine
limits. The soundtrack replays an actual worker decode once and checks
10 sample-index slices of that completed result against independently
authored PCM, including chunk edges and EOF. It does not claim native
compressed audio seek/resume, a device clock, a Godot multimedia path,
or additional release-enabled formats. No test prints raw assets.
