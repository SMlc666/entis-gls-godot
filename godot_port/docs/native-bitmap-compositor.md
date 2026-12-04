# Native bitmap composition and script readback

The logical bitmap that CSX reads and the pixels eventually presented by Godot
are different products. `NativeBitmapCompositor` now owns bitmap composition;
it can run without a VM, window, Viewport or Control. It uses Godot's CPU Image
objects, not its SceneTree or GPU output.

- The Host maps its live, root-local sprite subtree to bitmap layers on demand,
  excluding detached or hidden descendants. The selected root's placement and
  opacity are applied once by the outer DrawImage, not baked in twice.
- Subtree readback and ordinary affine bitmap draws share the raster,
  transform and opacity rules. The pre-existing integer copy and transformed
  bilinear paths retain their own semantics. Godot presentation and readback
  use the same native depth order, transparency units and packed RGB decoding.
- Readback reports explicit completion/failure and omitted text, movie or
  shader features. A work, surface, node or depth limit never hands back a
  partially painted bitmap. A supported-layer success does not imply pixel
  equivalence to the GPU renderer. The CSX-facing DrawImage return contract
  remains unchanged.
- Work remains bounded to 8,388,608 target pixels, 16,777,216 examined layer
  pixels, 1,024 layers and depth 64. No proprietary resources are needed by the
  compositor's standalone regression.

## Verification

Run the regular asset-free allowlist for the standalone compositor, native
DrawImage contract, window projection and input regressions:

```bash
GODOT_BIN=/path/to/pinned-godot bash godot_port/tests/run_asset_free_ci_smoke.sh --extension-free
```

Run the guarded UI matrix with your read-only original installation and native
codec for the authored `copyAdvScreen` sky-to-train transition. The test proves the
outgoing bitmap survives the transfer into the fade overlay; it is not a
direct sample of the Windows executable or a full desktop screenshot diff.

```bash
GODOT_BIN=/path/to/pinned-godot Y2K_RUN_PARENT=/path/to/isolated-test-parent \
  bash godot_port/tests/run_native_real_resource_smokes.sh --ui-matrix /path/to/readonly-game
```
