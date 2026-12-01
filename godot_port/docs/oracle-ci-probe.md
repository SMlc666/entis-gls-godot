# Oracle CI source/build feasibility probe

The sole Oracle acquisition entry point is the explicit manual `oracle-probe` choice in [`asset-free-runtime.yml`](../../.github/workflows/asset-free-runtime.yml). Pushes, pull requests, `quick-guards`, and `full-regression` do not acquire official source. The job runs on hosted `windows-2025` with read-only repository permission and no approval/environment gate, secrets, repository variables, cache, or artifact upload.

The job first runs `oracle_remote_zip_probe_smoke.py`, a loopback-only synthetic ZIP/HTTP suite. It then uses the fixed-URL range reader to selectively extract bounded source/build candidates into a unique runner-temporary directory, reports acquisition/discovery counts, and may attempt at most three candidate Visual Studio solutions/projects using installed MSBuild, with an eight-minute per-attempt timeout. Temporary extracted source and build outputs are removed in a `finally` cleanup path, after a bounded wait confirms timed-out MSBuild processes and captured descendants have exited. After each bounded build attempt, the probe surfaces only matching MSBuild/compiler/linker error or warning records and build-failed summaries, sanitized and capped at 40 lines / 12 KiB; if none match, it reports that. Raw build logs remain temporary and are deleted with the root, along with extracted source. Cleanup failures are fatal and are not reported as successful removal. It does not print source contents, retain or transfer official source, inspect game assets, or launch any prebuilt SDK/runtime executable. MSBuild may execute project-defined build tasks only on the disposable hosted runner; the job has no secrets and uploads no outputs.

This experiment is **feasibility-only, not parity**. Source acquisition, project discovery, or a successful build establishes no runtime semantics or official differential result; no runnable official harness or scenario comparison is implied. Missing projects or MSBuild are reported as bounded diagnostic outcomes. Acquisition failure fails the probe. There are no hash-bootstrap, metadata, inventory, or human-approval prerequisites. The official runtime remains an oracle only and is never a product dependency.

Local validation uses synthetic fixtures only:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B godot_port/tests/oracle_remote_zip_probe_smoke.py
python3 -B godot_port/tests/oracle_ci_probe_guard.py
bash godot_port/tests/runtime_ci_scope_smoke.sh
```

Do not dispatch the official-source route from a developer machine. Parent maintainers drive and inspect CI runs. Original NOA/CSX/MEI/ERI/MIO assets remain read-only and are not part of this probe.
