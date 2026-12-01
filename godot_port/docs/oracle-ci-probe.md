# Oracle CI source/build feasibility probe

The sole Oracle acquisition entry point is the explicit manual `oracle-probe` choice in [`asset-free-runtime.yml`](../../.github/workflows/asset-free-runtime.yml). Pushes, pull requests, `quick-guards`, and `full-regression` do not acquire official source. The job runs on hosted `windows-2025` with read-only repository permission and no approval/environment gate, secrets, repository variables, cache, or artifact upload.

The job first runs `oracle_remote_zip_probe_smoke.py`, a loopback-only synthetic ZIP/HTTP suite. It then uses the fixed-URL range reader to selectively extract bounded source/build candidates into a unique runner-temporary directory, reports acquisition/discovery counts, and may attempt at most three candidate Visual Studio solutions/projects using installed MSBuild, with an eight-minute per-attempt timeout. Existing GLS3/ESL/include source prefixes and suffixes are unchanged. A separate metadata-only allowlist admits `.sln`, `.slnx`, `.vcxproj`, `.props`, `.targets`, `.filters`, `.rc`, and `.idl` only below `EntisGLS4.07.03/Makes/GLS4_VS2022/`; arbitrary source files below `Makes/` remain excluded. Temporary extracted source and build outputs are removed in a `finally` cleanup path, after a bounded wait confirms timed-out MSBuild processes and captured descendants have exited. After each bounded build attempt, the probe surfaces only matching MSBuild/compiler/linker error or warning records and build-failed summaries, sanitized and capped at 40 lines / 12 KiB; if none match, it reports that. Raw build logs remain temporary and are deleted with the root, along with extracted source. Cleanup failures are fatal and are not reported as successful removal. It does not print source contents, retain or transfer official source, inspect game assets, or launch any prebuilt SDK/runtime executable. MSBuild may execute project-defined build tasks only on the disposable hosted runner; the job has no secrets and uploads no outputs.

Run 46729995873's archive-wide central-directory inventory reported exactly four path-only VS project candidates: `EntisGLS4.07.03/Makes/GLS4_VS2022/GLS4_VS2022.sln`, `EntisGLS4.07.03/Makes/GLS4_VS2022/ESL_NEW/ESL_NEW.vcxproj`, `EntisGLS4.07.03/Makes/GLS3_VS2005/GLS3_VS2005.vcxproj`, and `EntisGLS4.07.03/Makes/GLS4_OpenGL/GLS4_OpenGL.vcxproj`. The last two are sibling project paths outside the narrow `EntisGLS4.07.03/Makes/GLS4_VS2022/` metadata extraction prefix; this inventory does not expand the extraction allowlist. The prior source-only extraction discovered none because `Makes/` is outside its source prefixes. After validation and pushing this revision, the parent-owned next step is to dispatch the existing manual `oracle-probe` workflow to gather bounded hosted Windows project-discovery and MSBuild diagnostics. The hosted probe retains its maximum of three build targets and eight-minute per-attempt timeout, and reports a path-only inventory. Those hosted diagnostics are evidence gathering, not proof of compatibility, runtime semantics, or parity, and do not establish that any candidate is a suitable runtime harness.

This experiment is **feasibility-only, not parity**. Source acquisition, project discovery, or a successful build establishes no runtime semantics or official differential result; no runnable official harness or scenario comparison is implied. Missing projects or MSBuild are reported as bounded diagnostic outcomes. Acquisition failure fails the probe. There are no hash-bootstrap, metadata, inventory, or human-approval prerequisites. The official runtime remains an oracle only and is never a product dependency.

Local validation uses synthetic fixtures only:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B godot_port/tests/oracle_remote_zip_probe_smoke.py
python3 -B godot_port/tests/oracle_ci_probe_guard.py
bash godot_port/tests/runtime_ci_scope_smoke.sh
```

Do not dispatch the official-source route from a developer machine. Parent maintainers drive and inspect CI runs. Original NOA/CSX/MEI/ERI/MIO assets remain read-only and are not part of this probe.

## 2026-12-01 — Hosted probe run 46733598571

Hosted workflow run `46733598571` used HEAD `af2147b7a068fc419e81263aa15c83f1cbe94615`. Acquisition extracted 638 archive members totaling 10,848,300 bytes; the range reader made 6 requests and received 4,364,628 bytes. Project discovery examined no more than 200 candidate files and found exactly one solution and three project files. The four paths reported in the raw job log were all under `EntisGLS4.07.03/Makes/GLS4_VS2022/`:

- `GLS4_VS2022.sln`
- `ESL_NEW/ESL_NEW.vcxproj`
- `GLS3_VS2005/GLS3_VS2005.vcxproj`
- `GLS4_OpenGL/GLS4_OpenGL.vcxproj`

All three bounded MSBuild attempts failed with `MSB4184` in `NormalizePath`. The diagnostic's second argument contained an embedded literal quote immediately after the `OutDir` value and before the following backslash, for example `...\build\out-1"\ESL_NEW.lib`; the same malformed form occurred with `out-2` and `out-3` (the latter with `GLS3.lib`). This argument-formatting failure happened before dependency resolution. It therefore provides no evidence of missing sibling projects or dependencies, and does not establish an SDK source-build blocker.

The workflow completed successfully in the sense that the bounded probe ran to completion; this does **not** mean any of the three MSBuild attempts succeeded. The job log reports cleanup of the temporary extracted source and build outputs. The independent Luna read-only inspection was performed under Crew task-210. Separately, the safe `OutDir` quoting correction is present in commit `cf36ee1`; Luna's inspection did not author that fix. The parent will dispatch one bounded manual Oracle probe as the next step. Keep the project allowlist unchanged unless that follow-up produces new diagnostics that justify a change.

This was feasibility-only: no official runtime executable was executed, and no API compatibility or runtime parity was established. The record contains no proprietary source content or game-asset content. Official runtime acquisition/execution remains CI-only, and original game assets remain read-only.
