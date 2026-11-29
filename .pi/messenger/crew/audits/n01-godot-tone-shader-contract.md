# N01 — Godot tone-shader COLOR/modulation contract audit

**Audit date:** 2026-11-29
**Repository base inspected:** `528498b280ad2fa8a18fb206dd5d118ef2a52ce6`
**Scope:** read-only review of Godot 4.7 CanvasItem color semantics and project custom CanvasItem shader source. This report makes no EntisGLS behavior or parity claim.

## Scope and exclusions

This audit inspected the version-specific Godot 4.7 CanvasItem shader reference, the locally installed Godot version string, and project shader/source/test text. It did not inspect original game resources. No `.noa`, `.csx`, `.mei`, `.eri`, or `.mio` assets, EntisGLS SDK/Runtime/Harness/Oracle material, or official runtime was accessed or run. No source, test, CI, or game asset was modified. The only repository artifact from this task is this report.

## Evidence tiers

| Tier | Result |
|---|---|
| Godot 4.7 documentation/engine-contract evidence | **Performed:** official 4.7 CanvasItem shader reference and installed engine version (`4.7.stable.official.5b4e0cb0f`). No engine source inspection was needed. |
| Static project inspection | **Performed:** source search and exact-line inspection described below. |
| Synthetic runtime/pixel readback | **Not established in this audit.** Prior scratch probe reported a null viewport image under the headless dummy renderer; an xvfb GL-compatibility attempt crashed. Neither produced pixel samples. Consequently every number below is a calculated expectation, not a measured output. No official resource/runtime involved. |
| Official EntisGLS differential / physical-device evidence | **Not performed and explicitly out of scope.** |

## Verified Godot 4.7 CanvasItem contract

Version-specific reference: [Godot 4.7 — CanvasItem shader reference](https://docs.godotengine.org/en/4.7/tutorials/shaders/shader_reference/canvas_item_shader.html), sections **Fragment built-ins** and **Color and Custom Vertex Data** (`COLOR`). The built-in table calls fragment `COLOR` an `inout vec4`: color from the vertex primitive multiplied by the CanvasItem's `modulate` and `self_modulate`. The color section further specifies:

1. In `vertex()`, `COLOR` is primitive vertex color × this CanvasItem's `modulate` × this CanvasItem's `self_modulate`.
2. In `fragment()`, the incoming `COLOR` is that same value multiplied by default `TEXTURE` (if present).
3. `COLOR` is also the fragment output. A shader that assigns `COLOR = something` replaces that incoming value; a shader that multiplies by `COLOR` uses the incoming value as an operand.
4. The documented inherited color behavior means parent CanvasItem modulation contributes to descendant rendering. Alpha is the fourth component of each `vec4`, so these componentwise multiplications also multiply alpha.
5. To access vertex-stage `COLOR` without the default texture contribution, the reference explicitly advises copying it through a `varying` in `vertex()` and reading the varying in `fragment()`.

For a single sampled pixel and a simple CanvasItem ancestry, define `C = V ⊙ P ⊙ M ⊙ S`, where `V` is primitive vertex RGBA, `P` is accumulated parent modulation, `M` is the rendered CanvasItem's `modulate`, `S` its `self_modulate`, and `⊙` means componentwise RGBA multiplication. The fragment input is `I = T ⊙ C` for default texture sample `T`. A direct replacement `COLOR = F(T)` outputs `F(T)` and discards `C`; `COLOR = F(T) * COLOR` outputs `F(T) ⊙ I`. That latter expression retains modulation but also retains the default texture factor already present in fragment input. It therefore includes `T` twice when `F(T)` was itself computed from the raw sampled texture. The contract says how Godot supplies `COLOR`; it does not prescribe project-specific tone/mask operation order beyond the shader's explicit statements.

## Reproducible project shader inventory

Search scope/method: from repository root, search project GDScript and shader files for CanvasItem shader declarations and `COLOR` assignment/operators, e.g. `rg -n 'COLOR\\s*(=|\\*=|\\+=)|shader_type canvas_item|fragment\\(' godot_port --glob '*.gd' --glob '*.gdshader' --glob '*.tscn'`; then inspect full shader literal context with numbered lines. This search found two custom fragment shaders in project source; no separate `.gdshader` or scene-embedded custom fragment shader writes were found in that scope.

| Location and exact write | Classification | Contract consequence / confidence |
|---|---|---|
| `godot_port/scripts/adv_player.gd:2268`: `COLOR = c;` in `TONE_SHADER_CODE` fragment. Raw `TEXTURE` is sampled into `c` at 2225, tone/filter processing occurs at 2226–2261, mask updates `c.a` at 2262–2266. | **Direct replacement/overwrite** | Proven from source plus the Godot contract: the output is the transformed raw sample `c`, not incoming fragment `COLOR`; thus vertex tint, CanvasItem `modulate`/`self_modulate`, inherited parent modulation, and their alpha contribution are not preserved by this final assignment. The mask changes the sampled alpha before overwrite, but does not restore discarded canvas modulation. This is established shader behavior, not a claim of EntisGLS mismatch. |
| `godot_port/scripts/adv_player.gd:3452`: `COLOR = vec4(clamp(channels / 255.0, vec3(0.0), vec3(1.0)), output_alpha) * COLOR;` in the dynamic effect shader. `sampled = texture(TEXTURE, uv)` at 3415; output RGB is derived from `sampled` at 3434–3444; output alpha from `sampled.a` and optional mask at 3445–3450. | **Multiplication / explicit use of incoming `COLOR`** | Proven: it multiplies the transformed effect result by incoming fragment `COLOR`, so vertex color, own/parent modulation and alpha are retained as multiplicative factors. No basis to say this line loses modulation. Also proven from the Godot contract: incoming `COLOR` includes the default texture sample, while `sampled` is independently sampled from `TEXTURE`; consequently the expression multiplies an effect-transformed texture result by another texture×tint factor. This is a concrete code/dataflow observation; whether the extra texture factor is unintended or constitutes a product defect is **not established** without desired project behavior and pixel/regression evidence. No parity conclusion. |
| No other fragment `COLOR` write found in the stated project shader search. | — | Inventory completeness is bounded to the listed repository paths/globs and literal/custom shader construction found by that search. |

No vertex-stage assignment of `COLOR` was present in the two shader literals. (The Godot docs' recommendation to pass vertex `COLOR` with a varying is relevant to a prospective tone shader correction, not current code.)

## Deterministic synthetic fixture and calculated expectations

Use a synthetic 1×1 RGBA texture, one mesh primitive with a uniform vertex tint, and nested parent/child CanvasItems with the stated modulation colors. Disable filtering/antialiasing and use nearest sampling; compare a linear floating render target before display color conversion/blending. Synthetic values (normalized RGBA):

- `T = (0.8, 0.4, 0.2, 0.5)`
- `V = (0.5, 1.0, 0.25, 0.8)`
- parent `P = (0.5, 0.75, 1.0, 0.5)`
- child `M = (1.0, 0.5, 0.8, 0.5)`
- child `S = (0.5, 1.0, 0.5, 0.5)`

Before custom tone, Godot contract expectation is `I = T ⊙ V ⊙ P ⊙ M ⊙ S = (0.1, 0.15, 0.02, 0.05)`. Component calculations: red `.8*.5*.5*1*.5=.1`; green `.4*1*.75*.5*1=.15`; blue `.2*.25*1*.8*.5=.02`; alpha `.5*.8*.5*.5*.5=.05`.

For a simple deterministic tone operation on the sampled `T`, use `F(x) = (1-r, 1-g, 1-b, a)` (invert RGB; preserve alpha), so `F(T)=(.2,.6,.8,.5)`. Apply this tone to raw sampled `T` inside `fragment()` before final output. Predictions:

- Direct replacement `COLOR = F(T)`: `(.2,.6,.8,.5)`. All `V/P/M/S` factors absent.
- Intended preservation of tint/modulation without multiplying texture twice: capture vertex-stage `COLOR` in a `varying` and assign `COLOR = F(T) ⊙ captured_canvas_color`. With `captured_canvas_color=V⊙P⊙M⊙S`, expected `(.025,.225,.08,.05)`. The input fragment alpha is `.5*.8*.5*.5*.5=.05`, and the intended output alpha remains `.05`.
- Literal effect-shader pattern `COLOR = F(T) * COLOR`, using Godot fragment input `COLOR=I`: `(.02,.09,.016,.025)`. This retains all canvas factors but also multiplies by `T` again: `.2*.1=.02`, `.6*.15=.09`, `.8*.02=.016`, `.5*.05=.025` (literal extra-texture multiplication alpha).

These are formula-derived values from the Godot documented contract and stated synthetic operation, **not measured samples**. Blending/compositing may alter framebuffer output; the fixture must isolate the rendered pixel or account for blend state. For shader order, implement `F(T)` then apply captured tint; mask and fade below are additional explicitly defined alpha stages.

### Reproduction / runtime limitation

The reference is reproducible at the URL above; local engine reports `4.7.stable.official.5b4e0cb0f`. A prior synthetic-only `/tmp` scratch probe was attempted: headless dummy rendering returned a null viewport image (no readable pixels); xvfb with GL compatibility crashed. This audit has no scratch files/results to cite and no usable readback. Do not interpret scene launch/parameter checks as pixel evidence. A proper pixel test should run where a supported renderer yields a non-null viewport texture/image, preferably a float/linear target, and report actual sampled values separately from expected values.

## Concrete Godot/project-only pixel test designs

These are prospective regressions for deterministic project shader behavior; none asserts EntisGLS compatibility.

### A. Tone + vertex tint + parent/child modulation

- **Setup:** synthetic 1×1 texture `T` and the `V/P/M/S` values above; use the invert-RGB tone transform above. Render once with the current direct assignment, once with a test-only varying-preservation variant, and once with the literal effect multiplication pattern. Nearest filter, unlit CanvasItem, no blending against nontransparent background; read one RGBA pixel from a supported viewport.
- **Assertions:** expected current direct output `(0.2,.6,.8,.5)`; expected preserving variant `(.025,.225,.08,.05)`; literal `F(T)*COLOR` expected `(.02,.09,.016,.025)`, within target precision. This distinguishes dropped modulation from retained modulation and extra texture multiplication.
- **Unresolved:** actual target/render-target color-space conversion and blend configuration must be controlled; choose a linear test target and establish readback precision before interpreting values.

### B. Tone + Alpha Mask

- **Setup:** same synthetic texture/transform; synthetic mask texture with constant red values `0`, `1`, and `128/255`. For a meaningful and simple response in the project's exact formula at 2262–2266, configure `alpha_mask_ready=true`, `alpha_mask_range=1`, `alpha_mask_blend=128`. This gives `alpha_base=256 - (1*256+256)*128/256 = 0`; with mask red samples 0, 128/255 and 1, the factors are respectively 0, 128/255 (floor(0.5*1+0.5)=1? see note below), and 1. More exactly the middle is `floor((128/255*255)*1 + .5)=128`, so factor `128/255`. Thus mask factors are `0`, `128/255`, and `1`. Alternatively use a separate test mask stage explicitly defined as multiplication by sampled mask alpha to isolate ordering. Test fully transparent/opaque/intermediate source alpha separately (`T.a=0,1,.5`).
- **Assertions:** under the project's actual shader formula, compare alpha to `tone_alpha(T.a) * mask_factor`; with preservation variant additionally multiply by `V.a*P.a*M.a*S.a` (and any fade alpha). Verify mask executes after tone LUT alpha in source order (tone alpha update at 2249, mask at 2266), and RGB stays unchanged absent tone flag bit 2. Check 0 and 1 source alpha remain 0/scale respectively; intermediate alpha scales numerically. Avoid assuming hidden blending or external alpha-mask semantics.
- **Unresolved:** current tone shader's direct `COLOR=c` drops canvas alpha modulation even as its mask alters `c.a`; the intended integration/order must be decided and pixel-tested. Actual project mask parameter semantics may warrant tests around clamp/round boundaries.

### C. Tone with TileImage

- **Setup:** synthetic 2×1 texture with distinct opaque texels `T0=(.2,.4,.6,1)` and `T1=(.8,.3,.1,1)`, nearest sampling; set `sprite_tile_image=true`, repeat scale `(2,1)`, scroll `(0,0)`, and draw UVs across two repeats. Repeat with scroll offset `(0.25,0)` and sample immediately before/at/after the `fract` wrap boundary. Use an invert RGB tone transform or known channel LUT; repeat with nonwhite canvas tint and modulation.
- **Assertions:** source selection follows `fract(UV*repeat_scale+scroll_uv)` as code at 2223–2225; output for each selected texel equals tone(selected texel) for current direct shader, and tone(selected texel) × captured canvas color for a preservation variant. At boundaries, assert the selected texel and output agree with nearest-filter UV mapping; test in-range UV, wrap point, and scroll shift separately.
- **Unresolved:** GPU sampling convention at exact texel/boundary coordinates and filtering/texture repeat settings can affect boundary samples; avoid exact-edge ambiguity or define UV and sampler settings precisely. Current shader performs mask sampling from unmodified `UV` (2263), not `source_uv`; mask/tile alignment is a separate behavior to characterize, not infer.

### D. Transparency/fade

- **Setup:** synthetic opaque texture with tone transformation that leaves alpha unchanged. For CanvasItem `modulate.a` fade, render start/intermediate/end values 1, .5, 0 as child alpha; also test the project's native transparency conversion `1 - clamp(transparency/256,0,1)` in a separate parameterized case. Include a test shader that captures canvas tint and the current tone shader direct-output form.
- **Assertions:** preserving shader output alpha should be `tone_alpha(T.a) * V.a * P.a * M.a * S.a * fade`; for opaque source and unit other factors, values are 1,.5,0. Current direct tone assignment should output tone alpha only, independent of CanvasItem fade, demonstrating whether that contribution is replaced. Inspect/read pixel alpha with blending controlled; run all three fade states and assert monotonicity and exact midpoint.
- **Unresolved:** alpha blending/compositor output is not identical to fragment alpha unless the target is configured to expose fragment output; use transparent render target/readback or shader debug output. `transparency/256` parameter mapping and animation timing are project-side contracts and need separate parameter/timing tests.

## Limitations and bottom line

Static and Godot-reference evidence confirms that `adv_player.gd:2268` overwrites fragment input and therefore discards vertex/CanvasItem modulation, including alpha. `adv_player.gd:3452` explicitly multiplies by incoming `COLOR`; it preserves modulation but its separate raw texture sampling means texture is present in both operands. That observation is not, on its own, proof of an unintended rendering result. Pixel output remains unmeasured; formulas and test designs are not a substitute for a successful synthetic renderer/readback test. Godot's contract does not establish EntisGLS's expected behavior, nor does this audit claim compatibility or parity.

No original game assets or official EntisGLS material/runtime were accessed or used.
