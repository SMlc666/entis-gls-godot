# N01 — Tone shader modulation and pixel regression

## Change

`godot_port/scripts/adv_player.gd`'s `TONE_SHADER_CODE` now copies vertex-stage `COLOR` into a varying in `vertex()` and writes `tone(raw_texture) * canvas_color` in `fragment()`. This preserves vertex tint and the CanvasItem/self/ancestor modulation accumulated into vertex `COLOR`, including their alpha, without multiplying the default fragment `COLOR` (which already includes the raw texture) a second time. The distinct dynamic effect shader at `adv_player.gd`'s effect output still multiplies by fragment `COLOR`; task-127 established its texture duplication concern but not enough evidence to alter that output.

`godot_port/tests/tone_shader_pixel_smoke.gd` is a synthetic-only actual-readback regression. It obtains the production tone shader string from `AdvPlayerScript`, sets `blend_disabled` only in the fixture to observe fragment RGBA directly, renders synthetic Polygon2D pixels through a SubViewport, and checks base tone + vertex/parent/child modulation, alpha mask, TileImage texel selection/scroll and parent-alpha fade. It releases test-held texture/material/viewport references and queues the viewport for deletion on both pass and failure paths. No original assets or official EntisGLS material/runtime were accessed.

## Expected pixel formulas

The base fixture samples `T=(204,102,51,128)/255`, uses negative tone (invert RGB, preserve alpha), vertex color `V=(.5,1,.25,.8)`, parent `P=(.5,.75,1,.5)`, child modulate `M=(1,.5,.8,.5)`, and child self-modulate `S=(.5,1,.5,.5)`. The output alpha is `.502 * .8 * .5 * .5 * .5 ≈ .0502` (rounded formula `.05`); RGB is `(.2,.6,.8)`. Expected shader output is `(1-T.rgb,T.a) ⊙ V ⊙ P ⊙ M ⊙ S = (.2,.6,.8,.05)` (RGBA, normalized). Regression tolerance is 0.02 per channel to accommodate 8-bit render-target quantization. This recomputation corrects an arithmetic slip in task-127's report: `.5*.8*.5*.5*.5 = .05`, not `.025`.

For alpha-mask fixture red=128/255, range=1, blend=128, project shader formula gives mask factor 128/255; expected output is `(.2,.6,.8,.05*128/255)`.

For TileImage, a synthetic 2×1 texture contains the base texel and `T1=(64,128,192,255)/255`. At fixture UV x=.5 with repeat scale (2,1), scroll x=.125 selects texel 0; scroll x=.625 selects texel 1, away from a wrap/texel boundary. The latter expected output is `(.125*191/255, .375*127/255, .1*63/255, .1)`. A subsequent parent alpha reduction from .5 to .25 expects base tone alpha .025 (RGB unchanged with blending disabled).

These are formula-based expected values, not currently observed pixel samples. They assert the project's defined shader behavior and do not assert EntisGLS parity.

## Verification and limitation

- Godot version: `4.7.stable.official.5b4e0cb0f`.
- `GODOT_SILENCE_ROOT_WARNING=1 godot --headless --audio-driver Dummy --path godot_port --script res://tests/tone_shader_pixel_smoke.gd`: the script parsed and reached the readback step; Godot dummy renderer returned null from `SubViewport.get_texture().get_image()` (`texture_2d_get: Parameter "t" is null`). The test correctly reports pixel readback unavailable and exits nonzero. No RGBA sample was observed.
- `LIBGL_ALWAYS_SOFTWARE=1 xvfb-run -a godot --audio-driver Dummy --rendering-method gl_compatibility --path godot_port --script res://tests/tone_shader_pixel_smoke.gd`: Godot initialized Mesa llvmpipe OpenGL 4.5 and then crashed with signal 4 before test output. No sample was observed.

Therefore the pixel test is intentionally **not** added to the existing headless allowlist: doing so would break pinned CI without actual pixel evidence. The existing allowlist remains unchanged. A CI-capable follow-up is a dedicated pinned Godot 4.7 X11/Xvfb + Mesa software-OpenGL lane (or a managed GPU-backed runner), running this script without `--headless`, verifying stable viewport readback and actual measured/tolerance values, then adding it to the allowlist only after repeated successful runs. The present local Xvfb crash means that route is a proposal, not a verified workaround. The smoke does not weaken its assertions to parameter-only checks.

Evidence tier: project static code change + deterministic synthetic test fixture/formulas; headless execution verified the readback limitation; OpenGL/Xvfb execution attempted but crashed. No successful pixel-output evidence and no official runtime differential evidence are claimed.
