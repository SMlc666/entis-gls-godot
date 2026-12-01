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

function Write-Status([string]$Text) {
    Write-Host $Text
    Add-Content -LiteralPath $summary -Value $Text
}

try {
    New-Item -ItemType Directory -Path $root -ErrorAction Stop | Out-Null
    Set-Content -LiteralPath $summary -Value '# Oracle source/build feasibility probe'
    Write-Status 'Scope: feasibility-only; no SDK executable is launched and no parity is established.'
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
            $arguments = @(("`"{0}`"" -f $target.FullName), '/nologo', '/m:1', '/t:Build', '/p:Configuration=Release', '/p:Platform=Win32', ("/p:OutDir=`"{0}\`"" -f $outDir))
            $process = Start-Process -FilePath $msbuildPath -ArgumentList $arguments -PassThru -Wait:$false -NoNewWindow -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
            if (-not $process.WaitForExit(480000)) {
                $process.Kill($true)
                $buildOutcomes.Add("timeout:$($target.Extension)")
            } elseif ($process.ExitCode -eq 0) {
                $buildOutcomes.Add("success:$($target.Extension)")
            } else {
                $buildOutcomes.Add("failed:$($target.Extension):exit-$($process.ExitCode)")
            }
        }
        Write-Status "Build: attempts=$buildAttempts outcomes=$($buildOutcomes -join ','); per-attempt timeout=8 minutes; diagnostic logs were kept only in temporary storage."
    }
    Write-Status 'Result: acquisition/discovery/build observations are feasibility-only, not runtime compatibility evidence.'
} catch {
    Write-Status ("Failure at stage={0}: {1}" -f $stage, $_.Exception.Message)
    if ($stage -eq 'acquisition') { exit 1 }
} finally {
    if (Test-Path -LiteralPath $root) {
        Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path -LiteralPath $summary) {
        Get-Content -LiteralPath $summary | Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY
        Remove-Item -LiteralPath $summary -Force -ErrorAction SilentlyContinue
    }
    Write-Host 'Cleanup: extracted source and all build outputs removed.'
}
