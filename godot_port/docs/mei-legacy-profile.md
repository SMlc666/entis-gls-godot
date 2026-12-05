# Legacy MEI reconstruction profile

The port reconstructs the legacy 8×8 DCT color profile using portable
integer math. It selects this profile from Entis `ImageInf` fields, not
from CPU features, render backend, filenames, or game-specific dimensions.
It accepts RGB (no authored alpha) with 24- or 32-bit storage and Entis's
4:1:1 sampling flag. The legacy 0x28 frame records declare Gamma in
`ImageInf` and use ERINA for the coded coefficients themselves. Other
declared image profiles are reported as unsupported instead of being
decoded with these operations.

The legacy XMM decoder wraps the dequantized product to a signed 16-bit
word before right shifting. Motion deltas accumulate in signed octets.
Chroma is upsampled as signed samples, RGB residual scaling follows color
conversion, and the 4:2:1 loop filter rounds upward. These are properties
of the reference output, not requirements for running machine instructions
of a particular architecture. The separate Godot shading effect is not
this video filter and does not change here.

The prediction reference remains separate from the displayed, potentially
filtered frame. A requested `NoLoopFilter` overrides `UseLoopFilter`, as
before. Qualification covers the original 800×600 top-down opening's legacy
profile, including I/P/B and automatic, disabled, and forced filter modes.
It does not establish alpha, other format or orientation variants, authored
local filter flags absent from the opening, or newer SDK compatibility.
The original playback cursor does not emit its last stored picture: the
2,519 reference playback pictures are distinct from the 2,520 stored and
locally decoded picture sections. A direct official decode proves the
terminal I-frame in no-loop mode, not its presentation in original playback.

The asset-free tests check each signed-word input combination and a
non-uniform valid P-frame predictor for filtering and reference preservation.
Private original media must not be checked into the repository.
