# Final engineering regression evidence audit — 2026-12-02

## Disposition

**BLOCK; no compatibility pass.** The evidence below is project-owned self-runtime unless explicitly labeled otherwise. No official-runtime differential has been demonstrated. The report consolidates existing tracked documentation and the independent Luna reviews; it does not freshly execute tests, access original assets, inspect raw run logs, or verify CI. The current code snapshot must not be confused with historical tested commits.

## Path-by-path evidence matrix

| Path | Existing test/runner evidence and what it establishes | Limits |
|---|---|---|
| Startup / title | `godot_port/tests/native_title_player_smoke.gd` executes real Title/Appreciation CSX on the project VM; `godot_port/tests/title_saveload_smoke.gd` drives Title Continue through LoadSaveWindow/Confirm and restores a project save. The baseline records Title/config and title-load details (baseline `:20–31`, `:76–95`). | Real script/resource use, but project VM and host only; not official Cotopha differential. No claim of complete startup, GUI, or official parity. |
| Story / input | `godot_port/tests/native_story_compositor_smoke.gd`, `native_story_selection_smoke.gd`, and `native_story_config_smoke.gd` reach real Story CSX paths, message/selection/config behavior; `godot_port/tests/run_native_real_resource_smokes.sh` stages and invokes the real-resource allowlist. | Story input is synthesized/injected (including logical pointer coordinates), not physical mouse/keyboard. Real CSX on project VM is not an official differential; no input timing or parity claim. |
| Host UI / sprites / animation | `godot_port/tests/native_adv_screen_sprite_smoke.gd` exercises real-resource HostSprite/compositor ownership and selected tone handoff; `godot_port/tests/native_form_page_smoke.gd` reads real NOA skin data but constructs synthetic HostSprite/form fixtures. `godot_port/tests/bustup_smoke.gd` checks explicit Bustup/animation and save continuation paths. | Selected ownership/parameter and synthetic fixture assertions, not full natural-scene/transition behavior or official pixel comparison. Explicit Bustup probes are not proof of natural-event attachment; no official visual parity. |
| Audio / video | `godot_port/tests/mei_playback_smoke.gd` and `godot_port/tests/mei_fullstream_smoke.gd` exercise project MEI decode/playback; the recorded full stream covers 2,520 frames from real resources. `godot_port/tests/native_video_fallback_shutdown_smoke.gd` tests terminal cleanup using a synthetic active OGV playback fixture. | MEI is project codec/player evidence, not SDK pixel/PCM/timing differential; Dummy audio does not establish hardware clock behavior. OGV shutdown fixture is synthetic, not real OGV decode or normal GUI close. No official parity. |
| Save / load | `godot_port/tests/save_storage_contract_smoke.gd`, `godot_port/tests/title_saveload_smoke.gd`, and `godot_port/tests/native_story_save_cross_process_smoke.gd`; runner `godot_port/tests/run_story_save_cross_process_smoke.sh` uses distinct child processes to exercise Story UI write and Title continuation restore. | Project-owned save representation and VM/Host. Injected mouse event, not physical input; not Cotopha native save-format or official runtime parity. |

Further path details and limitations are in `runtime-compatibility-baseline-2026-11-27.md:20–31,76–95,189`. In particular, the real-resource Story path is still executed by the project GDScript VM, and self-runtime success is evidence tier 1, not official comparison.

## Reproducibility and historical run evidence

Commands recorded in the baseline, from repository root (the real-resource runner requires a suitable game directory and stages it read-only):

```sh
godot_port/tests/run_asset_free_ci_smoke.sh --extension-free
GODOT_BIN=godot Y2K_KEEP_TEST_ARTIFACTS=1 godot_port/tests/run_native_real_resource_smokes.sh "$GAME_DIR"
godot_port/tests/run_story_save_cross_process_smoke.sh "$GAME_DIR"
```

The asset-free runner command is to be run in a temporary worktree that contains no game assets; the real-resource runners use isolated staging and guarded paths. The exact per-test invocation template is `godot --headless --audio-driver Dummy --path "$PROJECT_COPY" --script "res://tests/${name}_smoke.gd" -- "$GAME_COPY"` (`runtime-compatibility-baseline-2026-11-27.md:189`). These are historical reproduction instructions, not commands run for this report.

| Evidence | Recorded result | Scope / age |
|---|---|---|
| PR run [`46835611212`](https://github.com/SMlc666/entis-gls-godot/actions/runs/46835611212), HEAD `822122042761843ee5eddaebf93e494b52add6c6` | Quick safety guards and Full runtime regression passed. | Asset-free project-owned CI, historical. Not current HEAD and not official-runtime evidence. |
| Manual Oracle probe [`46835661945`](https://github.com/SMlc666/entis-gls-godot/actions/runs/46835661945), same tested HEAD | Bounded probe workflow completed; all three queried VS projects were static-library metadata; `ESL_NEW` build failed `C1083`. No official executable/runtime ran. | Probe workflow completion is not successful native build, runtime execution, or compatibility evidence. |
| Earlier real-resource runner, 2026-11-30 | The baseline records the then-fixed six-test `run_native_real_resource_smokes.sh` allowlist passing 6/6: Title, Story compositor, selection, config, AdvScreen sprite, and full-stream MEI (`runtime-compatibility-baseline-2026-11-27.md:191`). Tested HEAD and run ID are **unknown** in that entry. | Isolated, staged real resources on the project VM/Host; not official-runtime differential evidence. This is the earlier allowlist and does not include Bustup. |
| Later real-resource runner, 2026-11-30 | A later baseline entry records the expanded fixed seven-test allowlist passing 7/7, adding Bustup (`runtime-compatibility-baseline-2026-11-27.md:225,289–291`). Tested HEAD and run ID are **unknown** in those entries; do not infer them from later CI HEADs. | Distinct later allowlist/result, still project self-runtime only. |
| Cross-process save/restore, separate run | Separately, the baseline records `run_story_save_cross_process_smoke.sh` passing with distinct child processes and restored Story continuation (`runtime-compatibility-baseline-2026-11-27.md:191,293`; trajectory `:7,314–316`). HEAD and run ID are **unknown** in those entries. | This is a separate runner/run, not a seventh test in either 6/6 or 7/7 allowlist. It is project self-runtime, with injected rather than physical input and no official save-format/runtime parity. |

Baseline `:1,329–331` and trajectory `:13` describe the identified asset-free CI run and manual probe status. Real-resource command details are in baseline `:189`; historical six-test result is at `:191`, with later seven-test result at `:225,289–291`; the separate cross-process save record is at `:191,293` and trajectory `:7,314–316`. The real-resource entries do not give tested HEADs or CI run IDs; those values are unknown. These historical outcomes do not establish that the pre-report audit snapshot below was tested.

## Engineering gates

| Gate | Current evidence-based status |
|---|---|
| P0 | No confirmed open P0 in the reviewed evidence. This is not proof of correctness or absence of severe defects. |
| P1 candidates | **A01, A04, A06, A14, A15, A19 unresolved candidates, not proven official-contract defects.** The current evidence does not establish their official semantics/parity; see baseline `:230–255,329`. |
| P2 | Includes **A02/A18** lifecycle/resource-retention uncertainty and **A13** settings-route interop, alongside other scoped P2 items. Stable tested object/resource/node counts do not close memory attribution for A02/A18 (baseline `:203–211,331`). A13 settings-route interop is supported by the baseline's settings-route evidence (`:51,122`), but is not a proven conflict. |
| Overall | **BLOCK.** No compatibility pass and no official parity claim. |

## Asset integrity and test boundaries

The tracked source manifest is [`original-assets-readonly-manifest-2026-11-29.tsv`](original-assets-readonly-manifest-2026-11-29.tsv). Existing reports state that the two protected real-resource runners checked all 11 source files' content and metadata before/after; manifest/content-list SHA-256: `0ad8d77765cf7c40e5a861b9a5dc4d2dab16e9e22e344a6e038cd59e46b9ffce` (baseline `:140,187,291–293`; trajectory `:13`). The runner and guard paths are `godot_port/tests/run_native_real_resource_smokes.sh`, `godot_port/tests/run_story_save_cross_process_smoke.sh`, and `godot_port/tests/native_real_resource_runner_guard_smoke.sh`; the synthetic policy guard does not itself establish game behavior (baseline `:189,321`).

This report relies on those tracked reports and the Luna review summaries. **It did not freshly hash original assets, inspect original assets, or inspect raw run logs.** Historical guard/manifests are reported evidence, not a new verification by this writer. Original NOA/CSX/MEI/ERI/MIO assets remain strictly read-only.

## Lifecycle and memory evidence

The historical 100-session Story lifecycle report records stable Object/Resource/Node counts (1558/22/1) and cleared tested Host/VM references, but `MEMORY_STATIC` increased by **1,037,228 bytes**. There is no RSS/PSS/native/GPU attribution for that growth; stable object counts neither prove a leak nor establish leak-free behavior. A separate reported 100-session attempt was described as OOM but has no verifiable log/result/exit status and is not counted as a pass or proof of a leak. Normal application close, complete resource replacement/unload, cancellation and stale async completion remain unverified in the stated evidence. The synthetic OGV shutdown test proves only its explicit project cleanup fixture, not these broader paths (baseline `:203–211,331`; self-implementation dependency audit `godot_port/docs/self-implementation-dependency-audit-2026-11-29.md:15`). Do not rerun or reinterpret the unverified OOM attempt as evidence.

## Repository snapshot and limits

**Repository-state chronology (read-only Git metadata):** The pre-report audit snapshot `d4cf4aa2b639db54f91cdec7094b45ee5da5c84b` was recorded clean and equal to origin at review time. The first report commit `eab28eb7de24e45f2966270064e3d36f5ccb22c3` changed documentation only; at the start of the initial correction, Git metadata showed HEAD `eab28eb`, one commit ahead of `origin/compat/native-runtime-audit`, with no uncommitted changes. That is the state verified before that correction commit, not a claim that `eab28eb` remained HEAD afterward. The initial final read-only audit review snapshot was branch `compat/native-runtime-audit`, HEAD `eb313500e0b2c85ab4776c7f18ac40f2a70b34c4`, clean, and two commits ahead of origin HEAD `d4cf4aa2b639db54f91cdec7094b45ee5da5c84b`. **At the subsequent final-audit review checkout**, Git metadata showed branch `compat/native-runtime-audit`, HEAD `cb386d6ce93b1b2c92fac5abfad8ea0bdf76c698`, clean, three commits ahead of origin HEAD `d4cf4aa2b639db54f91cdec7094b45ee5da5c84b`; the intervening commits were documentation-only and were not runtime-tested. This report records the reviewed snapshot before this further documentation correction; it does not claim that its own correction commit is the reviewed HEAD. The older tested asset-free CI HEAD `822122042761843ee5eddaebf93e494b52add6c6` and manual-probe HEAD are not the pre-report snapshot; no historical real-resource tested HEAD is supplied. This report uses existing tracked documentation/review findings plus read-only Git metadata only; no tests, Godot/runtime, CI dispatch, official artifacts/source, raw logs, or original assets were accessed. The evidence does not demonstrate official-runtime acquisition/execution or differential behavior, and it cannot support a compatibility pass.
