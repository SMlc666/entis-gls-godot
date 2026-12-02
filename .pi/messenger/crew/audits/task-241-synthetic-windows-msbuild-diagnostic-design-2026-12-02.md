# Task 241 — Synthetic Windows MSBuild diagnostic capture design

**Date:** 2026-12-02
**Role/evidence class:** Read-only design audit. This artifact is the sole permitted write. No source/workflow edits, CI dispatch, local SDK/runtime, official archives/bytes, or game assets were accessed.

## Inspected material and evidence

- `.github/workflows/asset-free-runtime.yml`: `workflow_dispatch` currently selects `quick-guards`, `full-regression`, or `oracle-probe`; the `oracle-probe` job runs on `windows-2025` and invokes `oracle_sdk_source_build_probe.ps1`. The `result` job currently gates the three corresponding phases. The workflow has only `contents: read`, and checkout disables persisted credentials. This makes it a candidate host for a separately conditioned mode, but it has no compiler-capture mode today.
- `godot_port/tools/runtime_ci_scope.sh`: manual dispatch sets explicit booleans for `quick-guards`, `full-regression`, or `oracle-probe`; unsupported modes exit 2. Push/PR changed-file classification is handled in a separate branch. A future synthetic selection therefore needs its own output and job condition and should be recognized only for `workflow_dispatch`.
- `godot_port/tests/runtime_ci_scope_smoke.sh`: asserts the current manual modes and verifies unsupported modes fail closed, alongside PR/push cases. Any future scope selection should have corresponding synthetic-mode isolation cases; no test was run for this audit.
- `godot_port/tools/oracle_sdk_source_build_probe.ps1`: this is not a safe place to add the experiment. It initializes an Oracle source/build root and invokes Oracle acquisition and the existing `ESL_NEW.vcxproj` build. Its `Write-BuildDiagnostics` filters recognized error/warning/failure lines and caps emitted diagnostics at 40 lines/12 KiB, but its design is error-focused and not evidence that a complete CL invocation/RSP is exposed. It also has `Write-Status` output and a summary path, neither suitable for retaining command data/status under this design.
- `.pi/messenger/crew/tasks/task-238.progress.md`: prior contract review explains why process-start notifications plus later PID polling are unreliable: short-lived `cl.exe` exit, PID reuse, transient RSP deletion, and attribution/event-loss risks. It requires binding to the MSBuild instance, full untruncated command capture, bounded RSP capture, sanitization, and unavailable on loss, ambiguity, truncation, or unsafe RSP. It explicitly rejects changing the actual ESL_NEW build arguments or adding a second ESL_NEW build.

## Recommendation: isolated, opt-in feasibility mode

The lowest-risk first experiment is a separately selected **manual synthetic-only mode** (for example `compiler-diagnostics-probe`) in the existing Runtime CI workflow, with a distinct scope output, dedicated Windows-2025 job, and independent result condition. Keep default PR/push selection and current manual modes unchanged. The mode is accepted only for `workflow_dispatch`; push/PR selection must never select it implicitly.

Structure the synthetic job so its dependency path includes only scope selection and that job; it must not depend on or activate `oracle-probe`, `full-regression`, or the `oracle_sdk_source_build_probe.ps1` step. It skips all Oracle/archive acquisition and inventory. The synthetic job contains only checkout (or no checkout if its reviewed implementation needs no repository sources), synthetic-project creation, one synthetic compile/capture attempt, classification, cleanup and the status-only artifact upload. The result gate gains a distinct synthetic status input/condition; ordinary Runtime CI results remain governed by their existing selected phases. Synthetic `unavailable` is successful feasibility, not an ordinary regression failure. The mode cannot transition to Oracle acquisition or the existing ESL_NEW build. Do not change ESL_NEW target/arguments or add an ESL_NEW build.

## Minimal synthetic compile and observation

On `windows-2025`, create a fresh uniquely named directory under `$RUNNER_TEMP`, with no links/reparse points in the synthetic tree. Generate one minimal standalone MSBuild C++ project, one trivial source file, one `ClCompile` item and one object-file output. Run the exact installed MSBuild/CL task once against that project only; no SDK source, network, Oracle data, or game assets. Put a unique non-secret sentinel (for example a fresh random token with a fixed `SYNTH_SENTINEL_` prefix) in a benign synthetic compiler argument and, if feasible without changing capture semantics, a second expected marker in controlled synthetic RSP content. Record only whether the expected marker was observed, not its value. A command assembled from guessed properties, reconstructed flags, or a command-line echo is not evidence of the actual task invocation.

First test narrowly filtered MSBuild diagnostic output from the installed task. Capture filtering must occur while collecting, or the raw private capture must be hard-bounded to **256 KiB total** (combined diagnostic/log/output) and stop on overflow; do not retain a larger unrestricted stream even temporarily. Do not echo raw stdout/stderr or diagnostic records. Parse only recognized CL task invocation records. The experiment asks whether that exact installed MSBuild/CL task provides complete invocation evidence, not whether a plausible command can be built from fragments.

### Capture classification

- **Direct arguments only:** complete only if the entire untruncated argv is evidenced, the capture establishes that it is the full invocation (not start/end metadata or a reconstructed string), and it contains the expected synthetic sentinel. Any clipping, uncertain truncation, or incomplete form is unavailable.
- **One or more `@RSP` references:** complete only if every reference in the complete command material is resolved and every referenced file is captured/read within all caps. Validate each final handle path beneath the canonical fresh synthetic root, and scan contents for nested references. Missing, unreadable, out-of-root, oversized, truncated, or ambiguous references mean unavailable.
- **Both direct arguments and response files:** require complete direct argv and complete coverage of all referenced response files, including nested files; require consistent command/RSP coverage and sentinel evidence. Disagreement, missing references, or ambiguity means unavailable.
- **Nested or multiple response files:** recursively inspect every reference, including multiple references at any level, maintaining visited-file/cycle tracking. Every child must be covered within the file-count, depth, byte, and time limits below. Cycles, unresolved references, or any exceeded limit mean unavailable.
- **Neither form, unsupported task output, or other incomplete evidence:** report unavailable. Do not infer absence, synthesize arguments, or reconstruct a command.

A specific parser for the installed task's diagnostic format and its ability to prove full command completeness are **unverified assumptions**. If the format cannot safely establish coverage, stop as unavailable. Do not automatically switch to a more invasive capture mechanism.

## Mechanism comparison

- **Narrowly filtered MSBuild diagnostic logging — recommended first:** observes task output in its build context, can be filtered/bounded, and avoids process-event attribution. Whether this installed task writes a complete invocation or actual usable RSP path is unknown and must be tested.
- **CL task logs:** potentially narrower, but availability, completeness, format, and RSP handling are unverified. A task start/end event or RSP filename alone is insufficient; use only if it demonstrably provides full invocation evidence in the synthetic test.
- **Tlogs:** not reliable snapshots of the complete invocation and response-file contents; they cannot establish the required evidence.
- **Process tracing (WMI/Win32_ProcessStartTrace, PID polling, ETW):** not the recommended first path. Notifications do not guarantee durable argv/RSP snapshots; short process lifetime, PID reuse, parent attribution, event loss and transient response-file cleanup create races. A separate review would be needed for stable process identity/parent-chain binding, event-loss detection, hard event caps and safe response-file snapshotting. If filtered diagnostics fail, report unavailable; do not silently fall back to tracing.

## Hard bounds and termination

Use a single **120-second monotonic overall deadline**, starting before synthetic project generation. Each stage gets at most `min(stage cap, remaining overall time)`; no stage resets the deadline.

| Stage | Individual maximum |
|---|---:|
| Project/source generation | 10 seconds |
| MSBuild launch and collection | 60 seconds |
| Parsing/classification | 10 seconds |
| Response-file validation and reading | 10 seconds |
| Cleanup | 10 seconds |

Hard data/inspection caps (including during collection, not post-hoc truncation):

- Private diagnostic capture/log/output: **256 KiB total**. Filtering must happen during collection or retain no more than this bounded private file; no larger unrestricted stream may be retained.
- Direct command material: **64 KiB**; any truncation or inability to establish completeness is unavailable.
- Each response file: **64 KiB**; total response-file bytes: **256 KiB**.
- Response files: **8 maximum** total, nested included; nested-reference depth **4** (initial command references are depth 1).
- Capture/project/response files inspected: **16 maximum total**.
- Diagnostic and response-file lines inspected: **10,000 maximum total**.

On any stage cap breach, stop that work immediately, discard raw partial evidence (or retain it only privately until safe cleanup), classify unavailable, and do not continue to Oracle acquisition or any other build. The 120-second monotonic deadline is an **absolute envelope**, not a normal-work timer followed by grace: start the clock at `t=0` before project/source generation, and include generation, launch/collection, parsing/classification, RSP validation/reading, process-exit confirmation, collector shutdown, handle closure, and cleanup. Every stage is capped at the lesser of its individual maximum above and the remaining overall time. No wait, cleanup, or other action may continue after `t=120`.

Use this single schedule:

1. Run the four normal stages sequentially from `t=0`, each within its cap and remaining deadline. Their caps sum to 90 seconds; the five seconds between that sum and `t=95` are transition/overhead slack only, not extra stage time. Stop all normal capture/analysis no later than `t=95`. If a child is still live then, terminate its process tree immediately.
2. Confirm process-tree exit within at most 15 seconds of termination initiation, and never later than the absolute deadline (for the `t=95` cutoff this is through `t=110`). On any earlier timeout/cap breach, terminate immediately and confirm within `min(15 seconds, remaining overall time)`; do not wait for `t=95`. If exit is unconfirmed, or there is insufficient remaining time to confirm it safely, fail, do not delete files that may still be in use, do not upload any temporary, raw, or status artifact, and perform no action after `t=120`. Rely only on hosted-runner teardown for potentially live process state.
3. Once exit is confirmed, within the cleanup budget stop/join collectors, close handles, remove generated files, and verify the unique work root is absent. This entire shutdown-and-cleanup sequence is capped at `min(10 seconds, remaining overall time)`, not 10 seconds per operation; it must finish by `t=120`, with no post-deadline cleanup grace. If it cannot safely be completed within that bound or fails, fail and upload no status/raw/temp artifact.

The workflow's **5-minute job timeout** is only an outer hosted-runner kill, never an extension to the 120-second deadline. The existing Oracle source/build probe's process-tree waits are not precedent for this synthetic deadline: for example, `godot_port/tools/oracle_sdk_source_build_probe.ps1:582–590` implements a separate timeout-based wait, and `:661–669` includes a 30-second post-build termination wait. Those belong to a different probe and do not permit post-120 work here. Existing workflow context is `.github/workflows/asset-free-runtime.yml:8–15,167–195` (manual modes and current Windows Oracle job); current mode isolation/fail-closed behavior is `godot_port/tools/runtime_ci_scope.sh:23–35,81–88` and `godot_port/tests/runtime_ci_scope_smoke.sh:59–77`. These references were inspected as design context only; this task changes no workflow or source file.

After confirmed process exit, successful collector/handle shutdown, and successful cleanup, a bounded ordinary `unavailable` remains a successful feasibility outcome and may upload only the one-line sanitized status artifact described below with `retention-days: 1`. No raw output, temporary directory, or stdout/job-summary status may be uploaded or emitted. Exit-unconfirmed, insufficient-time, or cleanup-failure outcomes fail closed and upload no artifact.

## Windows response-file path safety

For every response file, reject every path component marked as a reparse point; do not follow symlinks, junctions, or other reparse points. Establish a canonical handle to the fresh synthetic root. Open each candidate response file **once** and retain that handle for validation and reading. Obtain the canonical final path through `GetFinalPathNameByHandle` (or a verified equivalent), establish that the resolved path is beneath the canonical root using path-aware, component-boundary containment (not a string-prefix-only check), and verify regular-file attributes and file size using the same open handle. Read at most the permitted bounded bytes through that same handle. Do not close and reopen between validation and read. Any reparse component, failed final-path resolution, containment uncertainty, non-regular file, size/read failure, or handle/attribute discrepancy makes capture unavailable. This avoids trusting attacker-changeable name lookups/TOCTOU checks; the synthetic tree is private, fresh and contains no user-provided paths, but the handle checks remain mandatory.

## Sanitization, status, retention, and cleanup

Keep raw diagnostics, command material and RSP contents only within the unique private `$RUNNER_TEMP` working directory. Do not emit command data, raw stdout/stderr, diagnostics, or synthetic status to normal stdout, workflow logs, or `$GITHUB_STEP_SUMMARY`. Before any retention, sanitize via a strict allowlist; remove/redact credentials, tokens, environment-derived values, personal paths, unrelated command arguments, control characters and arbitrary diagnostic text. Regex redaction alone is insufficient. If safe and complete sanitization cannot be assured, retain no command/RSP data and classify unavailable.

After confirmed process exit **and successful cleanup**, stage a tiny status file outside the deleted work root under a dedicated status-staging path in `$RUNNER_TEMP`. It may contain exactly two fields: `outcome` from the fixed enum `{complete-direct, complete-rsp, complete-both, unavailable}` and `reason` from a bounded fixed enum (for example `{captured, no-diagnostic, unsupported-format, incomplete, cap-exceeded, unsafe-path, sanitization-failed}`). No command text, path, count, sentinel value, free text, or raw excerpt. Upload only that file with `actions/upload-artifact@v4`, `retention-days: 1`; this explicit one-day maximum is the only status retention claim, conditional on upload success. Never upload the raw log, response files, temporary project directory, or any unrestricted output. Ordinary `unavailable` is a successful feasibility outcome and may upload the same fixed status. If process exit is unconfirmed or cleanup fails, fail the synthetic job and do not upload the temp directory, raw data, or status artifact; do not claim status retention. Artifact upload failure does not convert raw data into a fallback artifact.

On success, unavailable, failure, and timeout after confirmed exit, stop/join collectors, close handles, and remove the generated project/source/object, all logs, response files and all other capture outputs; verify the unique work root is absent within the cleanup cap. Remove any status staging file if upload does not succeed. A cleanup error is represented only as fixed `cleanup-failed` control flow (not an extra retained free-text reason), fails the job, and prevents status upload. Never delete files still potentially in use when process exit is unconfirmed.

## Nonfatal behavior, isolation, and evidence limits

Absent diagnostics, unsupported task output, incomplete/truncated capture, ambiguity, unsafe path/sanitization, or any ordinary limit breach yields a bounded **unavailable** result and a successful synthetic feasibility job, after confirmed exit and successful cleanup. Unconfirmed process exit and cleanup failure fail the synthetic job. The synthetic mode's result is distinct from ordinary regression and Oracle outcomes; its selection must not fail/change ordinary Runtime CI behavior and it can never continue into Oracle/archive acquisition or the existing ESL_NEW build.

Even a complete result proves only that the tested hosted Windows-2025 MSBuild/CL task exposed the tested synthetic invocation under this particular capture method. A captured command or RSP is not evidence of effective compiler include-search resolution, nor does it prove include resolution, successful compatibility, an ESL_NEW build, official-runtime parity, or physical-device behavior. No official runtime or original asset is involved. Those require separate evidence.

## Assumptions and limitations

This is a design audit, not a workflow change or executed feasibility result. Installed Windows-2025 MSBuild version, task diagnostic payload/format, complete-command visibility, RSP representation and lifetime, and filtering/capture implementation are unverified. The synthetic sentinels, path-safety implementation, and retention/upload behavior must be tested in a separately reviewed implementation. The bounds above are conservative design limits, not measured runner characteristics. If a requirement cannot be established within these bounds, the correct result is unavailable, not broader capture or a claim of compatibility.
