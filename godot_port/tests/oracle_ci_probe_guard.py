#!/usr/bin/env python3
"""Static guards for Oracle-only dispatch isolation and cleanup boundaries."""
import ast
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.github/workflows/asset-free-runtime.yml'
SCOPE = ROOT / 'godot_port/tools/runtime_ci_scope.sh'
PROBE = ROOT / 'godot_port/tools/oracle_sdk_source_build_probe.ps1'


def require(condition, message):
    if not condition:
        raise SystemExit(f'FAIL Oracle CI probe structure: {message}')


def probe_violations(probe):
    errors = []
    timeout = re.search(r"if \(-not \$process\.WaitForExit\(480000\)\) \{(?P<body>.*?)(?=\n\s*\$buildOutcomes\.Add)", probe, re.S)
    if not timeout or '$process.Kill($true)' not in timeout.group('body'):
        errors.append('timeout must terminate the complete MSBuild process tree')
    elif not re.search(r'Kill\(\$true\).*?Wait-ProcessTreeExit.*?TimeoutSeconds 30', timeout.group('body'), re.S):
        errors.append('timeout must wait a bounded period for process-tree exit after termination')
    if 'function Wait-ProcessTreeExit' not in probe or 'AddSeconds($TimeoutSeconds)' not in probe:
        errors.append('process-tree wait must enforce a bounded deadline')
    timeout_body = timeout.group('body') if timeout else ''
    if not re.search(r'\$processSafeToCleanup = \$false.*?Wait-ProcessTreeExit.*?\)\) \{\s*throw .*?refusing to remove temporary root', timeout_body, re.S):
        errors.append('uncleared timed-out process tree must block root cleanup')
    root_cleanup = re.search(r'Remove-Item -LiteralPath \$root -Recurse -Force(?P<tail>.*?)(?=Write-Host \'Cleanup: extracted)', probe, re.S)
    if not root_cleanup or '-ErrorAction Stop' not in root_cleanup.group(0) or 'Test-Path -LiteralPath $root' not in root_cleanup.group(0):
        errors.append('root deletion must be non-silent and verify path absence')
    summary_cleanup = re.search(r'Remove-Item -LiteralPath \$summary -Force(?P<tail>.*?)(?=\n\s*\})', probe, re.S)
    if not summary_cleanup or '-ErrorAction Stop' not in summary_cleanup.group(0) or 'Test-Path -LiteralPath $summary' not in summary_cleanup.group(0):
        errors.append('summary deletion must be non-silent and verify path absence')
    if re.search(r'Remove-Item -LiteralPath \$(?:root|summary).*?SilentlyContinue', probe, re.S):
        errors.append('required cleanup must not suppress deletion errors')
    return errors


def exact_dependency_allowlist_violations(source):
    expected = (
        'EntisGLS4.07.03/EntisGLS3/erisalib/Include/eritypes.h',
        'EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc',
    )
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [f'exact dependency allowlist source is not valid Python: {error}']

    assignments = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == 'EXACT_DEPENDENCY_MEMBERS'
                for target in node.targets)
    ]
    if len(assignments) != 1:
        return ['exact dependency allowlist must have one literal assignment']

    value = assignments[0].value
    if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
            and value.func.id == 'frozenset' and len(value.args) == 1
            and isinstance(value.args[0], ast.Tuple)
            and not value.keywords):
        return ['exact dependency allowlist must be a frozenset of a literal tuple']

    members = tuple(item.value for item in value.args[0].elts
                    if isinstance(item, ast.Constant) and isinstance(item.value, str))
    if len(members) != len(value.args[0].elts):
        return ['exact dependency allowlist tuple must contain only literal strings']
    if members != expected:
        return [f'exact dependency allowlist must contain exactly 2 approved paths; found {members!r}']
    return []


def diagnostic_violations(probe):
    errors = []
    function = re.search(r'function Write-BuildDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    body = function.group('body') if function else ''
    if not function:
        errors.append('build diagnostics must use a dedicated bounded filter')
    if not re.search(r'^\s*\$maxLines = 40\s*$', body, re.M):
        errors.append('diagnostic line cap must remain exactly 40')
    if not re.search(r'^\s*\$maxBytes = 12 \* 1024\s*$', body, re.M):
        errors.append('diagnostic byte cap must remain exactly 12 KiB')
    for token in ('GetByteCount($record)',
                  '[System.IO.File]::ReadLines($path)', 'if ($line -notmatch $pattern) { continue }', '$matched++',
                  "'[\\x00-\\x08\\x0B\\x0C\\x0E-\\x1F\\x7F]'", "$clean.Replace($root, '<temporary-root>')",
                  'no matching error, warning, or build-failed summary lines.'):
        if token not in body:
            errors.append(f'bounded diagnostics must retain {token!r}')
    if not re.search(r'\(\$usedBytes\s*\+\s*\$recordBytes\)\s*-gt\s*\$maxBytes', body):
        errors.append('diagnostic records must be checked against the cumulative byte cap')
    if not re.search(r'\$usedBytes\s*\+=\s*\$recordBytes', body):
        errors.append('diagnostic byte usage must accumulate every emitted record')
    if not re.search(r'while\s*\(\$low\s*-lt\s*\$high\).*?\$mid\s*=.*?\$clean\.Substring\(0,\s*\$prefixLength\).*?GetByteCount\(\$candidate\).*?\(\$usedBytes\s*\+\s*\$candidateBytes\)\s*-le\s*\$maxBytes.*?\[char\]::IsHighSurrogate.*?\[char\]::IsLowSurrogate', body, re.S):
        errors.append('oversized diagnostics must use bounded UTF-8-safe byte-prefix search')
    if re.search(r'while\s*\(.*?\$clean\.Length\s*-gt\s*0.*?Substring\(0,\s*\$clean\.Length\s*-\s*1', body, re.S):
        errors.append('diagnostic truncation must not remove characters one at a time')
    if 'Write-BuildDiagnostics -StdoutPath $stdoutLog -StderrPath $stderrLog' not in probe:
        errors.append('each MSBuild attempt must surface its bounded diagnostics')
    if re.search(r'(?:Get-Content|Write-(?:Host|Status)).{0,100}(?:stdoutLog|stderrLog)', probe, re.S | re.I):
        errors.append('raw build logs must not be dumped directly')
    return errors


def main():
    workflow = WORKFLOW.read_text(encoding='utf-8')
    scope = SCOPE.read_text(encoding='utf-8')
    probe = PROBE.read_text(encoding='utf-8')
    source_probe = (ROOT / 'godot_port/tools/oracle_remote_zip_probe.py').read_text(encoding='utf-8')

    require('("/p:OutDir=`"{0}`"" -f $outDir)' in probe,
            'MSBuild OutDir must be quoted without a trailing backslash so paths with spaces remain supported')
    require(not re.search(r'/p:OutDir=`"\{0\}\\`"', probe),
            'MSBuild OutDir must not end in a backslash immediately before its closing quote')
    require('options: [quick-guards, full-regression, oracle-probe]' in workflow,
            'manual choice must expose oracle-probe')
    require("run_oracle_probe: ${{ steps.select.outputs.run_oracle_probe }}" in workflow,
            'scope job must export Oracle selection')
    require("if: needs.scope.outputs.run_oracle_probe == 'true'" in workflow,
            'Oracle job must require explicit selected scope')
    oracle = re.search(r'^  oracle-probe:\n(?P<body>.*?)(?=^  result:)', workflow, re.M | re.S)
    require(oracle is not None, 'Oracle job missing')
    body = oracle.group('body')
    for token in ('runs-on: windows-2025', 'timeout-minutes: 60', 'permissions:\n      contents: read',
                  'persist-credentials: false', 'oracle_remote_zip_probe_smoke.py',
                  'oracle_sdk_source_build_probe.ps1'):
        require(token in body, f'Oracle job missing {token!r}')
    require('secrets.' not in body and 'vars.' not in body and 'actions/cache' not in body
            and 'upload-artifact' not in body and 'environment:' not in body,
            'Oracle job must not use secrets, vars, caches, artifact upload, or environment gates')
    require('oracle-probe)' in scope,
            'oracle mode must be explicit and cannot be hardcoded by event path')
    dispatch = scope.split('workflow_dispatch)', 1)[1].split('pull_request)', 1)[0]
    require('oracle-probe)' in dispatch and 'run_oracle_probe=true' in dispatch,
            'only workflow_dispatch may select Oracle probe')
    ordinary = scope.split('if [[ "$event_name" != workflow_dispatch ]]', 1)[1]
    require(not re.search(r'^\s*run_oracle_probe=true\s*$', ordinary, re.M),
            'push/PR changed-file logic must not select Oracle')
    require('RUN_ORACLE_PROBE' in workflow and 'ORACLE_PROBE_RESULT' in workflow,
            'aggregate result must validate Oracle-only phase')
    require('if [[ "$RUN_ORACLE_PROBE" == true && "$ORACLE_PROBE_RESULT" != success ]]' in workflow,
            'aggregate result must fail a selected failed Oracle job')
    require('finally {' in probe and 'Remove-Item -LiteralPath $root -Recurse -Force' in probe,
            'extraction/build cleanup must run in finally')
    require('Never' not in probe and 'Start-Process' in probe and 'WaitForExit(480000)' in probe,
            'build must be bounded and source probe must not launch SDK executables')
    require('oracle_remote_zip_probe.py' in probe and '--destination $sourceRoot' in probe,
            'probe must use the reviewed fixed-URL range reader')
    require('MAX_CANDIDATE_PATHS = 32' in source_probe and 'MAX_CANDIDATE_OUTPUT = 8 * 1024' in source_probe,
            'archive-index project inventory must retain strict path-count/output-byte bounds')
    require('BUILD_METADATA_PREFIX = "EntisGLS4.07.03/Makes/GLS4_VS2022/"' in source_probe
            and 'BUILD_METADATA_SUFFIXES = {".sln", ".slnx", ".vcxproj", ".props", ".targets", ".filters", ".rc", ".idl"}' in source_probe,
            'Makes extraction must remain limited to the approved VS2022 metadata prefix/suffix set')
    require('source_candidate = normalized.startswith(PREFIXES) and suffix in SUFFIXES' in source_probe
            and 'build_metadata_candidate = normalized.startswith(BUILD_METADATA_PREFIX) and suffix in BUILD_METADATA_SUFFIXES' in source_probe,
            'existing source allowlist and additional build-metadata allowlist must remain independent')
    require(not exact_dependency_allowlist_violations(source_probe),
            '; '.join(exact_dependency_allowlist_violations(source_probe)))
    require('exact_dependency_candidate = normalized in EXACT_DEPENDENCY_MEMBERS' in source_probe
            and 'source_candidate or build_metadata_candidate or exact_dependency_candidate' in source_probe,
            'extraction must add only the two CI-confirmed exact include paths')
    require('def test_only_exact_ci_confirmed_dependency_members_are_extracted(self):' in
            (ROOT / 'godot_port/tests/oracle_remote_zip_probe_smoke.py').read_text(encoding='utf-8'),
            'loopback suite must prove exact include extraction and duplicate/unrelated exclusion')
    require('def test_vs2022_build_metadata_prefix_is_narrowly_extracted(self):' in
            (ROOT / 'godot_port/tests/oracle_remote_zip_probe_smoke.py').read_text(encoding='utf-8'),
            'loopback suite must prove VS2022 metadata inclusion and non-metadata exclusion')
    require('def _project_candidates(entries):' in source_probe and 'project_candidates_truncated=true' in source_probe
            and 'project_candidate_path=' in source_probe,
            'archive-index inventory must emit bounded path-only candidates and a truncation marker')
    require('project_candidate_path=' in probe and 'project_candidates' in probe,
            'CI log/summary must receive the bounded archive-index candidate paths and counts')
    require('DEPENDENCY_BASENAMES = frozenset(("eritypes.h", "experi.inc"))' in source_probe
            and 'MAX_DEPENDENCY_CANDIDATE_PATHS = 16' in source_probe
            and 'MAX_DEPENDENCY_CANDIDATE_OUTPUT = 4 * 1024' in source_probe,
            'dependency index search names and strict count/output caps must remain exact')
    dependency_scan = re.search(r'def _dependency_candidates\(entries\):(?P<body>.*?)(?=\ndef _safe_member)', source_probe, re.S)
    require(dependency_scan is not None
            and 'info.filename.replace("\\\\", "/").rsplit("/", 1)[-1].casefold()' in dependency_scan.group('body')
            and '_safe_member(info)' in dependency_scan.group('body')
            and 'dependency_candidate_path=' in dependency_scan.group('body')
            and 'MAX_DEPENDENCY_CANDIDATE_OUTPUT' in dependency_scan.group('body'),
            'dependency report must be case-insensitive, path-only, and byte/count bounded')
    require(not any(token in dependency_scan.group('body') for token in ('zf.open(', '.open(', 'extract(')),
            'dependency discovery must inspect paths only and never open/extract candidate payloads')
    require('dependency_candidates' in source_probe and '"dependency_candidates": dependency_candidates' in source_probe,
            'dependency report must be returned by the probe')
    require("dependency_candidates|dependency_candidate_path=" in probe,
            'hosted log/summary must forward bounded dependency paths and counts')
    require('dependency_candidates total=24' in
            (ROOT / 'godot_port/tests/oracle_remote_zip_probe_smoke.py').read_text(encoding='utf-8'),
            'loopback suite must verify exact dependency basename discovery and bounds')
    violations = probe_violations(probe) + diagnostic_violations(probe)
    require(not violations, '; '.join(violations))

    allowlist_mutation = source_probe.replace(
        '    "EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc",',
        '    "EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc",\n'
        '    "EntisGLS4.07.03/EntisGLS3/erisalib/Include/unapproved.h",',
        1,
    )
    require(allowlist_mutation != source_probe
            and exact_dependency_allowlist_violations(allowlist_mutation),
            'third exact dependency member mutation was not rejected')

    # Mutation checks ensure each safety contract is actually enforced by this guard.
    mutations = (
        ('$process.Kill($true)', '$process.Kill()'),
        ('Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30', 'Wait-ProcessTreeExit'),
        ('Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction Stop', 'Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue'),
        ('if (Test-Path -LiteralPath $root) { throw', 'if ($false) { throw'),
    )
    for original, mutated in mutations:
        require(original in probe, f'mutation fixture not found: {original}')
        require(probe_violations(probe.replace(original, mutated, 1)),
                f'safety mutation was not rejected: {original}')
    diagnostic_mutations = (
        ('$maxLines = 40', '$maxLines = 400'),
        ('$maxBytes = 12 * 1024', '$maxBytes = 120 * 1024'),
        ('$usedBytes += $recordBytes', '$usedBytes = 0'),
        ('($usedBytes + $recordBytes) -gt $maxBytes', '$recordBytes -gt $maxBytes'),
        ('while ($low -lt $high) {', 'while ($false) {'),
        ('GetByteCount($candidate)', '$candidate.Length'),
        ('[char]::IsHighSurrogate($clean[$prefixLength - 1])', '$false'),
        ("if ($line -notmatch $pattern) { continue }", 'if ($false) { continue }'),
        ('Write-BuildDiagnostics -StdoutPath $stdoutLog -StderrPath $stderrLog', 'Get-Content $stdoutLog | Write-Host'),
    )
    for original, mutated in diagnostic_mutations:
        require(original in probe, f'diagnostic mutation fixture not found: {original}')
        mutate_all = original in ('($usedBytes + $recordBytes) -gt $maxBytes',
                                  '[char]::IsHighSurrogate($clean[$prefixLength - 1])')
        mutated_probe = probe.replace(original, mutated) if mutate_all else probe.replace(original, mutated, 1)
        require(diagnostic_violations(mutated_probe),
                f'diagnostic mutation was not rejected: {original}')
    print('PASS Oracle CI probe structural guard (timeout/cleanup/diagnostic mutations)')


if __name__ == '__main__':
    main()
