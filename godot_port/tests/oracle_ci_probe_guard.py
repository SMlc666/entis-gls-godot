#!/usr/bin/env python3
"""Static guards for Oracle-only dispatch isolation and cleanup boundaries."""
import ast
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.github/workflows/asset-free-runtime.yml'
SCOPE = ROOT / 'godot_port/tools/runtime_ci_scope.sh'
PROBE = ROOT / 'godot_port/tools/oracle_sdk_source_build_probe.ps1'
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
    target_loop = re.search(r'foreach \(\$target in \$targets\)', probe)
    if not target_check or not target_loop or target_check.start() > target_loop.start():
        errors.append('exactly one exact ESL_NEW.vcxproj match must be required before the build loop')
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
    return errors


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
    violations = (probe_violations(probe) + diagnostic_violations(probe)
                  + include_diagnostic_violations(probe) + gls3_build_violations(probe))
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
        require(include_diagnostic_violations(probe.replace(original, mutated, 1)),
                f'include diagnostic mutation was not rejected: {original}')
    sanitizer_pattern = r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\u2028\u2029]"
    require(sanitizer_pattern in probe, 'Unicode sanitizer mutation fixture not found')
    reduced_sanitizer = probe.replace(sanitizer_pattern, r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", 1)
    require(include_diagnostic_violations(reduced_sanitizer),
            'sanitizer mutation removing C1/Unicode separator coverage was not rejected')
    print('PASS Oracle CI probe structural guard (timeout/cleanup/diagnostic/include mutations)')


if __name__ == '__main__':
    main()
