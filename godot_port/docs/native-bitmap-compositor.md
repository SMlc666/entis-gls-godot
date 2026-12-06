# Native bitmap composition and script readback

The logical bitmap that CSX reads and the pixels eventually presented by Godot
are different products. `NativeBitmapCompositor` now owns bitmap composition;
it can run without a VM, window, Viewport or Control. It uses Godot's CPU Image
objects, not its SceneTree or GPU output.

- The Host maps its live, root-local sprite subtree to bitmap layers on demand,
  excluding detached or hidden descendants. The selected root's placement and
  opacity are applied once by the outer DrawImage, not baked in twice.
- Subtree readback and ordinary affine bitmap draws share the raster,
  transform and opacity rules. The pre-existing axis-aligned bilinear resize
  and transformed nearest-neighbor paths retain their own sampling semantics. Godot presentation and readback
  use the same native depth order, transparency units and packed RGB decoding.
- Readback reports explicit completion/failure and omitted text, movie or
  shader features. A work, surface, node or depth limit never hands back a
  partially painted bitmap. A supported-layer success does not imply pixel
  equivalence to the GPU renderer. The CSX-facing DrawImage return contract
  remains unchanged.
- Readback and DrawImage surfaces have a 16,384-pixel edge and
  8,388,608-pixel area limit. The destination, source crop and axis-aligned
  resize are bounded separately. Dimensions and coordinates are checked before
  narrowing. Rejected draws leave destination pixels and texture unchanged;
  entirely offscreen axis-aligned draws skip scratch and texture allocations.
- Readback work is capped at 16,777,216 examined layer pixels, 1,024 layers and
  depth 64. No proprietary resources are needed by the standalone regression.
- GPU background suppression is conservative: a group-masked subtree cannot
  prove whole-canvas coverage, and invalid canvases are never inverted. Late
  MeshWarp projection replaces the bitmap below text and child sprite layers.

## Verification

Run the regular asset-free allowlist for the standalone compositor, native
DrawImage contract, window projection and input regressions:

```bash
GODOT_BIN=/path/to/pinned-godot bash godot_port/tests/run_asset_free_ci_smoke.sh --extension-free
```

`godot_port/tests/run_tone_pixel_ci.sh` additionally checks production-rendered
pixels for nested mask holes and late MeshWarp layering with Godot 4.7 Mesa
llvmpipe. It does not establish Android or original-game visual equivalence.

Run the guarded UI matrix with your read-only original installation and native
codec for the authored `copyAdvScreen` sky-to-train transition. The test proves the
outgoing bitmap survives the transfer into the fade overlay; it is not a
direct sample of the Windows executable or a full desktop screenshot diff.

```bash
GODOT_BIN=/path/to/pinned-godot Y2K_RUN_PARENT=/path/to/isolated-test-parent \
  bash godot_port/tests/run_native_real_resource_smokes.sh --ui-matrix /path/to/readonly-game
```

## Original executable comparison

One controlled reference run executed the supplied 32-bit Windows game under
Wine 10.0 in a network-disabled QEMU guest. It started from a clean prefix and
used the original title and scene, not emulated script calls. An X11 client
offset of +13 pixels vertically was fixed from the observed window geometry.
In a 640×309 area above the dialogue (197,760 RGB pixels), both the old sky
readback and the incoming train bitmap match their respective original
screen endpoints **pixel for pixel**.

The original's scene snapshots include two intermediate states. Fitting the
new bitmap's contribution over the same area gives median weights 0.262 and
0.840. Their 10th–90th percentile spreads are under 0.009; 90th-percentile
absolute channel residual is under 1.09 out of 255. This distinguishes the
observed near-uniform cross-fade from an immediate cut or a spatial wipe for
this event. The runner's irregular roughly 0.3 s capture cadence is not
suitable for asserting original timing. Matching bitmaps and multiple
correct-opacity projected frames do not establish end-to-end frame parity,
font rendering, GPU effect parity, or other scene transitions.

In the same reference session, the original Voice Details dialog dims the
parent without changing its BGM speaker art to the disabled variant. Clicking
the parent speaker directly left both the nested dialog and the sampled
speaker region unchanged; Escape closed the nested dialog. These are spot
checks of this game's original screen, not a complete input-mapping audit.

### Same-depth sibling order

The reference executable (SHA-256
`dcfda53443f02fead45a1bee1ae6998e75c2f499cc046f76548dc85614bf4aaf`)
dispatches `AddSprite` via `0x48bf10` to generic attachment
(`0x4b62b0`). Its depth insertion (`0x4b7800`) advances past the
existing entry when new depth is greater **or equal**. The paint traversal
starts at the back of that list and decrements (`0x4b7246–0x4b7365`).
Thus for new same-depth attachments, earlier siblings paint over later
siblings, irrespective of texture, opacity, names or script scope.
The port uses signed descending depth and explicitly breaks ties by
descending source attachment index for both the HostWindow projection and
logical subtree readback; it leaves the source lists intact. This evidence
does not independently verify every detach/reattach or depth-change path.

## Numbered save capture

The original CSX numbered-save sequence enters `NormalSave → Save`. In the
traced script image it allocates an 800×600 destination at `0x2F285`,
calls `DrawImage` at `0x2F313` with its **live Window** as source, an
identity transform, no source rectangle, and no subtree flag, then passes
that bitmap to `SaveThumbnailImage` at `0x2F7A2`. This is distinct from
`AdvScreen::copyAdvScreen` used for outgoing transitions. At capture time
the original CSX had already set the Save modal's alpha to zero, while
the scene and dialogue roots remained available. The compositor should
follow that state, not special-case the Save menu by name.

The Windows executable's SaveThumbnailImage dispatch
(`0x455730 → 0x453A70`, image base used by the audit) takes the input
bitmap origin and full dimensions, scales to the requested thumbnail
extent, and emits a 32-bit bitmap. There is no independent zoom crop at
this stage. The port composes the Window's logical extents and authored
sprite transforms, excluding detached and transparent roots. This fixes
the missing Window source contract; it does not by itself prove font,
GPU-only effect, or resampling parity.

The JSON save adapter had a second, independent mismatch: the original
create-mode file writes its thumbnail before its object. Previously the
object stage generated a fresh thumbnail from the raw background and
committed that instead. One traced source is an 800×1200 background
positioned at y=-300 in an 800×600 window; scaling the raw texture changes
framing and removes every foreground layer. Mode 5 now stages the encoded
capture on the open HostFile and commits its digest with the save object.
Opening or closing a file clears any uncommitted capture. Failed writes
leave the previous record intact.

Window-only readback shapes authored text with the same font/style helpers
and rasterizes bounded CPU glyph masks. The regression tags an original
dialogue sprite with a distinctive color, clicks an original save slot,
then checks the actual committed thumbnail for the tagged glyph pixels.
The ordinary sprite-subtree capture path is unchanged. Platform glyph
rasterization and GPU-only effects still require pixel-level comparison.

## Authored group alpha-image composition

When an alpha-image node contains children, apply the mask after blending
the node's own content and its descendants in local coordinates. Use the
same rule for bounded Window/Sprite readback and the on-screen projection.
The [Godot canvas group contract](https://docs.godotengine.org/en/stable/classes/class_canvasgroup.html)
allows the existing CanvasItem to be grouped without reparenting the UI;
the shader reads the composited back buffer. The former leaf mask remains
only for leaf sprites so the root is not masked twice.

The real-resource group tests drive original ScenarioLoop in 00_A001
(left-to-right wipe) and 00_A003 (radial wipe), check the original mask
texture is bound to the group, sample cleared and retained pixels in a
mid-transition software raster, and verify retirement. The separate
`native_group_mask_pixel_smoke.gd` requires a graphics display and tests
the actual Godot framebuffer with translated/scaled grouped children.
A headless pass is not a framebuffer pass.
