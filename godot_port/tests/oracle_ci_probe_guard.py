#!/usr/bin/env python3
"""Static guards for Oracle-only dispatch isolation and cleanup boundaries."""
import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.github/workflows/asset-free-runtime.yml'
SCOPE = ROOT / 'godot_port/tools/runtime_ci_scope.sh'
PROBE = ROOT / 'godot_port/tools/oracle_sdk_source_build_probe.ps1'
PRIMROSE = ROOT / 'godot_port/tools/oracle_primrose_inspect.py'
EXPECTED_INCLUDE_XPATH = "//*[local-name()='IncludePath' or local-name()='AdditionalIncludeDirectories' or local-name()='IncludePaths']"
EXPECTED_GLS3_PROJECT = 'EntisGLS4.07.03/Makes/GLS4_VS2022/GLS3_VS2005/GLS3_VS2005.vcxproj'


def require(condition, message):
    if not condition:
        raise SystemExit(f'FAIL Oracle CI probe structure: {message}')


def gls3_build_violations(probe):
    errors = []
    staging = re.search(r'function Write-StagingIncludeDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    body = staging.group('body') if staging else ''
    if r"$gls3HomeCandidate = Join-Path $extractionRoot 'EntisGLS4.07.03\EntisGLS3'" not in body:
        errors.append('GLS3_HOME must derive from the unique resolved extraction child and exact SDK-relative path')
    if not re.search(r'Test-Path -LiteralPath \$gls3HomeCandidate -PathType Container', body):
        errors.append('GLS3_HOME directory must be required to exist')
    if not re.search(r'\$gls3Home = \(Resolve-Path -LiteralPath \$gls3HomeCandidate -ErrorAction Stop\)\.Path', body):
        errors.append('GLS3_HOME must use its resolved path')
    if '[System.IO.Path]::GetRelativePath($extractionRoot, $gls3Home)' not in body or 'IsPathRooted($relativeGls3Home)' not in body:
        errors.append('resolved GLS3_HOME must be verified beneath the extraction child')
    if not re.search(r"\$relativeGls3Home\s*-eq\s*''", body):
        errors.append('GLS3_HOME containment must reject an empty relative path')
    if not re.search(r'\$relativeGls3Home\s*-eq\s*[\'\"]\.\s*[\'\"]', body):
        errors.append("GLS3_HOME containment must reject '.' when candidate equals extraction root")
    if not re.search(r'\$relativeGls3Home\s*-eq\s*[\'\"]\.\.[\'\"]', body):
        errors.append("GLS3_HOME containment must reject an exact '..' parent traversal")
    if not re.search(r'\$relativeGls3Home\.StartsWith\(\s*[\'\"]\.\.\$\(\[System\.IO\.Path\]::DirectorySeparatorChar\)[\'\"]\s*,\s*\[System\.StringComparison\]::OrdinalIgnoreCase\s*\)', body):
        errors.append('GLS3_HOME containment must reject a parent-directory prefix')
    if 'return $gls3Home' not in body or '$gls3Home = Write-StagingIncludeDiagnostics -SourceDirectory $sourceRoot' not in probe:
        errors.append('resolved GLS3_HOME must flow from staging validation into the build')
    if r"$eslNewProjectPath = Join-Path $extractionRoot 'EntisGLS4.07.03\Makes\GLS4_VS2022\ESL_NEW\ESL_NEW.vcxproj'" not in probe:
        errors.append('the only build target must be the exact ESL_NEW.vcxproj beneath the extraction child')
    if '$targets = @($projects | Where-Object { $_.FullName -eq $eslNewProjectPath })' not in probe:
        errors.append('build target selection must be restricted to the exact ESL_NEW.vcxproj')
    target_check = re.search(r'if \(\$targets\.Count -ne 1\) \{ throw [^\n]*exact ESL_NEW\.vcxproj match[^\n]*\}', probe)
    target_use = probe.find('$target = $targets[0]')
    if not target_check or target_use < 0 or target_check.start() > target_use:
        errors.append('exactly one exact ESL_NEW.vcxproj match must be required before selecting the build target')
    if '("/p:GLS3_HOME=`"{0}`"" -f $gls3Home)' not in probe:
        errors.append('MSBuild arguments must pass the resolved /p:GLS3_HOME value')
    return errors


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


def candidate_build_violations(probe):
    """Guard unchanged baseline plus a candidate-only child INCLUDE override."""
    errors = []
    expected_target = "$eslNewProjectPath = Join-Path $extractionRoot 'EntisGLS4.07.03\\Makes\\GLS4_VS2022\\ESL_NEW\\ESL_NEW.vcxproj'"
    expected_args = '$arguments = @(("`"{0}`"" -f $target.FullName), \'/nologo\', \'/m:1\', \'/t:Build\', \'/p:Configuration=Release\', \'/p:Platform=Win32\', ("/p:OutDir=`"{0}`"" -f $outDir), ("/p:GLS3_HOME=`"{0}`"" -f $gls3Home))'
    if expected_target not in probe or expected_args not in probe or probe.count(expected_args) != 1:
        errors.append('exact ESL_NEW target and single unchanged MSBuild argv construction must remain')
    if 'for ($attempt = 1; $attempt -le 2; $attempt++)' not in probe or probe.count('Start-Process -FilePath $msbuildPath -ArgumentList $arguments') != 2:
        errors.append('build attempts must be capped at baseline plus one candidate launch')
    baseline = re.search(r'if \(\$attempt -eq 1\) \{(?P<body>.*?)\n\s*\} else \{', probe, re.S)
    if not baseline or not re.search(r'\$process = Start-Process -FilePath \$msbuildPath -ArgumentList \$arguments -PassThru', baseline.group('body')):
        errors.append('baseline must launch first with original inherited environment and argv')
    elif '-Environment' in baseline.group('body') or 'SetEnvironmentVariable' in baseline.group('body'):
        errors.append('baseline launch must not receive an environment override or mutate parent environment')
    if 'if ($attempt -eq 2 -and -not $candidateAvailable) { break }' not in probe or "'staged-candidate-unavailable'" not in probe or "'staged-candidate-containment-invalid'" not in probe or "'staged-candidate-validation-error'" not in probe:
        errors.append('candidate must skip with fixed reasons when exact staged path is unavailable, invalid, or validation throws')
    validation = re.search(r'\$candidateAvailable = \$false\s*\$candidateReason = \'staged-candidate-unavailable\'(?P<body>.*?)\n\s*Write-Status "Build candidate:', probe, re.S)
    if not validation or not re.search(r'try\s*\{.*?Test-Path.*?Resolve-Path.*?GetRelativePath.*?GetFullPath.*?\}\s*catch\s*\{\s*\$candidateAvailable = \$false\s*\$candidateReason = \'staged-candidate-validation-error\'\s*\}', validation.group('body'), re.S):
        errors.append('candidate path checks must remain inside a local fail-closed catch')
    if "'EntisGLS4.07.03\\Cotopha\\Include\\common\\esl\\esl_object.h'" not in probe or "'EntisGLS4.07.03\\Cotopha\\Include\\common'" not in probe:
        errors.append('candidate validation must use only the exact staged root and expected header')
    for token in ('Resolve-Path -LiteralPath $candidatePath', 'Resolve-Path -LiteralPath $candidateHeader',
                  'GetRelativePath($extractionRoot, $resolvedCandidate)', 'GetRelativePath($extractionRoot, $resolvedHeader)',
                  '[System.IO.Path]::GetFullPath($resolvedCandidate) -ne [System.IO.Path]::GetFullPath($expectedCandidate)',
                  '[System.IO.Path]::GetFullPath($resolvedHeader) -ne [System.IO.Path]::GetFullPath($expectedHeader)'):
        if token not in probe:
            errors.append(f'exact staged-path containment validation missing {token!r}')
    candidate = re.search(r'else \{\s*try \{(?P<body>.*?)\n\s*\} catch \{(?P<catch>.*?)\n\s*\}\s*\}', probe, re.S)
    if not candidate:
        errors.append('candidate launch/setup must be isolated in a local catch')
    else:
        body = candidate.group('body')
        if "(Get-Command Start-Process).Parameters.ContainsKey('Environment')" not in body:
            errors.append('candidate must feature-detect Start-Process Environment support')
        if not re.search(r'Start-Process -FilePath \$msbuildPath -ArgumentList \$arguments -Environment @\{ INCLUDE = \$candidateInclude \}', body):
            errors.append('candidate INCLUDE override must be passed only to its Start-Process child')
        if 'SetEnvironmentVariable' in body or '-Environment' not in body:
            errors.append('candidate must not mutate the parent process environment')
        if ('[System.IO.Path]::PathSeparator' not in body
                or '$parentInclude + [System.IO.Path]::PathSeparator + $resolvedCandidate' not in body):
            errors.append('candidate INCLUDE must append exact staged path while preserving inherited INCLUDE')
        if 'Start-Process -FilePath $msbuildPath -ArgumentList $arguments' not in body:
            errors.append('candidate must invoke the same MSBuild path and arguments')
        if ("$candidateReason = 'candidate-setup-or-launch-failed'" not in candidate.group('catch')
                or '$candidateAvailable = $false' not in candidate.group('catch') or '$_' in candidate.group('catch')):
            errors.append('candidate setup/launch failure must become a fixed value-free skip after baseline')
    if "[System.Environment]::SetEnvironmentVariable('INCLUDE'" in probe or 'Process INCLUDE environment was not restored' in probe:
        errors.append('probe must never mutate or compare/restore parent INCLUDE')
    attempt_loop = re.search(r'for \(\$attempt = 1; \$attempt -le 2; \$attempt\+\+\) \{(?P<body>.*?)\n\s*\}', probe, re.S)
    if not attempt_loop or not re.search(r'\$process = \$null\s*\$nextAttempt = \$buildAttempts \+ 1', attempt_loop.group('body')):
        errors.append('process handle must reset inside each attempt before setup to prevent stale baseline reuse')
    if 'if ($attempt -eq 2 -and $buildAttempts -ne 1)' not in probe or '$buildAttempts = $nextAttempt' not in probe:
        errors.append('candidate must follow one completed baseline and only launched attempts count')
    if 'WaitForExit(480000)' not in probe or '-TimeoutSeconds 30' not in probe or 'refusing to remove temporary root' not in probe:
        errors.append('each build must retain the eight-minute cap and bounded process-tree cleanup')
    attempt_paths = (
        ('$outDir = Join-Path $buildRoot ("out-{0}" -f $nextAttempt)', 'output directory'),
        ('$stdoutLog = Join-Path $buildRoot ("msbuild-{0}.stdout.log" -f $nextAttempt)', 'stdout log'),
        ('$stderrLog = Join-Path $buildRoot ("msbuild-{0}.stderr.log" -f $nextAttempt)', 'stderr log'),
    )
    for path_assignment, path_label in attempt_paths:
        if probe.count(path_assignment) != 1:
            errors.append(f'each attempt must use its distinct $nextAttempt for the {path_label} path')
    if 'Write-BuildDiagnostics -Variant $variant -StdoutPath $stdoutLog -StderrPath $stderrLog' not in probe:
        errors.append('completed attempts must retain bounded variant diagnostics')
    if probe.count("$variant = if ($attempt -eq 1) { 'baseline' } else { 'candidate' }") != 3:
        errors.append('completed build outcomes must use fixed baseline/candidate labels')
    for outcome in ('success', 'failed', 'timeout'):
        if not re.search(r'\$buildOutcomes\.Add\("\$\{variant\}:' + outcome + r':', probe):
            errors.append(f'completed build must emit the {outcome} outcome record')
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
    if (not re.search(r'function Write-BuildDiagnostics\(\[string\]\$Variant,', probe)
            or body.count('Build diagnostic [$Variant]:') < 3):
        errors.append('each emitted and truncated diagnostic record must include its fixed attempt variant within the byte budget')
    if not re.search(r'Build diagnostics \[\$Variant\]: no matching', body) or not re.search(r'Build diagnostics \[\$Variant\]: excerpt capped', body):
        errors.append('no-match and cap diagnostic statuses must include attempt variant attribution')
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
    if 'Write-BuildDiagnostics -Variant $variant -StdoutPath $stdoutLog -StderrPath $stderrLog' not in probe:
        errors.append('each MSBuild attempt must surface bounded diagnostics with variant attribution')
    if re.search(r'(?:Get-Content|Write-(?:Host|Status)).{0,100}(?:stdoutLog|stderrLog)', probe, re.S | re.I):
        errors.append('raw build logs must not be dumped directly')
    return errors


def capture_startup_violations(probe):
    """Require post-launch capture failures to clean up before any build can run."""
    errors = []
    capture = re.search(r'public sealed class OracleBoundedCapture\s*\{(?P<body>.*?)\n\}', probe, re.S)
    body = capture.group('body') if capture else ''
    start = re.search(r'public static OracleBoundedCapture Start\(.*?\n    \}', body, re.S)
    start_body = start.group(0) if start else ''
    if not capture or not start:
        errors.append('bounded capture startup implementation must be inspectable')
    if not (start_body.find('new OracleBoundedCapture(outPath, errPath, cap)') <
            start_body.find('process.Start()') < start_body.find('capture.Process = process') <
            start_body.find('launched = true;')):
        errors.append('output validation/files must be prepared before launch and process retained immediately after launch')
    if 'public Exception StartupError;' not in body:
        errors.append('post-launch Start failures must preserve an explicit startup-failure signal for the caller')
    start_catch = re.search(r'catch \(Exception error\) \{(?P<body>.*?)\n        \}', start_body, re.S)
    start_catch_body = start_catch.group('body') if start_catch else ''
    if not re.search(r'process\.Id > 0', start_catch_body):
        errors.append('Start failure handling must detect whether the process launched before disposing resources')
    if not re.search(r'if \(launched\) \{\s*capture\.Process = process;\s*capture\.StartupError = error;\s*return capture;.*?\}\s*capture\.DisposeFiles\(\);\s*capture\.DisposeTextBuffers\(\);\s*if \(process != null\) process\.Dispose\(\);\s*throw;', start_catch_body, re.S):
        errors.append('launched-process Start failures must return retained process/capture state without disposal; only pre-launch failures may dispose files and memory buffers')
    if not re.search(r'if \(!process\.Start\(\)\).*?capture\.Process = process;.*?launched = true;', start_body, re.S):
        errors.append('successful launch must be recorded immediately after retaining its Process handle')
    if ('FileStream(fullOut' not in body or 'FileStream(fullErr' not in body
            or 'MemoryStream openedOutMemory' not in body or 'openedErrMemory = null' not in body):
        errors.append('both capture files and both bounded text buffers must be prepared before process launch')
    if not re.search(r'openedOutMemory = new MemoryStream\(\);\s*openedErrMemory = new MemoryStream\(\);\s*openedOut = new FileStream\(fullOut.*?openedErr = new FileStream\(fullErr', body, re.S):
        errors.append('capture streams and buffers must finish all fallible setup before Start launches the child')
    if ('$stdoutPath = Join-Path $buildRoot' not in probe or '$stderrPath = Join-Path $buildRoot' not in probe
            or 'GetDirectoryName([System.IO.Path]::GetFullPath($capturePath)) -ne $expectedCaptureRoot' not in probe):
        errors.append('captured stdout/stderr paths must be validated as direct children of the disposable build directory')
    runner = re.search(r'function Invoke-BoundedMsBuildDiagnostic\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    runner_body = runner.group('body') if runner else ''
    init = re.search(r'\$process = \$capture\.Process\s*try\s*\{(?P<trybody>.*?)\}\s*catch\s*\{(?P<body>.*?)\n\s*\}\s*\n\s*while\s*\(\$true\)', runner_body, re.S)
    init_body = init.group('body') if init else ''
    init_try_body = init.group('trybody') if init else ''
    startup_signal = init_try_body.find('if ($null -ne $capture.StartupError) { throw')
    pump_start = init_try_body.find('$capture.StartPumps()')
    if startup_signal < 0 or pump_start < 0 or startup_signal > pump_start:
        errors.append('post-launch failure returned by Start must enter fatal cleanup before any pumps or normal query flow')
    ordered = ('$script:diagnosticStartupFailed = $true', '$script:processSafeToCleanup = $false',
               '$script:diagnosticTreeCleanupAttempted = $true', 'Get-DescendantProcessIds -ParentId $process.Id',
               'Stop-Process -Id $childId', '$process.Kill($true)',
               '$treeExited = Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30',
               'if (-not $snapshotOk -or -not $treeExited) {', '$script:diagnosticTreeCleanupConfirmed = $true',
               'if (-not $capture.Finish(30000))',
               '$script:processSafeToCleanup = $true', 'Capture initialization failed after launch')
    positions = [init_body.find(token) for token in ordered]
    if not init or any(position < 0 for position in positions) or positions != sorted(positions):
        errors.append('pump initialization failure must mark fatal, kill/wait/confirm tree, and only then permit cleanup')
    if not re.search(r'foreach \(\$childId in \$childIds\) \{ try \{ Stop-Process -Id \$childId -Force -ErrorAction SilentlyContinue \} catch \{ \} \}', init_body):
        errors.append('startup failure must attempt to terminate every identified descendant')
    if not re.search(r'try \{ \$process\.Kill\(\$true\) \} catch \{ \}', init_body):
        errors.append('startup failure must terminate the root and its process tree')
    if not re.search(r'\$treeExited = Wait-ProcessTreeExit -RootProcess \$process -ChildIds \$childIds -TimeoutSeconds 30\s*if \(-not \$snapshotOk -or -not \$treeExited\) \{\s*throw', init_body):
        errors.append('startup failure must wait for root/descendant exit and fail closed when snapshot or confirmation fails')
    if 'Get-CimInstance -ClassName Win32_Process -OperationTimeoutSec 5 -ErrorAction Stop' not in probe:
        errors.append('descendant discovery must have an explicit bounded operation timeout')
    if 'if (-not $script:processSafeToCleanup -or $script:diagnosticStartupFailed) { throw }' not in probe:
        errors.append('startup failure must bypass the nonfatal evaluated-diagnostic catch')
    if not re.search(r'if \(launched\) \{\s*capture\.Process = process;\s*capture\.StartupError = error;\s*return capture;', start_catch_body):
        errors.append('post-launch Start exception must return retained handle and startup marker without disposing active capture resources')
    if 'if ($stage -eq \'acquisition\' -or $script:diagnosticStartupFailed -or -not $processSafeToCleanup) { exit 1 }' not in probe:
        errors.append('startup failure must fail closed before the unchanged real build can proceed')
    if 'if (-not $script:processSafeToCleanup -or $script:diagnosticStartupFailed) { throw }' not in probe:
        errors.append('evaluated diagnostics caller must rethrow fatal startup failure')
    query_call = probe.find('Write-EvaluatedMsBuildDiagnostics -MsBuildPath')
    build_args = probe.find('$arguments = @(')
    if query_call < 0 or build_args < 0 or query_call > build_args:
        errors.append('capture initialization diagnostics must precede the real build invocation')
    unexpected = re.search(r'catch\s*\{(?P<body>.*?)\n\s*\}\s*finally\s*\{', runner_body, re.S)
    unexpected_body = unexpected.group('body') if unexpected else ''
    if ('$script:diagnosticTreeCleanupAttempted = $false' not in runner_body
            or '$script:diagnosticTreeCleanupConfirmed = $false' not in runner_body):
        errors.append('each diagnostic invocation must initialize its single bounded process-tree cleanup state')
    for token in ('$process.Kill($true)', 'Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30',
                  '$script:processSafeToCleanup = $false', '$script:processSafeToCleanup = $true',
                  'Unexpected diagnostic failure left process-tree cleanup unconfirmed.'):
        if token not in unexpected_body:
            errors.append(f'unexpected post-launch exceptions must clean up or fail closed: missing {token!r}')
    if not re.search(r'if \(\$script:diagnosticTreeCleanupAttempted\) \{\s*throw', unexpected_body):
        errors.append('unexpected failures must not retry an already exhausted process-tree cleanup bound')
    if not re.search(r'if \(\$process\.HasExited -and \(-not \$capture -or \$capture\.Finished\) -and\s*\(-not \$script:diagnosticTreeCleanupAttempted -or \$script:diagnosticTreeCleanupConfirmed\)\) \{\s*\$script:processSafeToCleanup = \$true', unexpected_body):
        errors.append('cleanup safety must not be restored after an attempted but unconfirmed descendant snapshot/tree wait')
    if re.search(r'\$capture\.Finish\(\s*\)', runner_body):
        errors.append('capture streams must never use an unbounded Finish() call')
    return errors


def capture_finalization_violations(probe):
    """Require every output-pump wait to be bounded and fail closed on timeout."""
    errors = []
    capture = re.search(r'public sealed class OracleBoundedCapture\s*\{(?P<body>.*?)\n\}', probe, re.S)
    class_body = capture.group('body') if capture else ''
    finish = re.search(r'public bool Finish\(int timeoutMilliseconds\)\s*\{(?P<body>.*?)\n    \}', class_body, re.S)
    finish_body = finish.group('body') if finish else ''
    if not finish:
        errors.append('pump finalization must use a timeout-bearing Finish method')
    wait_calls = re.findall(r'(?:Task\.WaitAll|Task\.Wait|\.Wait)\s*\([^;]*?\)', finish_body)
    if wait_calls != ['Task.WaitAll(pumps, timeoutMilliseconds)']:
        errors.append('pump finalization must use exactly one explicitly bounded wait and no equivalent unbounded wait')
    wait_position = finish_body.find('Task.WaitAll(pumps, timeoutMilliseconds)')
    dispose_positions = [match.start() for match in re.finditer(r'DisposeFiles\(\)', finish_body)]
    if 'if (!Task.WaitAll(pumps, timeoutMilliseconds)) return false;' not in finish_body:
        errors.append('pump timeout must return unconfirmed without disposing files')
    if (not dispose_positions or wait_position < 0
            or any(position < wait_position for position in dispose_positions)):
        errors.append('capture files may be disposed only after the bounded pump wait has completed')
    if not re.search(r'if \(!Task\.WaitAll\(pumps, timeoutMilliseconds\)\) return false;.*?DisposeFiles\(\);\s*Finished = true;\s*return true;', finish_body, re.S):
        errors.append('capture files may be disposed and marked finished only after all pumps complete within the timeout')
    if re.search(r'GetAwaiter\(\)\.GetResult\(\)|\.Result\b|WaitHandle\.WaitOne\s*\(', finish_body):
        errors.append('pump finalization must not hide an equivalent unbounded synchronous wait')
    pump = re.search(r'private void Pump\(Stream input, FileStream output, MemoryStream memory\)\s*\{(?P<body>.*?)\n    \}', class_body, re.S)
    pump_body = pump.group('body') if pump else ''
    if not pump or not re.search(r'available = Math\.Max\(0, limit - Bytes\).*?int keep = \(int\)Math\.Min\(available, read\).*?Bytes \+= keep;.*?output\.Write\(buffer, 0, keep\);.*?memory\.Write\(buffer, 0, keep\);', pump_body, re.S):
        errors.append('in-memory text capture must copy only bytes reserved by the shared hard output cap')
    if 'if (keep != read) Overflow = true;' not in pump_body:
        errors.append('stream capture must signal overflow when the combined hard cap truncates output')
    for token in ('GetStdoutText() { return Encoding.UTF8.GetString(stdoutMemory.ToArray()); }',
                  'GetStderrText() { return Encoding.UTF8.GetString(stderrMemory.ToArray()); }'):
        if token not in class_body:
            errors.append(f'bounded in-memory output summaries must remain available after pump completion: {token!r}')

    runner = re.search(r'function Invoke-BoundedMsBuildDiagnostic\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    runner_body = runner.group('body') if runner else ''
    if 'StdoutText = $capture.GetStdoutText()' not in runner_body or 'StderrText = $capture.GetStderrText()' not in runner_body:
        errors.append('bounded process output must be handed to the caller from the capped in-memory buffers')
    if re.search(r'\[System\.IO\.File\]::Read(?:AllText|AllBytes)\s*\(', runner_body):
        errors.append('deadline-owned diagnostic flow must not perform synchronous capture-file reads')
    prestart_deadline = runner_body.find('if ($Deadline.Elapsed.TotalSeconds -ge $SharedDeadlineSeconds)')
    process_start = runner_body.find('[OracleBoundedCapture]::Start')
    if prestart_deadline < 0 or process_start < 0 or prestart_deadline > process_start:
        errors.append('expired shared deadlines must be rejected before launching a diagnostic child')
    if '[int]$SharedDeadlineSeconds = 30' not in probe:
        errors.append('bounded diagnostic runner must default to the existing 30-second budget')
    if runner_body.count('$SharedDeadlineSeconds') < 3 or '($SharedDeadlineSeconds - $Deadline.Elapsed.TotalSeconds)' not in runner_body:
        errors.append('shared deadline must bound child polling and normal pump remaining wait')
    if re.search(r'Elapsed\.TotalSeconds\s*-ge\s*\d+', runner_body) or re.search(r'Ceiling\(\(\d+\s*-\s*\$Deadline\.Elapsed', runner_body):
        errors.append('bounded runner must not hardcode the parameterized shared deadline')
    calls = [arg.strip() for arg in re.findall(r'\$capture\.Finish\(([^)]*)\)', runner_body)]
    finish_matches = list(re.finditer(r'\$capture\.Finish\(', runner_body))
    if calls.count('30000') != 3 or calls.count('$remainingPumpWaitMs') != 1 or len(calls) != 4:
        errors.append('every Finish call must use the remaining shared deadline or a separate <=30-second cleanup bound')
    if '$script:diagnosticPumpFinalizationAttempted = $false' not in runner_body or runner_body.count('$script:diagnosticPumpFinalizationAttempted = $true') != len(finish_matches):
        errors.append('each bounded pump-finalization attempt must be recorded once to prevent retrying beyond its cleanup budget')
    for match in finish_matches:
        if '$script:diagnosticPumpFinalizationAttempted = $true' not in runner_body[max(0, match.start() - 200):match.start()]:
            errors.append('every Finish call must record its single bounded wait before starting')
            break
    if 'if ($script:diagnosticPumpFinalizationAttempted) {\n                        throw' not in runner_body:
        errors.append('unexpected failures must not retry an already exhausted pump cleanup wait')
    if ('$script:diagnosticTreeCleanupAttempted = $false' not in runner_body
            or '$script:diagnosticTreeCleanupConfirmed = $false' not in runner_body
            or 'if ($script:diagnosticTreeCleanupAttempted) {' not in runner_body):
        errors.append('process-tree cleanup must track and not repeat its separate bounded wait after failure')
    if not re.search(r'\(-not \$script:diagnosticTreeCleanupAttempted -or \$script:diagnosticTreeCleanupConfirmed\)', runner_body):
        errors.append('process-safe state must require confirmation after any attempted tree cleanup')
    cleanup_checks = re.findall(r'if \(-not \$capture\.Finish\(30000\)\) \{(?P<body>.*?)\}', runner_body, re.S)
    if len(cleanup_checks) != 3 or any(
            '$script:processSafeToCleanup = $false' not in body or 'throw ' not in body
            for body in cleanup_checks):
        errors.append('every cleanup pump timeout must leave cleanup unsafe and throw')
    normal_checks = re.findall(r'if \(-not \$capture\.Finish\(\$remainingPumpWaitMs\)\) \{(?P<body>.*?)\}', runner_body, re.S)
    if len(normal_checks) != 1 or '$script:processSafeToCleanup = $false' not in normal_checks[0] or 'throw ' not in normal_checks[0]:
        errors.append('normal pump timeout must fail closed against the shared 30-second deadline')
    finally_start = runner_body.rfind('} finally {')
    if finally_start < 0:
        errors.append('bounded diagnostic runner must have an explicit finalizer')
    else:
        finally_body = runner_body[finally_start + len('} finally {'):]
        if re.search(r'\$capture\.Finish\s*\(|DisposeFiles\s*\(', finally_body):
            errors.append('finally must not wait on pumps or dispose capture files that may still be in use')
        if not re.search(r'if \(\$capture -and \$script:processSafeToCleanup -and \$capture\.Finished\) \{\s*try \{ \$capture\.DisposeTextBuffers\(\) \} catch \{ \}', finally_body, re.S):
            errors.append('bounded in-memory output buffers must be released only after safe pump completion')
        if not re.search(r'if \(\$process -and \$script:processSafeToCleanup -and \(-not \$capture -or \$capture\.Finished\)\) \{\s*try \{ \$process\.Dispose\(\) \} catch \{ \}', finally_body, re.S):
            errors.append('completed diagnostic process handles must be disposed only after process and pump cleanup is confirmed')
    if not re.search(r'if \(-not \$processSafeToCleanup\) \{\s*\$cleanupFailure = "Cleanup refused:[^\n]*\s*\}\s*elseif \(Test-Path -LiteralPath \$root\)', probe, re.S):
        errors.append('outer cleanup must retain the temporary root when process or pump completion is unconfirmed')
    if 'if ($stage -eq \'acquisition\' -or $script:diagnosticStartupFailed -or -not $processSafeToCleanup) { exit 1 }' not in probe:
        errors.append('unconfirmed pump completion must prevent the unchanged real build from proceeding')
    return errors


def synthetic_capture_initialization_failure_regression(probe):
    # Model both a post-launch exception caught inside Start and a later pump-start failure.
    # Structural/mutation checks prove the launched Process is returned to the caller for
    # bounded tree cleanup rather than losing its handle or disposing live capture files.
    startup_errors = capture_startup_violations(probe)
    require(not startup_errors, 'capture startup exception path is not protected: ' + '; '.join(startup_errors))
    start_injected = probe.replace('if (!process.Start()) throw new InvalidOperationException("Could not start bounded diagnostic process.");\n            capture.Process = process;',
                                   'if (!process.Start()) throw new InvalidOperationException("Could not start bounded diagnostic process.");\n            throw new InvalidOperationException("synthetic post-launch Start failure");\n            capture.Process = process;', 1)
    require(start_injected != probe, 'synthetic post-launch Start failure injection point missing')
    require(not capture_startup_violations(start_injected),
            'simulated Start failure after launch must reach bounded caller cleanup')
    injected = probe.replace('public void StartPumps() {\n        // Invoked only after the caller has retained Process; caller owns fail-closed cleanup on error.\n        StdoutPump = Task.Run(() => Pump(Process.StandardOutput.BaseStream, stdout, stdoutMemory));',
                            'public void StartPumps() {\n        throw new InvalidOperationException("synthetic pump initialization failure");\n        StdoutPump = Task.Run(() => Pump(Process.StandardOutput.BaseStream, stdout, stdoutMemory));', 1)
    require(injected != probe, 'synthetic post-launch pump initialization-failure point missing')
    require(not capture_startup_violations(injected),
            'simulated pump failure after launch must clean up, fail closed, and prevent the real build')
    mutations = (
        ('$script:processSafeToCleanup = $false', '$script:processSafeToCleanup = $true'),
        ('Get-DescendantProcessIds -ParentId $process.Id', '$childIds = @()'),
        ('Stop-Process -Id $childId -Force -ErrorAction SilentlyContinue', '$null = $childId'),
        ('$process.Kill($true)', '$process.Kill()'),
        ('Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30', 'Wait-ProcessTreeExit'),
        ('$script:diagnosticStartupFailed = $true', '$script:diagnosticStartupFailed = $false'),
        ('$script:diagnosticTreeCleanupAttempted = $true', '$script:diagnosticTreeCleanupAttempted = $false'),
        ('$script:diagnosticTreeCleanupConfirmed = $true', '$script:diagnosticTreeCleanupConfirmed = $false'),
        ('$script:diagnosticTreeCleanupAttempted = $false\n    $script:diagnosticTreeCleanupConfirmed = $false\n    $script:diagnosticPumpFinalizationAttempted = $false',
         '$script:diagnosticTreeCleanupAttempted = $false\n    $null = $false\n    $script:diagnosticPumpFinalizationAttempted = $false'),
        ('Get-CimInstance -ClassName Win32_Process -OperationTimeoutSec 5 -ErrorAction Stop', 'Get-CimInstance -ClassName Win32_Process -ErrorAction Stop'),
        ('(-not $script:diagnosticTreeCleanupAttempted -or $script:diagnosticTreeCleanupConfirmed)', '$true'),
        ("if ($script:diagnosticTreeCleanupAttempted) {\n                        throw 'Unexpected diagnostic failure followed an already exhausted process-tree cleanup bound.'\n                    }", 'if ($false) { }'),
        ('if (launched) {', 'if (false) {'),
        ('launched = true;', 'launched = false;'),
        ('capture.StartupError = error;', 'capture.StartupError = null;'),
        ('process.Id > 0', 'process.Id >= 0'),
        ('if ($null -ne $capture.StartupError) { throw', 'if ($false) { throw'),
        ('$treeExited = Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30', '$treeExited = $true'),
        ('if (-not $snapshotOk -or -not $treeExited) {', 'if ($false) {'),
        ("throw 'Capture initialization failed and launched MSBuild process tree exit could not be confirmed within bounded cleanup wait.'", '$null = $true'),
        ("throw 'Capture initialization failed after launch; process tree termination was confirmed and real build is blocked.'", '$null = $true'),
        ('if (-not $script:processSafeToCleanup -or $script:diagnosticStartupFailed) { throw }', '$null = $script:processSafeToCleanup'),
        ("if ($stage -eq 'acquisition' -or $script:diagnosticStartupFailed -or -not $processSafeToCleanup) { exit 1 }", '$null = $true'),
    )
    for fixture_name, failure_fixture in (('Start failure', start_injected), ('pump failure', injected)):
        for original, replacement in mutations:
            require(original in failure_fixture, f'{fixture_name} mutation fixture missing: {original}')
            mutated = failure_fixture.replace(original, replacement, 1)
            require(capture_startup_violations(mutated),
                    f'{fixture_name} post-launch failure mutation was accepted: {original}')


def synthetic_capture_finalization_regression(probe):
    require(not capture_finalization_violations(probe), 'pump completion is not bounded or fail-closed')
    mutations = (
        ('Task.WaitAll(pumps, timeoutMilliseconds)', 'Task.WaitAll(pumps)'),
        ('if (!Task.WaitAll(pumps, timeoutMilliseconds)) return false;',
         'if (!Task.WaitAll(pumps, timeoutMilliseconds)) { DisposeFiles(); return true; }'),
        ('memory.Write(buffer, 0, keep);', 'memory.Write(buffer, 0, read);'),
        ('Bytes += keep;', 'Bytes = 0;'),
        ('StdoutText = $capture.GetStdoutText()', 'StdoutText = [System.IO.File]::ReadAllText($stdoutPath)'),
        ('$capture.Finish(30000)', '$capture.Finish()'),
        ('($SharedDeadlineSeconds - $Deadline.Elapsed.TotalSeconds)', '(60 - $Deadline.Elapsed.TotalSeconds)'),
        ('if ($Deadline.Elapsed.TotalSeconds -ge $SharedDeadlineSeconds) {', 'if ($false) {'),
        ('$script:diagnosticPumpFinalizationAttempted = $true', '$script:diagnosticPumpFinalizationAttempted = $false'),
        ('$script:diagnosticTreeCleanupAttempted = $false\n    $script:diagnosticTreeCleanupConfirmed = $false\n    $script:diagnosticPumpFinalizationAttempted = $false',
         '$script:diagnosticTreeCleanupAttempted = $false\n    $null = $false\n    $script:diagnosticPumpFinalizationAttempted = $false'),
        ('if ($script:diagnosticPumpFinalizationAttempted) {', 'if ($false) {'),
        ('if ($capture -and $script:processSafeToCleanup -and $capture.Finished) {', 'if ($true) {'),
        ('try { $process.Dispose() } catch { }', '$null = $process'),
        ('if ($stage -eq \'acquisition\' -or $script:diagnosticStartupFailed -or -not $processSafeToCleanup) { exit 1 }', '$null = $true'),
        ('if (-not $processSafeToCleanup) {', 'if ($false) {'),
    )
    for original, replacement in mutations:
        require(original in probe, f'pump-finalization mutation fixture missing: {original}')
        mutated = probe.replace(original, replacement, 1)
        require(capture_finalization_violations(mutated),
                f'pump-finalization safety mutation was not rejected: {original}')

    cleanup_pattern = re.compile(r'if \(-not \$capture\.Finish\(30000\)\) \{.*?\}', re.S)
    cleanup_blocks = list(cleanup_pattern.finditer(probe))
    require(len(cleanup_blocks) == 3, 'expected three separately bounded cleanup pump waits')
    for index, match in enumerate(cleanup_blocks):
        block = match.group(0)
        for label, mutated_block in (
                ('cleanup safety flag', block.replace('$script:processSafeToCleanup = $false',
                                                       '$script:processSafeToCleanup = $true', 1)),
                ('cleanup failure throw', re.sub(r'\bthrow\b', '$null = $true', block, count=1))):
            require(mutated_block != block, f'cleanup pump mutation fixture missing: {label}')
            mutated = probe[:match.start()] + mutated_block + probe[match.end():]
            require(capture_finalization_violations(mutated),
                    f'pump cleanup wait {index + 1} mutation was not rejected: {label}')

    normal = re.search(r'if \(-not \$capture\.Finish\(\$remainingPumpWaitMs\)\) \{.*?\}', probe, re.S)
    require(normal is not None, 'normal completion must use remaining shared deadline for pump wait')
    for label, mutated_block in (
            ('normal cleanup safety flag', normal.group(0).replace('$script:processSafeToCleanup = $false',
                                                                   '$script:processSafeToCleanup = $true', 1)),
            ('normal cleanup failure throw', re.sub(r'\bthrow\b', '$null = $true', normal.group(0), count=1))):
        require(mutated_block != normal.group(0), f'normal pump mutation fixture missing: {label}')
        mutated = probe[:normal.start()] + mutated_block + probe[normal.end():]
        require(capture_finalization_violations(mutated),
                f'normal pump cleanup mutation was not rejected: {label}')


def include_diagnostic_violations(probe):
    errors = []
    staging = re.search(r'function Write-StagingIncludeDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    body = staging.group('body') if staging else ''
    metadata = re.search(r'function Write-ProjectIncludeMetadata\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    xml = metadata.group('body') if metadata else ''
    if not staging:
        errors.append('staging/include diagnostics must use a dedicated bounded function')
    if not re.search(r"Get-ChildItem -LiteralPath \$SourceDirectory -Directory -Filter 'oracle-probe-\*'", body):
        errors.append('extraction root must be resolved from oracle-probe-* child directories')
    if '$children.Count -ne 1' not in body:
        errors.append('extraction root must be unique and directly beneath source root')
    exact_parent_check = (
        'if ([System.IO.Path]::GetDirectoryName($extractionRoot) -ne '
        '(Resolve-Path -LiteralPath $SourceDirectory).Path) {'
    )
    if exact_parent_check not in body:
        errors.append('resolved extraction root must be checked as a direct child of the resolved source directory')
    expected_paths = ('EntisGLS4.07.03/EntisGLS3/erisalib/Include/eritypes.h',
                      'EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc')
    dependency_loop = re.search(
        r'foreach\s*\(\s*\$relativePath\s+in\s+@\((?P<items>.*?)\)\s*\)', body, re.S)
    if not dependency_loop:
        errors.append('dependency paths must be contained in a literal foreach array')
    else:
        items = dependency_loop.group('items')
        literals = re.findall(r"'([^']*)'", items)
        residue = re.sub(r"'[^']*'", '', items)
        if tuple(literals) != expected_paths or residue.strip(' \t\r\n,'):
            errors.append('staging diagnostic must check exactly the two approved dependency paths')
    if 'Test-Path -LiteralPath (Join-Path $extractionRoot $nativeRelativePath) -PathType Leaf' not in body:
        errors.append('dependency checks must use the resolved extraction child root')
    expected_projects = (
        'EntisGLS4.07.03/Makes/GLS4_VS2022/ESL_NEW/ESL_NEW.vcxproj',
        EXPECTED_GLS3_PROJECT,
    )
    project_loop = re.search(r'foreach\s*\(\s*\$project\s+in\s+@\((?P<items>.*?)\)\s*\)', body, re.S)
    if not project_loop:
        errors.append('project metadata inventory must use a literal exact-path list')
    else:
        items = project_loop.group('items')
        paths = tuple(re.findall(r"RelativePath\s*=\s*'([^']*)'", items))
        residue = re.sub(r"RelativePath\s*=\s*'[^']*'", '', items)
        names = tuple(re.findall(r"Name\s*=\s*'([^']*)'", items))
        residue = re.sub(r"Name\s*=\s*'[^']*'", '', residue)
        if paths != expected_projects or names != ('ESL_NEW.vcxproj', 'GLS3_VS2005.vcxproj') or re.sub(r"@\{|\}|,|;|\s", '', residue):
            errors.append('project metadata inventory must contain only the two exact approved paths and names')
    if 'Join-Path $extractionRoot $project.RelativePath.Replace' not in body:
        errors.append('approved project paths must resolve beneath the extraction root')
    if '$matches.Count -ne 1' not in body or '$matches[0].PSIsContainer' not in body:
        errors.append('missing, ambiguous, or non-file exact project paths must fail safely')
    if re.search(r'Select-Object\s+-First\s+1|Where-Object\s*\{\s*\$_.Name\s+-eq', body, re.I):
        errors.append('project selection must not choose an arbitrary filename match')
    if not metadata:
        errors.append('project metadata inventory must use a dedicated bounded parser')
    for token in ('$maxFileBytes = 1024 * 1024', '$maxRecords = 24', '$maxValueLength = 240',
                  '$maxOutputBytes = 4 * 1024', '$recordOutputLimit = $maxOutputBytes - 256',
                  '[System.Xml.DtdProcessing]::Prohibit',
                  '$settings.XmlResolver = $null', '$document.XmlResolver = $null',
                  '$document.Load($reader)', '$document.SelectNodes(', '$node.InnerText',
                  'Write-Status $record', 'GetByteCount($record)'):
        if token not in xml:
            errors.append(f'project XML diagnostics must retain {token!r}')
    reader_methods = re.findall(r'\$reader\s*\.\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(', xml, re.I)
    if [method.casefold() for method in reader_methods] != ['dispose']:
        errors.append('project XML diagnostics must not invoke XmlReader traversal/read methods; only Dispose() is allowed')
    xpath_call = f'$document.SelectNodes("{EXPECTED_INCLUDE_XPATH}")'
    if xpath_call not in xml:
        errors.append('project metadata DOM query must use the exact three-name local-name XPath')
    sanitizer = r"'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\u2028\u2029]'"
    if sanitizer not in xml:
        errors.append('project metadata values must strip C0, DEL/C1, and Unicode line/paragraph separators')
    ordered_steps = (
        r'^\s*\$value\s*=\s*\$node\.InnerText\s*$',
        r'^\s*\$value\s*=\s*\[regex\]::Replace\(\$value,\s*' + re.escape(sanitizer) + r",\s*''\)\s*$",
        r'^\s*\$value\s*=\s*\$value\s+-replace\s+' + re.escape(r"'[\r\n\t]+'") + r",\s*' '\s*$",
        r'^\s*if\s*\(\$value\.Length\s*-gt\s*\$maxValueLength\)\s*\{\s*\$value\s*=\s*\$value\.Substring\(0,\s*\$maxValueLength\)\s*\}\s*$',
        r'^\s*\$record\s*=\s*"Include metadata \(unevaluated\): project=\$ProjectName field=\$name value=\$value"\s*$',
        r'^\s*Write-Status \$record\s*$',
    )
    cursor = 0
    for step in ordered_steps:
        match = re.search(step, xml[cursor:], re.M)
        if not match:
            errors.append('metadata output must flow in order from InnerText through full sanitizer, replacements, 240-char cap, sanitized record, and Write-Status')
            break
        cursor += match.end()
    if '$relativePath = ' in body:
        errors.append('unexpected extraction-root path reassignment')
    if EXPECTED_GLS3_PROJECT not in body:
        errors.append('GLS3 metadata project path must match the exact VS2022 inventory path')
    if '$maxOutputBytes = 4 * 1024' not in xml or '24 records / 4 KiB' not in xml:
        errors.append('per-project metadata output cap must remain 4 KiB (8 KiB total)')
    if 'exists=$([bool]$exists)' not in body:
        errors.append('dependency diagnostics must report a Boolean existence result')
    exact_header = 'EntisGLS4.07.03/Cotopha/Include/common/esl/esl_object.h'
    if body.count(exact_header) != 1 or 'Test-Path -LiteralPath $cotophaHeaderPath -PathType Leaf' not in body:
        errors.append('staging diagnostics must emit a separate Boolean for the exact Cotopha header beneath the extraction root')
    if 'ReadOuterXml' in xml:
        errors.append('project XML diagnostics must not print source/XML contents')
    # Only fixed status strings and the bounded/sanitized record may flow to output.
    # Reject raw XML variables and property expressions, including direct InnerText/OuterXml.
    output_calls = re.findall(
        r'\b(Write-(?:Host|Status|Output|Information|Warning|Error|Verbose|Debug))\s+([^\r\n;]+)',
        xml, re.I)
    for helper, argument in output_calls:
        if re.search(r'\$(?:value|node|document|reader)\b|\.(?:InnerText|OuterXml)\b', argument, re.I):
            errors.append(f'raw XML-derived expression must not reach {helper}')
        if re.search(r'\$(?:file|xml|source)\b', argument, re.I):
            errors.append(f'project XML source must not reach {helper}')
    if not re.search(r'^\s*Write-Status \$record\s*$', xml, re.M):
        errors.append('bounded sanitized metadata records must use the Write-Status $record output path')
    if re.search(r'Write-(?:Host|Status|Output|Information|Warning|Error|Verbose|Debug)\s+\$(?!record\b)', xml, re.I):
        errors.append('metadata output variables must use only the bounded sanitized $record path or fixed messages')
    if 'Write-StagingIncludeDiagnostics -SourceDirectory $sourceRoot' not in probe:
        errors.append('bounded staging diagnostics must run before build/cleanup')
    for token in ("'/nologo'", "'/m:1'", "'/t:Build'", "'/p:Configuration=Release'", "'/p:Platform=Win32'"):
        if token not in probe:
            errors.append(f'actual MSBuild invocation must retain {token}')
    if re.search(r"\$arguments\s*=.*(?:/I|AdditionalIncludeDirectories)", probe, re.S):
        errors.append('diagnostics must not inject include/search paths into MSBuild arguments')
    evaluated = re.search(r'function Write-EvaluatedMsBuildDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    query = evaluated.group('body') if evaluated else ''
    runner = re.search(r'function Invoke-BoundedMsBuildDiagnostic\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    bounded = runner.group('body') if runner else ''
    if not evaluated or not runner:
        errors.append('evaluated project diagnostics must use dedicated functions')
    for token in ('-version', "[version]'17.8'", '-getProperty:IncludePath', '-getItem:ClCompile',
                  '/p:Configuration=Release', '/p:Platform=Win32', 'AdditionalIncludeDirectories',
                  'nonfatal', 'effective compiler search behavior, include resolution, or runtime parity'):
        if token not in query:
            errors.append(f'evaluated MSBuild diagnostics must retain {token!r}')
    if 'Stopwatch]::StartNew()' not in query or '-Deadline $deadline' not in query:
        errors.append('version check and evaluation query must share one deadline started before version checking')
    if not re.search(r'\$deadline\.Elapsed\.TotalSeconds\s*-ge\s*60', query):
        errors.append('the paired diagnostic shared deadline must be 60 seconds through parsing/setup completion')
    if query.count('-SharedDeadlineSeconds 60') != 3:
        errors.append('the 60-second budget must be passed to version, paired queries, and parser subprocesses')
    project_output = re.search(r'function Write-EvaluatedProjectOutputDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    if not project_output or re.search(r'Elapsed\.TotalSeconds\s*-ge\s*60|SharedDeadlineSeconds\s+60', project_output.group('body')):
        errors.append('project-output diagnostics must remain on the default 30-second budget')
    runner = re.search(r'function Invoke-BoundedMsBuildDiagnostic\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    runner_body = runner.group('body') if runner else ''
    if runner_body.count('Finish(30000)') != 3 or 'TimeoutSeconds 30' not in runner_body:
        errors.append('process-tree and pump cleanup caps must remain 30 seconds')
    version_match_at = query.find('$versionMatch = [regex]::Match')
    version_deadline_at = query.find('if ($deadline.Elapsed.TotalSeconds -ge 60)', version_match_at)
    version_success_at = query.find('if (-not $versionMatch.Success)', version_match_at)
    if version_match_at < 0 or version_deadline_at < 0 or version_success_at < 0 or version_deadline_at > version_success_at:
        errors.append('bounded in-memory version parsing must discard its result when the shared deadline expires')
    parser_write_at = query.find("'@ | Set-Content -LiteralPath $parserPath -Encoding utf8")
    parser_setup_deadline_at = query.find('if ($deadline.Elapsed.TotalSeconds -ge 60)', parser_write_at)
    parser_launch_at = query.find('$parserResult = Invoke-BoundedMsBuildDiagnostic', parser_write_at)
    if parser_write_at < 0 or parser_setup_deadline_at < 0 or parser_launch_at < 0 or parser_setup_deadline_at > parser_launch_at:
        errors.append('parser setup must stop nonfatally if the shared deadline expires before launching the parser')
    if 'raw = f.read(65537)' not in query or 'len(raw) > 65536' not in query or 'depth > 64' not in query:
        errors.append('JSON parser subprocess must enforce a 64-KiB input cap and nesting depth limit')
    if ('json.loads(text)' not in query or '-Deadline $deadline' not in query
            or '$parserOutputLimit = [Math]::Min(1024, 65536 - $usedBytes)' not in query
            or '-OutputLimit $parseLimit' not in query or '$usedBytes += $parserResult.Bytes' not in query):
        errors.append('JSON parsing must execute in bounded subprocesses under the shared deadline and remaining combined output cap')
    if re.search(r'\[System\.IO\.File\]::Read(?:AllText|AllBytes)\s*\(|ConvertFrom-Json', query):
        errors.append('deadline-owned diagnostic flow must not perform synchronous capture-file reads or inline JSON parsing')
    if '$versionText = $versionResult.StdoutText' not in query or '$parserResult.StdoutText' not in query:
        errors.append('version/parser summaries must come from bounded in-memory capture')
    if "^OK\\|(\\d{1,6})\\|(\\d{1,6})\\|([01])\\|([01])\\s*$" not in query:
        errors.append('parser output must be a bounded, fixed-shape summary before positive observations')
    if not re.search(r'\$parserResult\.Status\s*-ne\s*\'exit\'.*?\$parserResult\.ExitCode\s*-ne\s*0.*?nonfatal', query, re.S):
        errors.append('parser nonzero/timeout outcomes must be nonfatal and discard partial observations')
    if 'if ($version -lt [version]\'17.8\')' not in query:
        errors.append('evaluation-only query must be version-gated at MSBuild 17.8')
    if '-t:' in query or '/t:' in query or "'-getTargetResult" in query:
        errors.append('evaluated-state query must not request or execute a target')
    for token in ('$buildRoot', '[OracleBoundedCapture]::Start', '$OutputLimit', 'Get-DescendantProcessIds',
                  '$process.Kill($true)', 'Wait-ProcessTreeExit', '$capture.Finish(30000)'):
        if token not in bounded:
            errors.append(f'evaluation subprocess must preserve bounded private-output/process cleanup: {token!r}')
    for token in ('Task.Run', 'input.Read(buffer, 0, buffer.Length)',
                  'available = Math.Max(0, limit - Bytes)', 'if (keep != read) Overflow = true',
                  'output.Write(buffer, 0, keep)'):
        if token not in probe:
            errors.append(f'evaluation subprocess must enforce hard cap while streaming: {token!r}')
    if ('65536 - $usedBytes' not in query or '$usedBytes = $versionResult.Bytes' not in query
            or '$usedBytes += $result.Bytes' not in query or '$usedBytes += $parserResult.Bytes' not in query):
        errors.append('version, paired queries, and parser stdout/stderr must share one 64-KiB combined byte budget')
    if re.search(r'Get-Item.*\.Length|\$stdoutBytes|\$stderrBytes', bounded):
        errors.append('hard output cap must be enforced while streaming, not by polling file sizes')
    cleanup_failure = re.search(r'catch\s*\{(?P<body>.*?)\n\s*\}', query, re.S)
    if not cleanup_failure or 'if (-not $script:processSafeToCleanup -or $script:diagnosticStartupFailed) { throw }' not in cleanup_failure.group('body'):
        errors.append('process-tree cleanup and capture-startup safety failures must escape the nonfatal diagnostic catch')
    if not re.search(r'\$script:processSafeToCleanup = \$false.*?\$treeExited = Wait-ProcessTreeExit -RootProcess \$process -ChildIds \$childIds -TimeoutSeconds 30\s*if \(-not \$snapshotOk -or -not \$treeExited\) \{\s*throw \'MSBuild diagnostic process tree did not exit', bounded, re.S):
        errors.append('failed process-tree termination must leave cleanup unsafe and fail closed')
    actual_args = re.search(r'^\s*\$arguments\s*=\s*@\(([^\n]+)\)$', probe, re.M)
    expected_args = '@(("`"{0}`"" -f $target.FullName), \'/nologo\', \'/m:1\', \'/t:Build\', \'/p:Configuration=Release\', \'/p:Platform=Win32\', ("/p:OutDir=`"{0}`"" -f $outDir), ("/p:GLS3_HOME=`"{0}`"" -f $gls3Home))'
    if not actual_args or actual_args.group(1) != expected_args[2:-1]:
        errors.append('real ESL_NEW build arguments/target must remain exactly unchanged')
    if 'Write-EvaluatedMsBuildDiagnostics -MsBuildPath $msbuildPath -ProjectPath $targets[0].FullName -Gls3Home $gls3Home' not in probe:
        errors.append('evaluated state query must target the exact selected ESL_NEW project and same GLS3_HOME')
    if '("/p:GLS3_HOME=`"{0}`"" -f $gls3Home)' not in probe:
        errors.append('actual build must retain its pre-existing GLS3_HOME global argument')
    return errors


def strip_powershell_comments(source):
    """Remove PowerShell line/block comments while preserving quoted text."""
    output = []
    index = 0
    quote = None
    block_comment_depth = 0
    while index < len(source):
        if block_comment_depth:
            if source.startswith('<#', index):
                output.extend('  ')
                index += 2
                block_comment_depth += 1
            elif source.startswith('#>', index):
                output.extend('  ')
                index += 2
                block_comment_depth -= 1
            else:
                output.append('\n' if source[index] == '\n' else ' ')
                index += 1
            continue
        char = source[index]
        if quote == "'":
            output.append(char)
            if char == "'":
                if index + 1 < len(source) and source[index + 1] == "'":
                    output.append(source[index + 1])
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if quote == '\"':
            output.append(char)
            if char == '`' and index + 1 < len(source):
                output.append(source[index + 1])
                index += 2
                continue
            if char == '\"':
                quote = None
            index += 1
            continue
        if source.startswith('<#', index):
            output.extend('  ')
            index += 2
            block_comment_depth = 1
            continue
        if char == '#':
            while index < len(source) and source[index] != '\n':
                output.append(' ')
                index += 1
            continue
        if char in ('\"', "'"):
            quote = char
        output.append(char)
        index += 1
    return ''.join(output)


def solution_evidence_violations(probe):
    errors = []
    function = re.search(r'function Write-SolutionMembershipDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    body = strip_powershell_comments(function.group('body')) if function else ''
    exact = 'EntisGLS4.07.03/Makes/GLS4_VS2022/GLS4_VS2022.sln'
    if not function or body.count(exact) != 1:
        errors.append('solution evidence must inspect only the one exact indexed .sln path')
    resolved_assignment = body.find('$resolved = (Resolve-Path -LiteralPath $solutionPath -ErrorAction Stop).Path')
    containment = re.search(
        r'if\s*\(\s*-not\s+\$resolved\.StartsWith\(\s*\$extractionRoot\s*\+\s*'
        r'\[System\.IO\.Path\]::DirectorySeparatorChar\s*,\s*'
        r'\[System\.StringComparison\]::OrdinalIgnoreCase\s*\)\s*\)',
        body,
    )
    if (not containment or resolved_assignment < 0 or containment.start() < resolved_assignment):
        errors.append('resolved .sln path must be checked beneath the unique extraction child with a separator-bounded OrdinalIgnoreCase prefix')
    for token in ('$maxBytes = 256 * 1024', '$maxLines = 4096', '$buffer = [byte[]]::new($maxBytes + 1)',
                  '$stream.Read($buffer, $readCount, $buffer.Length - $readCount)', '$readCount -gt $maxBytes',
                  '$lines.Count -gt $maxLines', 'UTF8Encoding]::new($false, $true)',
                  '$lines.Count -gt 1 -and ($text.EndsWith("`n") -or $text.EndsWith("`r"))',
                  'project-declarations=$declarations', 'exact-ESL_NEW-membership=$membership',
                  "'ESL_NEW\\ESL_NEW.vcxproj'", 'OrdinalIgnoreCase', 'status=malformed', 'status=byte-cap', 'status=line-cap',
                  '[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}'):
        if token not in body:
            errors.append(f'solution evidence must retain bounded/sanitized contract token {token!r}')
    guid_pattern = r'\[0-9A-Fa-f\]\{8\}-\[0-9A-Fa-f\]\{4\}-\[0-9A-Fa-f\]\{4\}-\[0-9A-Fa-f\]\{4\}-\[0-9A-Fa-f\]\{12\}'
    if len(re.findall(guid_pattern, body)) != 2:
        errors.append('both solution declaration GUIDs must require canonical hexadecimal 8-4-4-4-12 groups')
    if re.search(r'Get-ChildItem.*-Recurse|Get-Content|Write-Status.*\$line|ReadAllBytes\(\$resolved\)|\$file\.Length\s*-gt\s*\$maxBytes', body):
        errors.append('solution evidence must not enumerate/emit raw contents or rely on unbounded/pre-read-size file access')
    if not re.search(r'while\s*\(\$readCount\s*-lt\s*\$buffer\.Length\).*?\$stream\.Read\(\$buffer,\s*\$readCount,\s*\$buffer\.Length\s*-\s*\$readCount\).*?\$readCount\s*\+=\s*\$read.*?if\s*\(\$readCount\s*-gt\s*\$maxBytes\)', body, re.S):
        errors.append('solution input must be hard-bounded to cap+1 bytes actually read and reject oversize input')
    if 'Write-SolutionMembershipDiagnostics -SourceDirectory $sourceRoot' not in probe:
        errors.append('exact solution evidence must run on the unique staging extraction')
    query = re.search(r'function Write-EvaluatedMsBuildDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    query_body = query.group('body') if query else ''
    if not query or "Name = 'baseline'" not in query_body or "Name = 'solutiondir'" not in query_body:
        errors.append('MSBuild evidence must execute paired baseline and SolutionDir evaluations')
    expected_base = ('$baseArgs = @(("`"{0}`"" -f $ProjectPath), \'-nologo\', \'/p:Configuration=Release\', '
                     '\'/p:Platform=Win32\', ("/p:GLS3_HOME=`"{0}`"" -f $Gls3Home), '
                     '\'-getProperty:IncludePath\', \'-getItem:ClCompile\')')
    if expected_base not in query_body or 'Args = ($baseArgs + ("/p:SolutionDir=`"{0}`"" -f $solutionDirArgument))' not in query_body:
        errors.append('paired query arguments must preserve exactly the existing globals and add only SolutionDir to the second evaluation')
    for token in ('/p:Configuration=Release', '/p:Platform=Win32', 'GLS3_HOME=',

                  '-getProperty:IncludePath', '-getItem:ClCompile',
                  'GetDirectoryName([System.IO.Path]::GetDirectoryName($ProjectPath))',
                  'DirectorySeparatorChar', '$solutionDirArgument', '/p:SolutionDir=', '65536 - $usedBytes',
                  '$usedBytes = $versionResult.Bytes', '$usedBytes += $result.Bytes', '$usedBytes += $parserResult.Bytes',
                  '$includePathHitChanged = ([int]$base[3].Value) -ne ([int]$withSolution[3].Value)',
                  '$additionalIncludeDirectoriesHitChanged = ([int]$base[4].Value) -ne ([int]$withSolution[4].Value)',
                  'IncludePath-hit-changed=$includePathHitChanged',
                  'AdditionalIncludeDirectories-hit-changed=$additionalIncludeDirectoriesHitChanged',
                  'paired result discarded'):
        if token not in query_body:
            errors.append(f'paired evaluation must retain {token!r}')
    if query_body.count('Invoke-BoundedMsBuildDiagnostic -FilePath $MsBuildPath -Arguments $variant.Args') != 1:
        errors.append('paired evaluations must use the single bounded invocation loop')
    if re.search(r'(?i)(?:^|[\'\"])(?:/t:|-t:)|-getTargetResult|Start-Process', query_body):
        errors.append('paired evaluation diagnostics must not request or execute targets')
    return errors


def synthetic_solution_and_evaluation_regression(probe):
    require(not solution_evidence_violations(probe), '; '.join(solution_evidence_violations(probe)))
    exact_path = 'ESL_NEW\\ESL_NEW.vcxproj'
    def parse_solution(text, byte_cap=256 * 1024, line_cap=4096):
        raw = text.encode('utf-8')
        if len(raw) > byte_cap: return ('byte-cap', None, None)
        lines = text.splitlines()
        if len(lines) > line_cap: return ('line-cap', None, None)
        count = 0
        found = False
        pattern = re.compile(r'^\s*Project\("\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}"\)\s*=\s*"[^"]*"\s*,\s*"([^"]+)"\s*,\s*"\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}"\s*$')
        for line in lines:
            if re.match(r'^\s*Project\s*\(', line):
                match = pattern.match(line)
                if not match: return ('malformed', None, None)
                count += 1
                found |= match.group(1).replace('/', '\\').casefold() == exact_path.casefold()
        return ('ok', count, found)
    guid = '{01234567-89AB-CDEF-0123-456789ABCDEF}'
    def declaration(path): return f'Project("{guid}") = "x", "{path}", "{guid}"'
    require(parse_solution(declaration(exact_path)) == ('ok', 1, True), 'exact ESL_NEW membership fixture must match')
    require(parse_solution(declaration('other\\ESL_NEW.vcxproj')) == ('ok', 1, False), 'nonmatching ESL_NEW path must not match')
    require(parse_solution('Project("broken") =') == ('malformed', None, None), 'malformed declaration must fail closed')
    hyphen_guid = '{------------------------------------}'
    require(parse_solution(f'Project("{hyphen_guid}") = "x", "{exact_path}", "{guid}"') == ('malformed', None, None),
            '36-hyphen GUID declaration must fail closed')
    malformed_group_guid = '{0123456789-ABC-DEF-0123-456789ABCDEF}'
    require(parse_solution(f'Project("{malformed_group_guid}") = "x", "{exact_path}", "{guid}"') == ('malformed', None, None),
            'noncanonical declaration GUID grouping must fail closed')
    require(parse_solution(f'Project("{guid}") = "x", "{exact_path}", "{hyphen_guid}"') == ('malformed', None, None),
            'noncanonical project GUID grouping must fail closed')
    require(parse_solution('x' * 20, byte_cap=10)[0] == 'byte-cap', 'solution byte cap fixture must reject oversize')
    require(parse_solution('a\nb\nc', line_cap=2)[0] == 'line-cap', 'solution line cap fixture must reject excess lines')
    def parse_eval(output):
        match = re.fullmatch(r'OK\|(\d{1,6})\|(\d{1,6})\|([01])\|([01])\s*', output)
        return tuple(match.groups()) if match else None
    baseline = parse_eval('OK|1|0|0|0')
    hit = parse_eval('OK|1|1|1|0')
    unchanged = parse_eval('OK|1|0|0|0')
    require(baseline and hit and baseline[2] != hit[2], 'include-hit-change fixture must be represented')
    require(baseline and unchanged and baseline[2] == unchanged[2], 'include-hit-no-change fixture must be represented')
    for failure in ('timeout', 'overflow', 'parse-failure', 'bad-output'):
        require(parse_eval(failure) is None, f'{failure} fixture must discard parsed observations')
    for original, replacement in (('$maxBytes = 256 * 1024', '$maxBytes = 512 * 1024'),
                                  ('$maxLines = 4096', '$maxLines = 99999'),
                                  ('if (-not $resolved.StartsWith($extractionRoot + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) {',
                                   'if ($false) {'),
                                  ("Name = 'solutiondir'", "Name = 'baseline'"),
                                  ('-getItem:ClCompile', '/t:Build')):
        require(original in probe, f'solution/evaluation mutation fixture missing: {original}')
        require(solution_evidence_violations(probe.replace(original, replacement, 1)),
                f'solution/evaluation mutation not rejected: {original}')
    hit_change_mutations = (
        ('$includePathHitChanged = ([int]$base[3].Value) -ne ([int]$withSolution[3].Value)',
         '$includePathHitChanged = ([int]$base[3].Value) -eq ([int]$withSolution[3].Value)'),
        ('$additionalIncludeDirectoriesHitChanged = ([int]$base[4].Value) -ne ([int]$withSolution[4].Value)',
         '$additionalIncludeDirectoriesHitChanged = ([int]$base[4].Value) -eq ([int]$withSolution[4].Value)'),
        ('IncludePath-hit-changed=$includePathHitChanged', 'IncludePath-hit-changed=$false'),
        ('AdditionalIncludeDirectories-hit-changed=$additionalIncludeDirectoriesHitChanged',
         'AdditionalIncludeDirectories-hit-changed=$false'),
    )
    for original, replacement in hit_change_mutations:
        require(original in probe, f'hit-change mutation fixture missing: {original}')
        require(solution_evidence_violations(probe.replace(original, replacement, 1)),
                f'hit-change calculation/output mutation not rejected: {original}')
    containment_block = (
        '    if (-not $resolved.StartsWith($extractionRoot + [System.IO.Path]::DirectorySeparatorChar, '
        '[System.StringComparison]::OrdinalIgnoreCase)) {\n'
        "        throw 'Exact solution path must remain beneath the unique extraction child.'\n"
        '    }'
    )
    require(containment_block in probe, 'exact containment block mutation fixture missing')
    line_commented = '\n'.join('#' + line for line in containment_block.splitlines())
    block_commented = '<#\n' + containment_block + '\n#>'
    nested_block_commented = (
        '<#\n'
        'outer comment starts\n'
        '<# nested comment before containment #>\n'
        + containment_block + '\n'
        '#>'
    )
    for label, commented in (('line comment', line_commented),
                              ('block comment', block_commented),
                              ('nested block comment', nested_block_commented)):
        mutated = probe.replace(containment_block, commented, 1)
        require(mutated != probe and solution_evidence_violations(mutated),
                f'{label} containment check was not rejected')


def project_output_violations(probe):
    errors = []
    function = re.search(r'function Write-EvaluatedProjectOutputDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    body = function.group('body') if function else ''
    if not function:
        return ['bounded output metadata query must use a dedicated function']
    expected = (
        ('ESL_NEW', 'EntisGLS4.07.03\\Makes\\GLS4_VS2022\\ESL_NEW\\ESL_NEW.vcxproj'),
        ('GLS3_VS2005', 'EntisGLS4.07.03\\Makes\\GLS4_VS2022\\GLS3_VS2005\\GLS3_VS2005.vcxproj'),
        ('GLS4_OpenGL', 'EntisGLS4.07.03\\Makes\\GLS4_VS2022\\GLS4_OpenGL\\GLS4_OpenGL.vcxproj'),
    )
    projects_block = re.search(r'^\s*\$projects\s*=\s*@\((?P<items>.*?)^\s*\)', body, re.M | re.S)
    if not projects_block:
        errors.append('output query must declare its project candidates in an inspectable literal array')
    else:
        items = projects_block.group('items')
        candidates = tuple(re.findall(
            r"@\{\s*Id\s*=\s*'([^']*)'\s*;\s*RelativePath\s*=\s*'([^']*)'\s*\}", items))
        residue = re.sub(r"@\{\s*Id\s*=\s*'[^']*'\s*;\s*RelativePath\s*=\s*'[^']*'\s*\}", '', items)
        if candidates != expected or re.sub(r'[,;\s]', '', residue):
            errors.append('output query must contain exactly the three approved project IDs and paths in order')
    expected_query_args = ("$queryArgs = @(('\"{0}\"' -f $path), '-nologo', '/p:Configuration=Release', "
                           "'/p:Platform=Win32', ('/p:GLS3_HOME=\"{0}\"' -f $Gls3Home), "
                           "'-getProperty:ConfigurationType,TargetName,OutDir')")
    if expected_query_args not in body:
        errors.append('each evaluated project query must retain the exact Release, Win32, and GLS3_HOME global arguments')
    version_gate = "[version]$versionMatch.Groups[1].Value -lt [version]'17.8'"
    if version_gate not in body:
        errors.append('output metadata queries must be gated on MSBuild version 17.8 or newer')
    for token in ("'-nologo', '-version'", "'/p:Configuration=Release'", "'/p:Platform=Win32'",
                  "'-getProperty:ConfigurationType,TargetName,OutDir'", '$Gls3Home',
                  "[version]'17.8'", 'Stopwatch]::StartNew()', '65536 - $usedBytes',
                  '-OutputLimit $remaining', '$deadline.Elapsed.TotalSeconds -ge 30',
                  "'application'", "'dynamic-library'", "'static-library'", "'absolute'", "'relative'",
                  "'unavailable'", 'json.loads(', 'stream.read(65537)', 'len(raw) <= 65536'):
        if token not in body:
            errors.append(f'output metadata query must retain {token!r}')
    if re.search(r'(?i)(?:^|[\'\"])(?:/t:|-t:)|-getTargetResult|Start-Process', body):
        errors.append('output metadata query must not execute or request a target')
    if re.search(r'Write-Status[^\n]*(?:\$props\[|\$query\.StdoutText|\$raw\b)', body, re.I):
        errors.append('raw output properties must not be emitted')
    if 'Write-EvaluatedProjectOutputDiagnostics -MsBuildPath $msbuildPath -ExtractionRoot $extractionRoot -Gls3Home $gls3Home' not in probe:
        errors.append('bounded output metadata query must run with the resolved extraction root and GLS3_HOME')
    if "-getProperty:ConfigurationType,TargetName,OutDir" in body and 'TargetExt' in body:
        errors.append('unconfirmed TargetExt query must not be added')
    if (not re.search(r'if \(\$parsed\.Status -ne \'exit\'.*?foreach \(\$project in \$projects\).*?status=unavailable', body, re.S)
            or "($projectIds -join ',') -ne 'ESL_NEW,GLS3_VS2005,GLS4_OpenGL'" not in body):
        errors.append('parser/query failure must discard partial results and validate all three unique project identifiers')
    return errors


def synthetic_project_output_parser_regression(probe):
    """Extract and execute the exact embedded production parser with synthetic JSON."""
    body_match = re.search(r'function Write-EvaluatedProjectOutputDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
    require(body_match is not None, 'bounded output metadata parser function missing')
    body = body_match.group('body')
    require('ConfigurationType,TargetName,OutDir' in body and 'TargetExt' not in body,
            'output query contract must request only the three confirmed evaluated properties')
    parser_match = re.search(r"(?ms)^\s*@'\n(?P<script>.*?)\n'@ \| Set-Content -LiteralPath \$parserPath -Encoding utf8", body)
    require(parser_match is not None, 'embedded production Python parser here-doc missing')
    require(not project_output_violations(probe), '; '.join(project_output_violations(probe)))

    with tempfile.TemporaryDirectory(prefix='oracle-project-parser-') as temp_dir:
        root = Path(temp_dir)
        parser_path = root / 'production-parser.py'
        parser_path.write_text(parser_match.group('script') + '\n', encoding='utf-8')
        fixtures = [
            ('ESL_NEW', 'ok', {'Properties': {'ConfigurationType': 'Application', 'TargetName': 'app.exe',
                                                'OutDir': r'C:\runner\_temp\secret-output'}}),
            ('GLS3_VS2005', 'ok', {'Properties': {'ConfigurationType': 'MysteryType', 'TargetName': 'lib',
                                                   'OutDir': r'out\release'}}),
            ('GLS4_OpenGL', 'ok', {'Properties': {'ConfigurationType': 'StaticLibrary', 'TargetName': 'bad/name',
                                                    'OutDir': r'D:\private\path'}}),
            ('ESL_NEW', 'ok', {'Properties': {'ConfigurationType': 'StaticLibrary', 'TargetName': 'missing-outdir'}}),
            ('GLS3_VS2005', 'query-unavailable', {'Properties': {'ConfigurationType': 'Application',
                                                                   'TargetName': 'secret-target', 'OutDir': 'secret-path'}}),
            ('GLS4_OpenGL', 'ok', '{ invalid json'),
            ('ESL_NEW', 'ok', {'oversize': 'x' * 70000}),
        ]
        args = ['-B', str(parser_path)]
        expected_parts = [
            ('ESL_NEW', 'ok', 'application', 'valid', 'unavailable', 'absolute'),
            ('GLS3_VS2005', 'ok', 'other', 'valid', 'unavailable', 'relative'),
            ('GLS4_OpenGL', 'ok', 'static-library', 'invalid', 'unavailable', 'absolute'),
            ('ESL_NEW', 'incomplete', 'unavailable', 'unavailable', 'unavailable', 'unavailable'),
            ('GLS3_VS2005', 'query-unavailable', 'unavailable', 'unavailable', 'unavailable', 'unavailable'),
            ('GLS4_OpenGL', 'incomplete', 'unavailable', 'unavailable', 'unavailable', 'unavailable'),
            ('ESL_NEW', 'incomplete', 'unavailable', 'unavailable', 'unavailable', 'unavailable'),
        ]
        for index, (project_id, status, fixture) in enumerate(fixtures):
            fixture_path = root / f'fixture-{index}.json'
            if isinstance(fixture, dict):
                fixture_path.write_text(json.dumps(fixture), encoding='utf-8')
            else:
                fixture_path.write_text(fixture, encoding='utf-8')
            args.extend((project_id, status, str(fixture_path)))
        completed = subprocess.run([sys.executable, *args], capture_output=True, text=True,
                                   timeout=5, check=False)
        require(completed.returncode == 0, f'extracted production parser failed: {completed.stderr[:1000]}')
        lines = completed.stdout.splitlines()
        require(len(lines) == len(expected_parts), 'production parser must emit one bounded row per fixture')
        for line, expected in zip(lines, expected_parts):
            require(line == ('Project output metadata: project=%s status=%s type=%s target-name=%s extension=%s outdir=%s' % expected),
                    f'production parser classification mismatch: {line!r}')
        for secret in ('secret-output', 'secret-target', 'secret-path', str(root), 'app.exe', 'bad/name'):
            require(secret not in completed.stdout, f'raw property/path leaked to parser stdout: {secret!r}')

    mutations = (
        ("Id = 'ESL_NEW'; RelativePath = 'EntisGLS4.07.03\\Makes\\GLS4_VS2022\\ESL_NEW\\ESL_NEW.vcxproj'",
         "Id = 'ESL_NEW'; RelativePath = 'Elsewhere\\ESL_NEW.vcxproj'"),
        ('-getProperty:ConfigurationType,TargetName,OutDir', '-getProperty:ConfigurationType,TargetName'),
        ('65536 - $usedBytes', '999999999 - $usedBytes'),
        ("'-getProperty:ConfigurationType,TargetName,OutDir')", "'-getProperty:ConfigurationType,TargetName,OutDir', '/t:Build')"),
        ("'/p:Configuration=Release'", "'/p:Configuration=Debug'"),
        ("'/p:Platform=Win32'", "'/p:Platform=x64'"),
        ("('/p:GLS3_HOME=\"{0}\"' -f $Gls3Home)", "('/p:OTHER_HOME=\"{0}\"' -f $Gls3Home)"),
        ("[version]$versionMatch.Groups[1].Value -lt [version]'17.8'",
         "[version]$versionMatch.Groups[1].Value -lt [version]'17.7'"),
    )
    for original, replacement in mutations:
        current_body = re.search(r'function Write-EvaluatedProjectOutputDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
        require(current_body is not None and original in current_body.group('body'),
                f'output metadata mutation fixture missing: {original}')
        changed_body = current_body.group('body').replace(
            original, replacement, -1 if original == '65536 - $usedBytes' else 1)
        mutated = probe[:current_body.start('body')] + changed_body + probe[current_body.end('body'):]
        require(project_output_violations(mutated),
                f'output metadata structural mutation was not rejected: {original}')

    # Explicit deletions prove each required global argument and the version
    # comparison is enforced, rather than merely rejecting alternate values.
    removal_mutations = (
        ("'/p:Configuration=Release', ", ''),
        ("'/p:Platform=Win32', ", ''),
        ("('/p:GLS3_HOME=\"{0}\"' -f $Gls3Home), ", ''),
        (" -or [version]$versionMatch.Groups[1].Value -lt [version]'17.8'", ''),
    )
    for original, replacement in removal_mutations:
        current_body = re.search(r'function Write-EvaluatedProjectOutputDiagnostics\b(?P<body>.*?)(?=\nfunction )', probe, re.S)
        require(current_body is not None and original in current_body.group('body'),
                f'output metadata removal mutation fixture missing: {original}')
        changed_body = current_body.group('body').replace(original, replacement, 1)
        require(changed_body != current_body.group('body'),
                f'output metadata removal mutation made no change: {original}')
        mutated = probe[:current_body.start('body')] + changed_body + probe[current_body.end('body'):]
        require(project_output_violations(mutated),
                f'output metadata removal mutation was not rejected: {original}')

    approved_gls3 = ("        @{ Id = 'GLS3_VS2005'; RelativePath = "
                     "'EntisGLS4.07.03\\Makes\\GLS4_VS2022\\GLS3_VS2005\\GLS3_VS2005.vcxproj' },\n")
    fourth_candidate = ("        @{ Id = 'UNAPPROVED'; RelativePath = "
                       "'EntisGLS4.07.03\\Makes\\GLS4_VS2022\\UNAPPROVED\\UNAPPROVED.vcxproj' },\n")
    require(approved_gls3 in probe, 'fourth-project mutation insertion point missing')
    injected = probe.replace(approved_gls3, approved_gls3 + fourth_candidate, 1)
    require(project_output_violations(injected),
            'output metadata structural guard accepted an injected fourth project candidate')


def synthetic_adjacent_xml_regression():

    # Synthetic-only fixture: namespaced adjacent elements exercise the same
    # local-name allowlist contract as the PowerShell XPath.
    import xml.etree.ElementTree as ET

    document = ET.fromstring(
        '<msb:Project xmlns:msb="urn:example:msbuild"><msb:PropertyGroup>'
        '<msb:IncludePath>one</msb:IncludePath>'
        '<msb:AdditionalIncludeDirectories>two</msb:AdditionalIncludeDirectories>'
        '<msb:Unrelated>ignore</msb:Unrelated>'
        '</msb:PropertyGroup></msb:Project>'
    )
    allowed_local_names = set(re.findall(r"local-name\(\)='([^']+)'", EXPECTED_INCLUDE_XPATH))
    require(allowed_local_names == {'IncludePath', 'AdditionalIncludeDirectories', 'IncludePaths'},
            'synthetic fixture allowlist must stay aligned with the exact PowerShell XPath')
    selected = [node.tag.rsplit('}', 1)[-1] for node in document.iter()
                if node.tag.rsplit('}', 1)[-1] in allowed_local_names]
    require(selected == ['IncludePath', 'AdditionalIncludeDirectories'],
            'synthetic namespaced adjacent include metadata elements must both be selected by local name')


def main():
    synthetic_adjacent_xml_regression()
    workflow = WORKFLOW.read_text(encoding='utf-8')
    scope = SCOPE.read_text(encoding='utf-8')
    probe = PROBE.read_text(encoding='utf-8')
    source_probe = (ROOT / 'godot_port/tools/oracle_remote_zip_probe.py').read_text(encoding='utf-8')
    primrose = PRIMROSE.read_text(encoding='utf-8')

    require('("/p:OutDir=`"{0}`"" -f $outDir)' in probe,
            'MSBuild OutDir must be quoted without a trailing backslash so paths with spaces remain supported')
    require(not re.search(r'/p:OutDir=`"\{0\}\\`"', probe),
            'MSBuild OutDir must not end in a backslash immediately before its closing quote')
    require('options: [quick-guards, full-regression, oracle-probe, oracle-runtime-inventory, oracle-primrose-inspect]' in workflow,
            'manual choice must expose distinct Oracle inventory and Primrose inspection modes')
    require("run_oracle_probe: ${{ steps.select.outputs.run_oracle_probe }}" in workflow
            and "run_oracle_inventory: ${{ steps.select.outputs.run_oracle_inventory }}" in workflow
            and "run_primrose_inspect: ${{ steps.select.outputs.run_primrose_inspect }}" in workflow,
            'scope job must export each explicitly selected Oracle mode')
    require("if: needs.scope.outputs.run_oracle_probe == 'true' || needs.scope.outputs.run_oracle_inventory == 'true' || needs.scope.outputs.run_primrose_inspect == 'true'" in workflow,
            'shared Windows Oracle job must require one explicitly selected mode')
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
    require('oracle-probe)' in scope and 'oracle-runtime-inventory)' in scope and 'oracle-primrose-inspect)' in scope,
            'Oracle modes must be explicit and cannot be hardcoded by event path')
    dispatch = scope.split('workflow_dispatch)', 1)[1].split('pull_request)', 1)[0]
    require('oracle-probe)' in dispatch and 'run_oracle_probe=true' in dispatch
            and 'oracle-runtime-inventory)' in dispatch and 'run_oracle_inventory=true' in dispatch
            and 'oracle-primrose-inspect)' in dispatch and 'run_primrose_inspect=true' in dispatch,
            'only workflow_dispatch may select Oracle modes')
    ordinary = scope.split('if [[ "$event_name" != workflow_dispatch ]]', 1)[1]
    require(not re.search(r'^\s*run_oracle_(?:probe|inventory)=true\s*$', ordinary, re.M)
            and not re.search(r'^\s*run_primrose_inspect=true\s*$', ordinary, re.M),
            'push/PR changed-file logic must not select Oracle modes')
    require('RUN_ORACLE_PROBE' in workflow and 'RUN_ORACLE_INVENTORY' in workflow
            and 'RUN_PRIMROSE_INSPECT' in workflow and 'ORACLE_PROBE_RESULT' in workflow,
            'aggregate result must validate selected Oracle modes')
    require('RUN_ORACLE_INVENTORY" == true' in workflow and 'RUN_ORACLE_PROBE" == true' in workflow
            and 'RUN_PRIMROSE_INSPECT" == true' in workflow,
            'aggregate result must fail the shared job when any Oracle mode is selected')
    require('finally {' in probe and 'Remove-Item -LiteralPath $root -Recurse -Force' in probe,
            'extraction/build cleanup must run in finally')
    require('Never' not in probe and 'Start-Process' in probe and 'WaitForExit(480000)' in probe,
            'build must be bounded and source probe must not launch SDK executables')
    require('oracle_remote_zip_probe.py' in probe and '--destination $sourceRoot' in probe,
            'probe must use the reviewed fixed-URL range reader')
    require('oracle_primrose_inspect_smoke.py' in workflow and 'oracle_primrose_inspect.py' in workflow,
            'Primrose mode must run loopback tests and the inspector')
    require('URL = "https://www.entis.jp/gls/bin/Primrose2.07.02.zip"' in primrose
            and 'MAX_DOWNLOAD = 20 * 1024 * 1024' in primrose and 'MAX_SECONDS = 120' in primrose,
            'Primrose downloader must use fixed URL and hard byte/time bounds')
    require('redirect rejected' in primrose and 'truncated download' in primrose
            and 'finally:' in primrose and 'shutil.rmtree(root' in primrose,
            'Primrose inspection must reject redirect/truncation and clean temporary files')
    require('safe_member(name)' in primrose and 'MAX_CANDIDATES = 4' in primrose
            and 'MAX_MEMBER_UNCOMPRESSED = 24 * 1024 * 1024' in primrose
            and 'MAX_CANDIDATE_TOTAL = 48 * 1024 * 1024' in primrose
            and 'MAX_EXTRACTED_TOTAL = 64 * 1024 * 1024' in primrose
            and 'MAX_PE_READ' in primrose
            and 'for candidate_index, candidate in enumerate(candidates, 1)' in primrose
            and 'candidate_total += len(block)' in primrose
            and 'candidate_total > MAX_CANDIDATE_TOTAL' in primrose
            and 'candidates[0]' not in primrose and 'subprocess' not in primrose,
            'Primrose ZIP paths/candidates/extraction/PE reads must be bounded and every candidate inspected without execution')
    require(primrose.index('_zip_directory_bounds(archive_path)') < primrose.index('archive.infolist()')
            and 'cdir_size > MAX_CDIR' in primrose and 'count > MAX_ENTRIES' in primrose
            and 'len(infos) != declared_count' in primrose,
            'Primrose ZIP count and central-directory size must be checked before infolist materialization')
    require('unicodedata.category(ch)' in primrose and 'name.endswith("/")' in primrose
            and 'PE_VERSIONINFO_VS_FIXEDFILEINFO' in primrose
            and 'VS_VERSION_INFO' in primrose and 'rva_offset(data_rva, data_size)' in primrose
            and 'stream.read(size)' in primrose,
            'Primrose paths must reject terminal controls while PE versions must come from bounded VERSIONINFO resources')
    primrose_tests = (ROOT / 'godot_port/tests/oracle_primrose_inspect_smoke.py').read_text(encoding='utf-8')
    for token in ('MAX_ENTRIES + 1', 'MAX_CDIR + 1', 'fake_signature=True', '"docs/"',
                  'bad\\\\nname.txt', 'exact extraction cap must be accepted',
                  'x86_64/Primrose2.exe', 'MAX_CANDIDATE_TOTAL', 'candidate aggregate',
                  'candidate count', 'shown + omitted == len(near_cap)'):
        require(token in primrose_tests, f'Primrose synthetic regression missing {token!r}')
    require('if: needs.scope.outputs.run_oracle_inventory == \'true\'' in workflow
            and 'python -B godot_port/tools/oracle_remote_zip_probe.py --runtime-inventory' in workflow
            and 'if: needs.scope.outputs.run_oracle_probe == \'true\'' in workflow,
            'inventory must run the metadata-only listing and gate the source/MSBuild probe to oracle-probe only')
    runtime_scan = re.search(r'def _runtime_candidates\(entries\):(?P<body>.*?)(?=\ndef _safe_member)', source_probe, re.S)
    require(runtime_scan is not None and '_safe_member(info)' in runtime_scan.group('body')
            and 'MAX_RUNTIME_CANDIDATES' in runtime_scan.group('body')
            and 'MAX_RUNTIME_CANDIDATE_OUTPUT' in runtime_scan.group('body')
            and "'.exe'" in runtime_scan.group('body') and "'.dll'" in runtime_scan.group('body'),
            'runtime inventory must safely filter and bound suffix candidates')
    require(not any(token in runtime_scan.group('body') for token in ('zf.open(', '.open(', 'extract(')),
            'runtime inventory candidate summary must never open or extract member payloads')
    inventory_method = re.search(r'def runtime_inventory\(self\):(?P<body>.*?)(?=\n    def extract\()', source_probe, re.S)
    require(inventory_method is not None and 'infolist()' in inventory_method.group('body')
            and 'ZipFile(_RangeFile(self)' in inventory_method.group('body')
            and 'received_bytes' in inventory_method.group('body')
            and 'extract(' not in inventory_method.group('body'),
            'inventory operation must parse bounded central-directory metadata and report transfer totals only')
    require('metadata-only parsing/no member extraction' in (ROOT / 'godot_port/docs/oracle-ci-probe.md').read_text(encoding='utf-8')
            and 'may include physically transferred payload bytes' in (ROOT / 'godot_port/docs/oracle-ci-probe.md').read_text(encoding='utf-8'),
            'Oracle docs must state inventory limits and permit aligned-range payload overfetch')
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
    require('DEPENDENCY_BASENAMES = frozenset(("eritypes.h", "experi.inc", "esl_object.h"))' in source_probe
            and 'MAX_DEPENDENCY_CANDIDATE_PATHS = 16' in source_probe
            and 'MAX_DEPENDENCY_CANDIDATE_OUTPUT = 4 * 1024' in source_probe,
            'dependency index search names and strict count/output caps must remain exact')
    dependency_scan = re.search(r'def _dependency_candidates\(entries\):(?P<body>.*?)(?=\ndef _safe_member)', source_probe, re.S)
    require(dependency_scan is not None
            and 'info.filename.replace("\\\\", "/").rsplit("/", 1)[-1].casefold()' in dependency_scan.group('body')
            and '_safe_member(info)' in dependency_scan.group('body')
            and 'dependency_candidate_path=' in dependency_scan.group('body')
            and 'MAX_DEPENDENCY_CANDIDATE_OUTPUT' in dependency_scan.group('body')
            and "esl_object.h={counts['esl_object.h']}" in dependency_scan.group('body'),
            'dependency report must be case-insensitive, path-only, and byte/count bounded')
    require(not any(token in dependency_scan.group('body') for token in ('zf.open(', '.open(', 'extract(')),
            'dependency discovery must inspect paths only and never open/extract candidate payloads')
    require('dependency_candidates' in source_probe and '"dependency_candidates": dependency_candidates' in source_probe,
            'dependency report must be returned by the probe')
    require("dependency_candidates|dependency_candidate_path=" in probe,
            'hosted log/summary must forward bounded dependency paths and counts')
    require('dependency_candidates total=25' in
            (ROOT / 'godot_port/tests/oracle_remote_zip_probe_smoke.py').read_text(encoding='utf-8')
            and 'esl_object.h=1' in (ROOT / 'godot_port/tests/oracle_remote_zip_probe_smoke.py').read_text(encoding='utf-8')
            and 'Elsewhere/ESL/Include/esl/ESL_OBJECT.H' in (ROOT / 'godot_port/tests/oracle_remote_zip_probe_smoke.py').read_text(encoding='utf-8'),
            'loopback suite must verify bounded case-insensitive esl_object.h path discovery and counts')
    synthetic_solution_and_evaluation_regression(probe)
    synthetic_capture_initialization_failure_regression(probe)
    synthetic_capture_finalization_regression(probe)
    synthetic_project_output_parser_regression(probe)
    violations = (project_output_violations(probe) + probe_violations(probe) + diagnostic_violations(probe)
                  + capture_startup_violations(probe) + capture_finalization_violations(probe)
                  + include_diagnostic_violations(probe) + gls3_build_violations(probe)
                  + candidate_build_violations(probe) + solution_evidence_violations(probe))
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

    gls3_mutations = (
        (r"'EntisGLS4.07.03\EntisGLS3'", r"'EntisGLS4.07.03\OtherRoot'"),
        ('GetRelativePath($extractionRoot, $gls3Home)', 'GetRelativePath($SourceDirectory, $gls3Home)'),
        ("$relativeGls3Home -eq '..' -or\n        $relativeGls3Home.StartsWith(\"..$([System.IO.Path]::DirectorySeparatorChar)\", [System.StringComparison]::OrdinalIgnoreCase)", '$false'),
        ("$relativeGls3Home -eq ''", '$false'),
        ("$relativeGls3Home -eq '.'", '$false'),
        ("$relativeGls3Home -eq '..'", '$false'),
        ('$relativeGls3Home.StartsWith("..$([System.IO.Path]::DirectorySeparatorChar)", [System.StringComparison]::OrdinalIgnoreCase)', '$false'),
        ('Test-Path -LiteralPath $gls3HomeCandidate -PathType Container', 'Test-Path -LiteralPath $gls3HomeCandidate -PathType Leaf'),
        ('("/p:GLS3_HOME=`"{0}`"" -f $gls3Home)', '("/p:GLS3_ROOT=`"{0}`"" -f $gls3Home)'),
        ('$targets = @($projects | Where-Object { $_.FullName -eq $eslNewProjectPath })', '$targets = @($solutions) + @($projects | Select-Object -First 2)'),
        ('$targets.Count -ne 1', '$targets.Count -lt 0'),
    )
    for original, mutated in gls3_mutations:
        require(original in probe, f'GLS3 build mutation fixture not found: {original}')
        require(gls3_build_violations(probe.replace(original, mutated, 1)),
                f'GLS3 build mutation was not rejected: {original}')

    # Mutations prove the staged candidate guard rejects broadened paths and weakened isolation.
    candidate_mutations = (
        ("'EntisGLS4.07.03\\Cotopha\\Include\\common'", "'EntisGLS4.07.03\\Cotopha\\Include'"),
        ('GetRelativePath($extractionRoot, $resolvedCandidate)', 'GetRelativePath($SourceDirectory, $resolvedCandidate)'),
        ("-Environment @{ INCLUDE = $candidateInclude }", "-Environment @{ PATH = $candidateInclude }"),
        ("(Get-Command Start-Process).Parameters.ContainsKey('Environment')", '$true'),
        ('[System.IO.Path]::PathSeparator', '[System.IO.Path]::DirectorySeparatorChar'),
        ("$variant = if ($attempt -eq 1) { 'baseline' } else { 'candidate' }", "$variant = 'candidate'"),
        ("                    $candidateReason = 'candidate-setup-or-launch-failed'", "                    $candidateReason = $_.Exception.Message"),
        ("$candidateReason = 'staged-candidate-validation-error'", "$candidateReason = 'staged-candidate-containment-invalid'"),
        ('for ($attempt = 1; $attempt -le 2; $attempt++)', 'for ($attempt = 1; $attempt -le 3; $attempt++)'),
        ('if ($attempt -eq 1) {\n                $process = Start-Process', 'if ($attempt -eq 1) {\n                [System.Environment]::SetEnvironmentVariable(\'INCLUDE\', $candidateInclude, \'Process\')\n                $process = Start-Process'),
        ('$process = $null\n            $nextAttempt = $buildAttempts + 1', '$process = $process\n            $nextAttempt = $buildAttempts + 1'),
        ('$outDir = Join-Path $buildRoot ("out-{0}" -f $nextAttempt)', '$outDir = Join-Path $buildRoot "out-reused"'),
        ('$stdoutLog = Join-Path $buildRoot ("msbuild-{0}.stdout.log" -f $nextAttempt)', '$stdoutLog = Join-Path $buildRoot "msbuild-reused.stdout.log"'),
        ('$stderrLog = Join-Path $buildRoot ("msbuild-{0}.stderr.log" -f $nextAttempt)', '$stderrLog = Join-Path $buildRoot "msbuild-reused.stderr.log"'),
        ('WaitForExit(480000)', 'WaitForExit(900000)'),
        ('$buildOutcomes.Add("${variant}:success:$($target.Extension)")', '$null = $true'),
        ('$buildOutcomes.Add("${variant}:failed:$($target.Extension):exit-$($process.ExitCode)")', '$null = $true'),
        ('$buildOutcomes.Add("${variant}:timeout:$($target.Extension):terminated")', '$null = $true'),
    )
    for original, mutated in candidate_mutations:
        require(original in probe, f'candidate build mutation fixture not found: {original}')
        require(candidate_build_violations(probe.replace(original, mutated, 1)),
                f'candidate build mutation was not rejected: {original}')

    # Mutation checks ensure each safety contract is actually enforced by this guard.
    mutations = (
        ('$process.Kill($true)', '$process.Kill()'),
        ('Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30', 'Wait-ProcessTreeExit'),
        ('Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction Stop', 'Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue'),
        ('if (Test-Path -LiteralPath $root) { throw', 'if ($false) { throw'),
    )
    for original, mutated in mutations:
        require(original in probe, f'mutation fixture not found: {original}')
        mutated_probe = probe.replace(original, mutated) if original in (
            '$process.Kill($true)',
            'Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30',
        ) else probe.replace(original, mutated, 1)
        require(probe_violations(mutated_probe),
                f'safety mutation was not rejected: {original}')
    diagnostic_mutations = (
        ('$maxLines = 40', '$maxLines = 400'),
        ('$maxBytes = 12 * 1024', '$maxBytes = 120 * 1024'),
        ('Build diagnostic [$Variant]: $clean', 'Build diagnostic: $clean'),
        ('Build diagnostics [$Variant]: no matching', 'Build diagnostics: no matching'),
        ('Build diagnostics [$Variant]: excerpt capped', 'Build diagnostics: excerpt capped'),
        ('$usedBytes += $recordBytes', '$usedBytes = 0'),
        ('($usedBytes + $recordBytes) -gt $maxBytes', '$recordBytes -gt $maxBytes'),
        ('while ($low -lt $high) {', 'while ($false) {'),
        ('GetByteCount($candidate)', '$candidate.Length'),
        ('[char]::IsHighSurrogate($clean[$prefixLength - 1])', '$false'),
        ("if ($line -notmatch $pattern) { continue }", 'if ($false) { continue }'),
        ('Write-BuildDiagnostics -Variant $variant -StdoutPath $stdoutLog -StderrPath $stderrLog', 'Get-Content $stdoutLog | Write-Host'),
    )
    for original, mutated in diagnostic_mutations:
        require(original in probe, f'diagnostic mutation fixture not found: {original}')
        mutate_all = original in ('($usedBytes + $recordBytes) -gt $maxBytes',
                                  '[char]::IsHighSurrogate($clean[$prefixLength - 1])')
        mutated_probe = probe.replace(original, mutated) if mutate_all else probe.replace(original, mutated, 1)
        require(diagnostic_violations(mutated_probe),
                f'diagnostic mutation was not rejected: {original}')
    include_mutations = (
        ("'EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc'", "'EntisGLS4.07.03/EntisGLS3/erisalib/Include/extra.inc'"),
        ("'EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc'\n    ))", "'EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc',\n        'other/path.h'\n    ))"),
        ('Write-Status $record\n            $usedBytes += $recordBytes\n            $records++', 'Write-Status $value\n            $usedBytes += $recordBytes\n            $records++'),
        ('Write-Status $record\n            $usedBytes += $recordBytes\n            $records++', 'Write-Status $node.InnerText\n            $usedBytes += $recordBytes\n            $records++'),
        ("(Join-Path $extractionRoot $nativeRelativePath)", '(Join-Path $SourceDirectory $nativeRelativePath)'),
        ('$matches = @(Get-Item -LiteralPath $projectPath -ErrorAction SilentlyContinue)', '$matches = @($ProjectFiles | Select-Object -First 1)'),
        ('$settings.XmlResolver = $null', '$settings.XmlResolver = [System.Xml.XmlUrlResolver]::new()'),
        ('$maxOutputBytes = 4 * 1024', '$maxOutputBytes = 400 * 1024'),
        ('$node.InnerText', '$reader.ReadElementContentAsString()'),
        ('$document.SelectNodes(', '$document.SelectSingleNode('),
        (EXPECTED_INCLUDE_XPATH, "//*[local-name()='IncludePath' or local-name()='AdditionalIncludeDirectories' or local-name()='IncludePaths' or local-name()='Other']"),
        ('$record = "Include metadata (unevaluated): project=$ProjectName field=$name value=$value"', '$record = $node.InnerText'),
        ('GetDirectoryName($extractionRoot)', 'GetDirectoryName($SourceDirectory)'),
        (EXPECTED_GLS3_PROJECT, 'EntisGLS4.07.03/Makes/GLS3_VS2005/GLS3_VS2005.vcxproj'),
        ('$document.Load($reader)', "$document.Load($reader)\n        $reader.ReadToFollowing('IncludePath')"),
    )
    for original, mutated in include_mutations:
        require(original in probe, f'include diagnostic mutation fixture not found: {original}')
        candidate = (probe.rsplit(original, 1)[0] + mutated + probe.rsplit(original, 1)[1]
                     if original == 'GetDirectoryName($extractionRoot)' else probe.replace(original, mutated, 1))
        require(include_diagnostic_violations(candidate),
                f'include diagnostic mutation was not rejected: {original}')
    evaluation_mutations = (
        ('if (keep != read) Overflow = true;', 'if (false) Overflow = true;'),
        ('$versionText = $versionResult.StdoutText', '$versionText = [System.IO.File]::ReadAllText($versionResult.Stdout)'),
        ('$parserResult.StdoutText', '[System.IO.File]::ReadAllText($parserResult.Stdout)'),
        ('$usedBytes += $parserResult.Bytes', '$usedBytes = 0'),
        ('$deadline.Elapsed.TotalSeconds -ge 60', '$false'),
        ('-SharedDeadlineSeconds 60', '-SharedDeadlineSeconds 30'),
        ('if (-not $script:processSafeToCleanup -or $script:diagnosticStartupFailed) { throw }', '$null = $script:processSafeToCleanup'),
    )
    for original, mutated in evaluation_mutations:
        require(original in probe, f'evaluation safety mutation fixture not found: {original}')
        require(include_diagnostic_violations(probe.replace(original, mutated, 1)),
                f'evaluation safety mutation was not rejected: {original}')
    sanitizer_pattern = r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\u2028\u2029]"
    require(sanitizer_pattern in probe, 'Unicode sanitizer mutation fixture not found')
    reduced_sanitizer = probe.replace(sanitizer_pattern, r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", 1)
    require(include_diagnostic_violations(reduced_sanitizer),
            'sanitizer mutation removing C1/Unicode separator coverage was not rejected')
    print('PASS Oracle CI probe structural guard (solution membership/paired evaluation/timeout/cleanup/diagnostic mutations)')


if __name__ == '__main__':
    main()
