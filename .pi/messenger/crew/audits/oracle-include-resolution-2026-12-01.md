# Oracle include-resolution audit — 2026-12-01

## Scope and method

Read-only audit of GitHub Actions run [`46749062910`](https://github.com/SMlc666/entis-gls-godot/actions/runs/46749062910), Oracle source/build feasibility job [`143006962094`](https://github.com/SMlc666/entis-gls-godot/actions/runs/46749062910/job/143006962094), at HEAD `407d5ab8f271dcdd06c0864153e1019a8c3320b2`. Run/job metadata confirms that exact head and job conclusion `success`; the job's success means its bounded probe completed, not that the SDK targets built. The retrieved job log and current local probe/extractor source were inspected. No Oracle download, extraction, runtime access, or CI dispatch was performed locally/in this audit.

## Direct CI observations

The job log's acquisition record at `2026-12-01T21:28:45.7845060Z` reads:

```text
Acquisition: members=640 bytes=10871494 requests=7 received_bytes=5413204
```

Thus the reported selected/extracted archive member count is **640**, decompressed bytes **10,871,494**, HTTP range request count **7**, and bytes received **5,413,204**. Compared with the earlier run `46733598571` documented in `godot_port/docs/oracle-ci-probe.md:23` (638 members, 10,848,300 bytes, 6 requests, 4,364,628 received bytes), this is a difference of **+2 members, +23,194 decompressed bytes, +1 request, and +1,048,576 received bytes**. The log immediately following records the extraction root under the hosted runner temporary directory, `D:\a\_temp\oracle-source-probe-...\source\oracle-probe-...` (job-log lines 145–146; ephemeral token redacted here).

The same log reports exactly one archive-index path for each basename and prints these exact relative paths (lines 152–154):

- `EntisGLS4.07.03/EntisGLS3/erisalib/Include/eritypes.h`
- `EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc`

The build diagnostics report **C1083** for `eritypes.h` in the `ESL_NEW.vcxproj` build (lines 157–165), and **A1000** for `experi.inc` in the `GLS3_VS2005.vcxproj` build (lines 167–172). The MASM diagnostic includes the logged `ml.exe` command, invoking `/Ta..\..\..\EntisGLS3\GLS3\Source\wavemixer.asm` and showing no visible `/I` switch (line 168). The job's summary says three targets were attempted (solution plus two projects) and all three failed (line 173). Cleanup is explicitly logged: “extracted source and all build outputs removed” and “temporary summary removed” (lines 175–176). The raw downloaded/build data were therefore not retained by the probe after this run.

## What the current code establishes

`godot_port/tools/oracle_remote_zip_probe.py:40–43` contains an exact two-member allowlist for the paths above. Its `extract()` method reads the ZIP central directory through the bounded range adapter (`:388–394`), then selects only safe source-prefix/build-metadata members and those exact dependencies (`:395–403`). It constructs each destination from the normalized archive member path below a unique temporary extraction directory (`:379–384`, `:419–430`) and streams member bytes under configured caps (`:404–408`, `:429–440`). The returned member/byte/request/received-byte totals are generated from that extraction operation (`:441–443`). On extraction errors it attempts to remove the temporary root (`:444–447`).

The dependency-candidate scan (`oracle_remote_zip_probe.py:507–541`) reports bounded **path-only** matches for the two basenames from the ZIP index; it does not open arbitrary candidate payloads. In this run, both counts were one and both matching paths were reported. The archive index path and allowlist therefore corroborate that the named archive members were selected for extraction. The job log does not separately print a per-file post-extraction existence check, so direct confirmation of those two files at the resulting staged paths is not present in this run's output.

`godot_port/tools/oracle_sdk_source_build_probe.ps1:4–7` creates the probe root, source root, build root, and temporary summary beneath `RUNNER_TEMP`. It calls the Python helper with `--destination $sourceRoot` (`:117–125`), records bounded candidate-path lines (`:126–130`), and discovers at most 200 project candidates (`:133–142`). It invokes at most three targets with an eight-minute timeout each (`:157–184`), captures build output to files inside the temporary build root, and surfaces only recognized diagnostic records bounded to 40 lines/12 KiB (`:20–45`). The `finally` cleanup removes the root containing extracted source, build outputs, and raw logs, and removes the temporary summary after adding its bounded content to the GitHub step summary (`:190–214`). The log's cleanup lines confirm that removal succeeded for this run.

## Facts versus hypotheses / conclusion

**Verified:** this CI build attempt still encounters compiler include-resolution errors for the two named include basenames, after the exact archive paths were selected for staging. The compiler reports C1083 and MASM reports A1000. The logged MASM invocation has no visible `/I` argument. The project log contains neither evaluated C/C++ `AdditionalIncludeDirectories`/`IncludePath` values nor evaluated MASM include metadata, and it does not expose the full effective C/C++ compiler command line.

**Not established:** The CI output does not include post-extraction `Test-Path` checks, so the staged on-disk existence of each expected file was not independently reported. More importantly, archive selection/extraction and a basename's resolution by a compiler are distinct facts. These errors establish that **compiler include resolution still fails in these builds**; they do **not** establish that either file is absent, nor that the SDK is broken. The log does not prove which project working directory MSBuild/CL/MASM used for resolving each relative include, what all effective include search paths were, whether imported property sheets altered them, or exactly how MASM item metadata was evaluated. A missing include-directory entry is a plausible explanation, but remains a hypothesis pending effective-path evidence.

## Smallest useful follow-up (CI-only; not performed)

For one bounded repeat of only the `ESL_NEW` and `GLS3_VS2005` project diagnostics on the hosted CI runner, add a narrowly scoped diagnostic **before the existing cleanup**:

1. Resolve the Python helper's unique extraction root explicitly (its `extraction_root=` output, an `oracle-probe-*` child beneath PowerShell `$sourceRoot`) and resolve candidate project paths against it. For each of the two members above, emit only its fixed relative path and a Boolean existence result from `Test-Path -LiteralPath (Join-Path $extractionRoot '<exact relative path>')`; do not enumerate containing directories.
2. For only the two selected `.vcxproj` files, emit a small capped and sanitized inventory of relevant `IncludePath` and `AdditionalIncludeDirectories` project metadata, and the MASM include-path metadata (for example, `MASM`/`MASM_*` properties or item-definition metadata). Prefer evaluated MSBuild property values for the requested configuration/platform where safely obtainable; otherwise label project-file metadata as unevaluated. Do not dump project XML wholesale, source text, arbitrary command output, or unrelated files. Keep diagnostic records private, narrowly scoped, capped, and inside the existing no-artifact-upload temporary CI boundary.
3. If testing an adjustment after capturing the baseline, construct the include directory from the extraction root, not an assumed process current directory: `EntisGLS4.07.03/EntisGLS3/erisalib/Include` is relative to `$extractionRoot` (the unique `oracle-probe-*` child described above). Resolve that root explicitly, then add the rooted include directory to the C/C++ include search setting for ESL_NEW in the bounded CI test. For MASM, inspect the evaluated MASM metadata and pass/configure the corresponding include directory using the MASM-supported include-path setting (often represented as an `/I` option); confirm the actual resulting `ml.exe` command rather than assuming a property name or behavior. Keep the two builds individually bounded and preserve current process timeout, output caps, and cleanup.

This diagnostic would separate staging from search-path configuration without exposing source contents. Whether the projects' effective properties or MASM task metadata require an override is unknown until measured. Even a successful bounded build would remain build-feasibility evidence only—not runtime compatibility or official-runtime parity.
