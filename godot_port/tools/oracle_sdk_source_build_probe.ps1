$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$probe = Join-Path $repoRoot 'godot_port\tools\oracle_remote_zip_probe.py'
$root = Join-Path $env:RUNNER_TEMP ("oracle-source-probe-{0}-{1}" -f $env:GITHUB_RUN_ID, [guid]::NewGuid().ToString('N'))
$sourceRoot = Join-Path $root 'source'
$buildRoot = Join-Path $root 'build'
$summary = Join-Path $env:RUNNER_TEMP 'oracle-source-probe-summary.md'
$stage = 'initialization'
$projectCount = 0
$solutionCount = 0
$buildAttempts = 0
$buildOutcomes = [System.Collections.Generic.List[string]]::new()
$processSafeToCleanup = $true

function Write-Status([string]$Text) {
    Write-Host $Text
    Add-Content -LiteralPath $summary -Value $Text
}

function Write-BuildDiagnostics([string]$StdoutPath, [string]$StderrPath) {
    # Stream only recognized diagnostic records; never emit unrestricted build output.
    $pattern = '(?i)(?:\b(?:error|warning)\s+(?:MSB|[A-Z]{1,4})\d{4,5}\b|\b(?:MSB|C|CS|LNK|LINK)\d{4,5}\b|\bBuild FAILED\b)'
    $maxLines = 40
    $maxBytes = 12 * 1024
    $usedBytes = 0
    $matched = 0
    $emitted = 0
    foreach ($path in @($StdoutPath, $StderrPath)) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        foreach ($line in [System.IO.File]::ReadLines($path)) {
            if ($line -notmatch $pattern) { continue }
            $matched++
            if ($emitted -ge $maxLines) { break }
            # Strip terminal/control characters and redact the disposable path before logging.
            $clean = [regex]::Replace($line, '[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '')
            $clean = $clean.Replace($root, '<temporary-root>')
            $record = "Build diagnostic: $clean"
            $recordBytes = [System.Text.Encoding]::UTF8.GetByteCount($record) + 1
            if (($usedBytes + $recordBytes) -gt $maxBytes) {
                # Find the largest UTF-8-safe prefix that fits the remaining cumulative budget.
                $low = 0
                $high = $clean.Length
                while ($low -lt $high) {
                    $mid = [int][Math]::Ceiling(($low + $high) / 2.0)
                    $prefixLength = $mid
                    if ($prefixLength -gt 0 -and $prefixLength -lt $clean.Length -and
                        [char]::IsHighSurrogate($clean[$prefixLength - 1]) -and
                        [char]::IsLowSurrogate($clean[$prefixLength])) {
                        $prefixLength--
                    }
                    $candidate = "Build diagnostic: $($clean.Substring(0, $prefixLength))"
                    $candidateBytes = [System.Text.Encoding]::UTF8.GetByteCount($candidate) + 1
                    if (($usedBytes + $candidateBytes) -le $maxBytes) { $low = $mid }
                    else { $high = $mid - 1 }
                }
                $prefixLength = $low
                if ($prefixLength -gt 0 -and $prefixLength -lt $clean.Length -and
                    [char]::IsHighSurrogate($clean[$prefixLength - 1]) -and
                    [char]::IsLowSurrogate($clean[$prefixLength])) {
                    $prefixLength--
                }
                $clean = $clean.Substring(0, $prefixLength)
                $record = "Build diagnostic: $clean"
                $recordBytes = [System.Text.Encoding]::UTF8.GetByteCount($record) + 1
            }
            if (($usedBytes + $recordBytes) -gt $maxBytes) { break }
            Write-Status $record
            $usedBytes += $recordBytes
            $emitted++
        }
        if ($emitted -ge $maxLines -or $usedBytes -ge $maxBytes) { break }
    }
    if ($matched -eq 0) {
        Write-Status 'Build diagnostics: no matching error, warning, or build-failed summary lines.'
    } elseif ($emitted -eq $maxLines -or $usedBytes -ge $maxBytes -or $matched -gt $emitted) {
        Write-Status 'Build diagnostics: excerpt capped at 40 lines / 12 KiB.'
    }
}

function Write-ProjectIncludeMetadata([string]$ProjectPath, [string]$ProjectName) {
    # This is deliberately unevaluated XML metadata, not MSBuild's effective search path.
    $maxFileBytes = 1024 * 1024
    $maxRecords = 24
    $maxValueLength = 240
    $maxOutputBytes = 4 * 1024
    # Leave room within the per-project budget for the bounded cap/no-record status line.
    $recordOutputLimit = $maxOutputBytes - 256
    $usedBytes = 0
    if (-not (Test-Path -LiteralPath $ProjectPath -PathType Leaf)) {
        Write-Status "Include metadata: project=$ProjectName present=false (unevaluated project-file metadata)."
        return
    }
    $file = Get-Item -LiteralPath $ProjectPath -ErrorAction Stop
    if ($file.Length -gt $maxFileBytes) {
        Write-Status "Include metadata: project=$ProjectName skipped=file-size-cap; unevaluated project-file metadata."
        return
    }
    $settings = [System.Xml.XmlReaderSettings]::new()
    $settings.DtdProcessing = [System.Xml.DtdProcessing]::Prohibit
    $settings.XmlResolver = $null
    $reader = $null
    $records = 0
    $capped = $false
    try {
        $reader = [System.Xml.XmlReader]::Create($ProjectPath, $settings)
        $document = [System.Xml.XmlDocument]::new()
        $document.XmlResolver = $null
        $document.Load($reader)
        $selected = $document.SelectNodes("//*[local-name()='IncludePath' or local-name()='AdditionalIncludeDirectories' or local-name()='IncludePaths']")
        foreach ($node in $selected) {
            if ($records -ge $maxRecords) { $capped = $true; break }
            $name = $node.LocalName
            $value = $node.InnerText
            $value = [regex]::Replace($value, '[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\u2028\u2029]', '')
            $value = $value -replace '[\r\n\t]+', ' '
            if ($value.Length -gt $maxValueLength) { $value = $value.Substring(0, $maxValueLength) }
            $record = "Include metadata (unevaluated): project=$ProjectName field=$name value=$value"
            $recordBytes = [System.Text.Encoding]::UTF8.GetByteCount($record) + 1
            if (($usedBytes + $recordBytes) -gt $recordOutputLimit) { $capped = $true; break }
            Write-Status $record
            $usedBytes += $recordBytes
            $records++
        }
    } finally {
        if ($reader) { $reader.Dispose() }
    }
    if ($records -eq 0) { Write-Status "Include metadata: project=$ProjectName no selected records (unevaluated project-file metadata)." }
    if ($capped -or $records -ge $maxRecords -or $usedBytes -ge $maxOutputBytes) {
        Write-Status "Include metadata: project=$ProjectName inventory capped at 24 records / 4 KiB."
    }
}

function Write-StagingIncludeDiagnostics([string]$SourceDirectory) {
    $children = @(Get-ChildItem -LiteralPath $SourceDirectory -Directory -Filter 'oracle-probe-*' -ErrorAction Stop)
    if ($children.Count -ne 1) { throw 'Staging diagnostics require exactly one oracle-probe-* extraction child.' }
    $extractionRoot = (Resolve-Path -LiteralPath $children[0].FullName -ErrorAction Stop).Path
    if ([System.IO.Path]::GetDirectoryName($extractionRoot) -ne (Resolve-Path -LiteralPath $SourceDirectory).Path) {
        throw 'Staging diagnostics extraction child is not directly beneath source root.'
    }
    Write-Status 'Staging diagnostics: extraction root resolved as unique oracle-probe-* child beneath source root.'
    $gls3HomeCandidate = Join-Path $extractionRoot 'EntisGLS4.07.03\EntisGLS3'
    if (-not (Test-Path -LiteralPath $gls3HomeCandidate -PathType Container)) {
        throw 'Staging diagnostics require the GLS3_HOME directory beneath the unique extraction child.'
    }
    $gls3Home = (Resolve-Path -LiteralPath $gls3HomeCandidate -ErrorAction Stop).Path
    $relativeGls3Home = [System.IO.Path]::GetRelativePath($extractionRoot, $gls3Home)
    if ([System.IO.Path]::IsPathRooted($relativeGls3Home) -or $relativeGls3Home -eq '' -or
        $relativeGls3Home -eq '.' -or $relativeGls3Home -eq '..' -or
        $relativeGls3Home.StartsWith("..$([System.IO.Path]::DirectorySeparatorChar)", [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'Resolved GLS3_HOME must remain beneath the unique extraction child.'
    }
    Write-Status 'Staging diagnostics: GLS3_HOME resolved beneath the unique extraction child.'
    foreach ($relativePath in @(
        'EntisGLS4.07.03/EntisGLS3/erisalib/Include/eritypes.h',
        'EntisGLS4.07.03/EntisGLS3/erisalib/Include/experi.inc'
    )) {
        $nativeRelativePath = $relativePath.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
        $exists = Test-Path -LiteralPath (Join-Path $extractionRoot $nativeRelativePath) -PathType Leaf
        Write-Status "Staging dependency: path=$relativePath exists=$([bool]$exists)"
    }
    foreach ($project in @(
        @{ RelativePath = 'EntisGLS4.07.03/Makes/GLS4_VS2022/ESL_NEW/ESL_NEW.vcxproj'; Name = 'ESL_NEW.vcxproj' },
        @{ RelativePath = 'EntisGLS4.07.03/Makes/GLS4_VS2022/GLS3_VS2005/GLS3_VS2005.vcxproj'; Name = 'GLS3_VS2005.vcxproj' }
    )) {
        $projectPath = Join-Path $extractionRoot $project.RelativePath.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
        $matches = @(Get-Item -LiteralPath $projectPath -ErrorAction SilentlyContinue)
        if ($matches.Count -ne 1 -or $matches[0].PSIsContainer) {
            throw "Staging diagnostics require exactly one approved project path: $($project.RelativePath)."
        }
        Write-ProjectIncludeMetadata -ProjectPath $matches[0].FullName -ProjectName $project.Name
    }
    return $gls3Home
}

function Get-DescendantProcessIds([int]$ParentId) {
    # Snapshot descendants before timeout termination so cleanup can verify they exited.
    $all = @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop | Select-Object ProcessId, ParentProcessId)
    $ids = [System.Collections.Generic.HashSet[int]]::new()
    $frontier = [System.Collections.Generic.Queue[int]]::new()
    $frontier.Enqueue($ParentId)
    while ($frontier.Count -gt 0) {
        $parent = $frontier.Dequeue()
        foreach ($child in $all | Where-Object { [int]$_.ParentProcessId -eq $parent }) {
            $childId = [int]$child.ProcessId
            if ($ids.Add($childId)) { $frontier.Enqueue($childId) }
        }
    }
    return @($ids)
}

function Wait-ProcessTreeExit([System.Diagnostics.Process]$RootProcess, [int[]]$ChildIds, [int]$TimeoutSeconds) {
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        $RootProcess.Refresh()
        $rootExited = $RootProcess.HasExited
        $liveChildren = @($ChildIds | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
        if ($rootExited -and $liveChildren.Count -eq 0) { return $true }
        Start-Sleep -Milliseconds 250
    }
    $RootProcess.Refresh()
    $liveChildren = @($ChildIds | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
    return ($RootProcess.HasExited -and $liveChildren.Count -eq 0)
}

try {
    New-Item -ItemType Directory -Path $root -ErrorAction Stop | Out-Null
    Set-Content -LiteralPath $summary -Value '# Oracle source/build feasibility probe'
    Write-Status 'Scope: feasibility-only; no prebuilt SDK/runtime executable is launched and no parity is established.'
    Write-Status 'Execution boundary: MSBuild may execute project-defined build tasks only on this disposable hosted runner; the job has no secrets and uploads no outputs.'
    $stage = 'acquisition'
    Write-Status 'Acquisition: starting bounded fixed-URL HTTP-range ZIP extraction.'
    New-Item -ItemType Directory -Path $sourceRoot -ErrorAction Stop | Out-Null
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
    if (-not $python) { throw 'Acquisition failed: Python was not found on the hosted runner.' }
    $extractOutput = & $python.Source -B $probe --destination $sourceRoot 2>&1
    $extractExit = $LASTEXITCODE
    if ($extractExit -ne 0) { throw "Acquisition failed: range helper exited with code $extractExit." }
    $metadata = @($extractOutput | Where-Object { $_ -match '^(members|bytes|requests|received_bytes|extraction_root)=' })
    foreach ($line in $metadata) { Write-Status "Acquisition: $line" }
    $candidateReport = @($extractOutput | Where-Object { $_ -match '^(project_candidates|project_candidate_path=|dependency_candidates|dependency_candidate_path=)' })
    foreach ($line in $candidateReport) {
        Write-Host $line
        Add-Content -LiteralPath $summary -Value $line
    }
    if (-not (Test-Path -LiteralPath $sourceRoot -PathType Container)) { throw 'Acquisition failed: helper produced no extraction directory.' }

    $stage = 'discovery'
    $files = @(Get-ChildItem -LiteralPath $sourceRoot -Recurse -File -ErrorAction Stop | Where-Object {
        $_.Extension -in @('.sln', '.slnx', '.vcxproj')
    } | Select-Object -First 200)
    $solutions = @($files | Where-Object { $_.Extension -in @('.sln', '.slnx') })
    $projects = @($files | Where-Object { $_.Extension -eq '.vcxproj' })
    $solutionCount = $solutions.Count
    $projectCount = $projects.Count
    Write-Status "Discovery: candidate files inspected <=200; solutions=$solutionCount projects=$projectCount."
    if ($files.Count -eq 200) { Write-Status 'Discovery: enumeration capped at 200 candidate files.' }

    $gls3Home = Write-StagingIncludeDiagnostics -SourceDirectory $sourceRoot

    $msbuild = Get-Command msbuild.exe -ErrorAction SilentlyContinue
    if (-not $msbuild) {
        $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
        if (Test-Path -LiteralPath $vswhere) {
            $found = & $vswhere -latest -products '*' -find 'MSBuild\**\Bin\MSBuild.exe' | Select-Object -First 1
            if ($found) { $msbuildPath = $found }
        }
    } else { $msbuildPath = $msbuild.Source }
    if (-not $msbuildPath) {
        Write-Status 'Build: no installed MSBuild found; source acquisition/discovery completed, build feasibility unavailable.'
    } elseif ($solutionCount -eq 0 -and $projectCount -eq 0) {
        Write-Status 'Build: no candidate Visual Studio solution or project found under the bounded extracted source; no build attempted.'
    } else {
        $stage = 'build'
        New-Item -ItemType Directory -Path $buildRoot -ErrorAction Stop | Out-Null
        $extractionChildren = @(Get-ChildItem -LiteralPath $sourceRoot -Directory -Filter 'oracle-probe-*' -ErrorAction Stop)
        if ($extractionChildren.Count -ne 1) { throw 'Build target resolution requires exactly one oracle-probe-* extraction child.' }
        $extractionRoot = (Resolve-Path -LiteralPath $extractionChildren[0].FullName -ErrorAction Stop).Path
        $eslNewProjectPath = Join-Path $extractionRoot 'EntisGLS4.07.03\Makes\GLS4_VS2022\ESL_NEW\ESL_NEW.vcxproj'
        $targets = @($projects | Where-Object { $_.FullName -eq $eslNewProjectPath })
        if ($targets.Count -ne 1) { throw 'Build target resolution requires exactly one exact ESL_NEW.vcxproj match.' }
        foreach ($target in $targets) {
            $buildAttempts++
            $outDir = Join-Path $buildRoot ("out-{0}" -f $buildAttempts)
            New-Item -ItemType Directory -Path $outDir -ErrorAction Stop | Out-Null
            $stdoutLog = Join-Path $buildRoot ("msbuild-{0}.stdout.log" -f $buildAttempts)
            $stderrLog = Join-Path $buildRoot ("msbuild-{0}.stderr.log" -f $buildAttempts)
            $arguments = @(("`"{0}`"" -f $target.FullName), '/nologo', '/m:1', '/t:Build', '/p:Configuration=Release', '/p:Platform=Win32', ("/p:OutDir=`"{0}`"" -f $outDir), ("/p:GLS3_HOME=`"{0}`"" -f $gls3Home))
            $process = Start-Process -FilePath $msbuildPath -ArgumentList $arguments -PassThru -Wait:$false -NoNewWindow -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
            if (-not $process.WaitForExit(480000)) {
                $processSafeToCleanup = $false
                $childIds = @(Get-DescendantProcessIds -ParentId $process.Id)
                try { $process.Kill($true) } catch { }
                if (-not (Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30)) {
                    throw "MSBuild timed out and process tree did not exit within bounded 30-second cleanup wait; refusing to remove temporary root $root."
                }
                $processSafeToCleanup = $true
                $buildOutcomes.Add("timeout:$($target.Extension):terminated")
            } elseif ($process.ExitCode -eq 0) {
                $buildOutcomes.Add("success:$($target.Extension)")
            } else {
                $buildOutcomes.Add("failed:$($target.Extension):exit-$($process.ExitCode)")
            }
            Write-BuildDiagnostics -StdoutPath $stdoutLog -StderrPath $stderrLog
        }
        Write-Status "Build: attempts=$buildAttempts outcomes=$($buildOutcomes -join ','); per-attempt timeout=8 minutes; diagnostic logs were kept only in temporary storage."
    }
    Write-Status 'Result: acquisition/discovery/build observations are feasibility-only, not runtime compatibility evidence.'
} catch {
    Write-Status ("Failure at stage={0}: {1}" -f $stage, $_.Exception.Message)
    if ($stage -eq 'acquisition') { exit 1 }
} finally {
    $cleanupFailure = $null
    if (-not $processSafeToCleanup) {
        $cleanupFailure = "Cleanup refused: a timed-out build process may still use temporary root $root."
    } elseif (Test-Path -LiteralPath $root) {
        try {
            Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction Stop
            if (Test-Path -LiteralPath $root) { throw "temporary root remains at $root" }
            Write-Host 'Cleanup: extracted source and all build outputs removed.'
        } catch {
            $cleanupFailure = "Cleanup failed for temporary root ${root}: $($_.Exception.Message)"
        }
    }
    if (Test-Path -LiteralPath $summary) {
        try {
            Get-Content -LiteralPath $summary | Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY
            Remove-Item -LiteralPath $summary -Force -ErrorAction Stop
            if (Test-Path -LiteralPath $summary) { throw "summary remains at $summary" }
            Write-Host 'Cleanup: temporary summary removed.'
        } catch {
            if ($cleanupFailure) { $cleanupFailure += '; ' }
            $cleanupFailure += "Cleanup failed for summary ${summary}: $($_.Exception.Message)"
        }
    }
    if ($cleanupFailure) { throw $cleanupFailure }
}
