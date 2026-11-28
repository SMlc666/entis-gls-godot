# Story save cross-process coverage audit (2026-11-30)

## Finding and evidence limits

The original `yosuga.csx` statically contains a normal-save path, but current evidence does **not** establish that a user action in an original Story session reaches it and writes a save, or that a distinct process restores that save. This is a coverage audit, not a runtime demonstration or official-runtime parity claim.

A read-only index/bytecode scan found these **static CSX facts only**: `AdvScreen::callLoadSave` at `0x19D34`; `NormalSave` at `0x2FBDD`; `LoadSaveWindow::loadsave` at `0x336DC`, with `NormalSave` calls at `0x338F6` and `0x339A2`; and `LoadSaveWindow::run` at `0x33A46`. Addresses identify bytecode functions/callsites; they do not establish runtime reachability or effects. The Story-window audit also limits the `ID_QSAVE` check to event enqueue/wake, not command consumption or a disk write (`godot_port/docs/story-window-tree-audit-2026-11-26.md:53-62`).

## What the current smoke proves

`godot_port/tests/title_saveload_smoke.gd:45-48` assigns a per-run save-directory override to one player. It opens the project modal with `_open_save_load_modal("save")` (`:151-153`) and directly calls `player.save_to_slot(3)` (`:180-185`); this is not proof of an original Story save-menu action. A direct VM `NormalSave`/`call_function_sync("NormalSave")` invocation would likewise be project/test-driven evidence, not original UI reachability. The smoke subsequently exercises load/continuation and native Title Continue/load (including `:437-479,481-500`) within that same player/process. It does not exit and launch a second process.

`godot_port/tests/test_support.gd:4-9` constructs `user://test_saves/<suite>_<pid>_<ticks>`; `title_saveload_smoke.gd:757-770` shuts down/frees the player and removes that test directory before quitting. Thus this test neither retains an artifact for a later invocation nor tests cold-start restoration. Its save/load success is project self-runtime integration evidence only.

## Project persistence and initialization

The project host defaults to `user://saves` and declares `SAVE_SCHEMA_VERSION := 7` (`godot_port/scripts/csx_host.gd:130-132`). `save_object_file()` serializes the graph into a JSON document tagged `__yzk_save_document__`, with `schema_version`, thumbnail filename/hash, and payload; it writes/validates the optional PNG before committing the save (`csx_host.gd:4487-4528`). `write_save_atomically()` uses a temporary file, flush/readback/JSON validation, backup, and rename (`csx_host.gd:4531-4597`). `_read_save_payload()` accepts tagged schema versions 1 through the current version and validates the decoded payload/graph (`csx_host.gd:4929-4952`). This is project-owned JSON format evidence, not native Cotopha save-format compatibility.

The host's save-directory override is applied in `AdvPlayer._start_engine()` before CSX loading and the `Initialize()` call (`godot_port/scripts/adv_player.gd:789-792,826-840`); default path is as above. Project notes describe normal saves as `Save%03d.dat` plus `Save%03d.png`, bookmark data in `sysObj.bookmark[id]`, and an updated `system.dat`; they also note `Initialize()` loads/initializes `system.dat` and `config.dat` (`godot_port/docs/csx-notes.md:15,33-34`). These are project documentation/source observations, not evidence of cross-process execution.

## Ownership/lifetime observations

The current slot UI loads thumbnail `Image`s and creates `ImageTexture`s while building slot info (`godot_port/scripts/adv_player.gd:4591-4627`). Slot repopulation removes cards and `queue_free()`s them (`:4630-4634`); the audit observed no persistent thumbnail cache in this save-slot flow. This is a bounded UI-card lifecycle observation, not a general leak claim. Same-process restore does not prove reconstruction or release of object/resource references after process teardown. A cross-process test should let each child shut down normally and should avoid retaining child-owned Godot resources in its coordinator.

## Missing gate and safe two-process contract

Still unproven: (1) the original Story UI save route is reachable from user action and commits expected files; and (2) a new process discovers and restores those files after startup/`Initialize()`. A safe future integration test should use a parent coordinator and two sequential Godot child invocations, with an explicitly fresh isolated HOME/XDG config/data/cache root, the same fixed persistent `user://test_saves/<run-token>` path, and the original game directory read-only:

1. Child 1 demonstrates an actual user input/event in the original Story save UI reaching its save action (do not substitute `_open_save_load_modal`, `save_to_slot`, or direct VM `NormalSave`); verify the expected `SaveNNN.dat`, thumbnail and `system.dat`/bookmark effects, perform normal shutdown, and exit without deleting the save directory.
2. Parent verifies child 1 exited successfully and artifacts remain.
3. Child 2 must be a distinct process (`pid_child2 != pid_child1`), start with the identical environment and save path, cold-start, select Title Continue, use the native `LoadSaveWindow` and confirmation, assert saved discriminators/state and story continuation, then exit.
4. Parent cleans the sandbox only after child 2 assertions. Record both child PIDs and assert they differ; compare before/after SHA-256 manifests for every original `.noa`, `.csx`, `.mei`, `.eri`, and `.mio`; do not direct output into the game install or normal user saves.

## Asset integrity and audit execution

The task-101 audit's earlier handoff reported 11 matching `.noa/.csx/.mei/.eri/.mio` entries and manifest SHA-256 `92397e5f375305e7699102f59ad8dfaab88cdd699e72873fbcdb1e4a7a8a780d`, but its later re-audit reported 12 hashes without retaining the per-file list/path. These counts are unreconciled; the current supplied game directory contains 11 files matching those suffixes. For reproducible adjacent evidence, `/tmp/yzk-story-save-report-assets-before.sha256` and `/tmp/yzk-story-save-contract-assets-after.sha256` each contain 11 entries, each manifest SHA-256 is `0ad8d77765cf7c40e5a861b9a5dc4d2dab16e9e22e344a6e038cd59e46b9ffce`, and `cmp` reports them byte-identical. This verifies resource immutability during the surrounding read-only/reporting work, not cross-process save behavior. The audit itself ran no game test and made no game/runtime/source/test edits; the separate reporting pass added this documentation file. No official runtime parity is claimed.
