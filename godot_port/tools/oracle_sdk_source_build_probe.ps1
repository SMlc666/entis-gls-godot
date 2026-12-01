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
        $targets = @($solutions) + @($projects | Select-Object -First 2)
        foreach ($target in ($targets | Select-Object -First 3)) {
            $buildAttempts++
            $outDir = Join-Path $buildRoot ("out-{0}" -f $buildAttempts)
            New-Item -ItemType Directory -Path $outDir -ErrorAction Stop | Out-Null
            $stdoutLog = Join-Path $buildRoot ("msbuild-{0}.stdout.log" -f $buildAttempts)
            $stderrLog = Join-Path $buildRoot ("msbuild-{0}.stderr.log" -f $buildAttempts)
            $arguments = @(("`"{0}`"" -f $target.FullName), '/nologo', '/m:1', '/t:Build', '/p:Configuration=Release', '/p:Platform=Win32', ("/p:OutDir=`"{0}`"" -f $outDir))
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
