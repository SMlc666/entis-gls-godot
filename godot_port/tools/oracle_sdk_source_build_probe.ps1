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
$script:diagnosticStartupFailed = $false
$script:diagnosticTreeCleanupAttempted = $false
$script:diagnosticTreeCleanupConfirmed = $false
$script:diagnosticPumpFinalizationAttempted = $false

function Write-Status([string]$Text) {
    Write-Host $Text
    Add-Content -LiteralPath $summary -Value $Text
}

function Write-BuildDiagnostics([string]$Variant, [string]$StdoutPath, [string]$StderrPath) {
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
            $record = "Build diagnostic [$Variant]: $clean"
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
                    $candidate = "Build diagnostic [$Variant]: $($clean.Substring(0, $prefixLength))"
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
                $record = "Build diagnostic [$Variant]: $clean"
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
        Write-Status "Build diagnostics [$Variant]: no matching error, warning, or build-failed summary lines."
    } elseif ($emitted -eq $maxLines -or $usedBytes -ge $maxBytes -or $matched -gt $emitted) {
        Write-Status "Build diagnostics [$Variant]: excerpt capped at 40 lines / 12 KiB."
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

if (-not ('OracleBoundedCapture' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;
public sealed class OracleBoundedCapture {
    public Process Process;
    public Exception StartupError;
    public Task StdoutPump;
    public Task StderrPump;
    public volatile bool Overflow;
    public long Bytes;
    public bool Finished;
    private readonly object gate = new object();
    private readonly long limit;
    private readonly FileStream stdout;
    private readonly FileStream stderr;
    private readonly MemoryStream stdoutMemory;
    private readonly MemoryStream stderrMemory;
    private OracleBoundedCapture(string outPath, string errPath, long cap) {
        if (cap <= 0) throw new ArgumentOutOfRangeException("cap");
        string fullOut = Path.GetFullPath(outPath), fullErr = Path.GetFullPath(errPath);
        if (String.Equals(fullOut, fullErr, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Capture output paths must be distinct.");
        string outDir = Path.GetDirectoryName(fullOut), errDir = Path.GetDirectoryName(fullErr);
        if (!Directory.Exists(outDir) || !Directory.Exists(errDir))
            throw new DirectoryNotFoundException("Capture directory must already exist beneath the disposable build root.");
        limit = cap;
        FileStream openedOut = null, openedErr = null;
        MemoryStream openedOutMemory = null, openedErrMemory = null;
        try {
            openedOutMemory = new MemoryStream();
            openedErrMemory = new MemoryStream();
            openedOut = new FileStream(fullOut, FileMode.Create, FileAccess.Write, FileShare.Read);
            openedErr = new FileStream(fullErr, FileMode.Create, FileAccess.Write, FileShare.Read);
        } catch {
            if (openedOut != null) openedOut.Dispose();
            if (openedErr != null) openedErr.Dispose();
            if (openedOutMemory != null) openedOutMemory.Dispose();
            if (openedErrMemory != null) openedErrMemory.Dispose();
            throw;
        }
        stdout = openedOut; stderr = openedErr;
        stdoutMemory = openedOutMemory; stderrMemory = openedErrMemory;
    }
    private void Pump(Stream input, FileStream output, MemoryStream memory) {
        byte[] buffer = new byte[4096]; int read;
        while ((read = input.Read(buffer, 0, buffer.Length)) > 0) {
            lock (gate) {
                long available = Math.Max(0, limit - Bytes);
                int keep = (int)Math.Min(available, read);
                if (keep > 0) {
                    Bytes += keep; // Reserve shared budget before any potentially partial write.
                    try {
                        output.Write(buffer, 0, keep);
                        memory.Write(buffer, 0, keep);
                    } catch {
                        Overflow = true;
                        throw;
                    }
                }
                if (keep != read) Overflow = true;
            }
        }
        output.Flush();
    }
    public static OracleBoundedCapture Start(string file, string args, string outPath, string errPath, long cap) {
        // Validate paths and open all bounded destinations before launching any child process.
        var capture = new OracleBoundedCapture(outPath, errPath, cap);
        Process process = null;
        bool launched = false;
        try {
            var start = new ProcessStartInfo(file, args) { UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true };
            process = new Process { StartInfo = start, EnableRaisingEvents = true };
            if (!process.Start()) throw new InvalidOperationException("Could not start bounded diagnostic process.");
            capture.Process = process; // Retain the launched process immediately, before any pump setup.
            launched = true;
            return capture;
        } catch (Exception error) {
            if (!launched && process != null) { try { launched = process.Id > 0; } catch { } }
            if (launched) {
                capture.Process = process;
                capture.StartupError = error;
                return capture; // Caller must terminate/confirm the tree and bounded pump cleanup.
            }
            capture.DisposeFiles();
            capture.DisposeTextBuffers();
            if (process != null) process.Dispose();
            throw;
        }
    }
    public void StartPumps() {
        // Invoked only after the caller has retained Process; caller owns fail-closed cleanup on error.
        StdoutPump = Task.Run(() => Pump(Process.StandardOutput.BaseStream, stdout, stdoutMemory));
        StderrPump = Task.Run(() => Pump(Process.StandardError.BaseStream, stderr, stderrMemory));
    }
    public string GetStdoutText() { return Encoding.UTF8.GetString(stdoutMemory.ToArray()); }
    public string GetStderrText() { return Encoding.UTF8.GetString(stderrMemory.ToArray()); }
    public void DisposeTextBuffers() { stdoutMemory.Dispose(); stderrMemory.Dispose(); }
    private void DisposeFiles() { stdout.Dispose(); stderr.Dispose(); }
    public bool Finish(int timeoutMilliseconds) {
        if (timeoutMilliseconds < 0) throw new ArgumentOutOfRangeException("timeoutMilliseconds");
        if (Finished) return true;
        Task[] pumps = Array.FindAll(new Task[] { StdoutPump, StderrPump }, t => t != null);
        try {
            if (!Task.WaitAll(pumps, timeoutMilliseconds)) return false;
        } catch (AggregateException) {
            if (Array.TrueForAll(pumps, t => t.IsCompleted)) {
                DisposeFiles();
                Finished = true;
            }
            throw;
        }
        DisposeFiles();
        Finished = true;
        return true;
    }
}
'@
}

function Invoke-BoundedMsBuildDiagnostic([string]$FilePath, [string[]]$Arguments, [string]$OutputPrefix, [System.Diagnostics.Stopwatch]$Deadline, [long]$OutputLimit = 65536, [int]$SharedDeadlineSeconds = 30) {
    # Capture each byte stream into bounded files under the disposable build directory.
    $stdoutPath = Join-Path $buildRoot "$OutputPrefix.stdout"
    $stderrPath = Join-Path $buildRoot "$OutputPrefix.stderr"
    $expectedCaptureRoot = [System.IO.Path]::GetFullPath($buildRoot)
    foreach ($capturePath in @($stdoutPath, $stderrPath)) {
        if ([System.IO.Path]::GetDirectoryName([System.IO.Path]::GetFullPath($capturePath)) -ne $expectedCaptureRoot) {
            throw 'Bounded diagnostic output must be a direct file beneath the disposable build root.'
        }
    }
    $capture = $null
    $process = $null
    $childIds = @()
    $outcome = 'running'
    $script:diagnosticTreeCleanupAttempted = $false
    $script:diagnosticTreeCleanupConfirmed = $false
    $script:diagnosticPumpFinalizationAttempted = $false
    try {
        if ($Deadline.Elapsed.TotalSeconds -ge $SharedDeadlineSeconds) {
            return [pscustomobject]@{ Status = 'timeout'; ExitCode = $null; Stdout = $stdoutPath; Stderr = $stderrPath; StdoutText = ''; StderrText = ''; Bytes = 0; ElapsedSeconds = $Deadline.Elapsed.TotalSeconds }
        }
        $capture = [OracleBoundedCapture]::Start($FilePath, [string]::Join(' ', $Arguments), $stdoutPath, $stderrPath, $OutputLimit)
        $process = $capture.Process
        try {
            if ($null -ne $capture.StartupError) { throw 'Capture initialization failed after process launch.' }
            $capture.StartPumps()
        } catch {
            # Capture initialization after launch is safety-critical: cleanup must be confirmed,
            # and even a confirmed cleanup aborts diagnostics before the real build can proceed.
            $script:diagnosticStartupFailed = $true
            $script:processSafeToCleanup = $false
            $script:diagnosticTreeCleanupAttempted = $true
            $snapshotOk = $true
            try { $childIds = @(Get-DescendantProcessIds -ParentId $process.Id) } catch { $snapshotOk = $false; $childIds = @() }
            foreach ($childId in $childIds) { try { Stop-Process -Id $childId -Force -ErrorAction SilentlyContinue } catch { } }
            try { $process.Kill($true) } catch { }
            $treeExited = Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30
            if (-not $snapshotOk -or -not $treeExited) {
                throw 'Capture initialization failed and launched MSBuild process tree exit could not be confirmed within bounded cleanup wait.'
            }
            $script:diagnosticTreeCleanupConfirmed = $true
            $script:diagnosticPumpFinalizationAttempted = $true
            if (-not $capture.Finish(30000)) {
                $script:processSafeToCleanup = $false
                throw 'Capture initialization failed and output pumps did not finish within bounded cleanup wait.'
            }
            $script:processSafeToCleanup = $true
            throw 'Capture initialization failed after launch; process tree termination was confirmed and real build is blocked.'
        }
        while ($true) {
            $process.Refresh()
            if ($capture.Overflow) { $outcome = 'overflow'; break }
            if ($Deadline.Elapsed.TotalSeconds -ge $SharedDeadlineSeconds) { $outcome = 'timeout'; break }
            if ($process.HasExited -and $capture.StdoutPump.IsCompleted -and $capture.StderrPump.IsCompleted) { $outcome = 'exit'; break }
            Start-Sleep -Milliseconds 10
        }
        if ($outcome -ne 'exit') {
            $script:processSafeToCleanup = $false
            $script:diagnosticTreeCleanupAttempted = $true
            $snapshotOk = $true
            try { $childIds = @(Get-DescendantProcessIds -ParentId $process.Id) } catch { $snapshotOk = $false; $childIds = @() }
            foreach ($childId in $childIds) { try { Stop-Process -Id $childId -Force -ErrorAction SilentlyContinue } catch { } }
            try { $process.Kill($true) } catch { }
            $treeExited = Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30
            if (-not $snapshotOk -or -not $treeExited) {
                throw 'MSBuild diagnostic process tree did not exit within bounded cleanup wait.'
            }
            $script:diagnosticTreeCleanupConfirmed = $true
            $script:diagnosticPumpFinalizationAttempted = $true
            if (-not $capture.Finish(30000)) {
                $script:processSafeToCleanup = $false
                throw 'MSBuild diagnostic output pumps did not finish within bounded cleanup wait.'
            }
            $script:processSafeToCleanup = $true
        } else {
            $process.WaitForExit()
            $remainingPumpWaitMs = [Math]::Max(0, [int][Math]::Ceiling(($SharedDeadlineSeconds - $Deadline.Elapsed.TotalSeconds) * 1000))
            $script:diagnosticPumpFinalizationAttempted = $true
            if (-not $capture.Finish($remainingPumpWaitMs)) {
                $script:processSafeToCleanup = $false
                throw 'MSBuild diagnostic output pumps did not finish within the shared deadline.'
            }
        }
        $exitCode = if ($outcome -eq 'exit') { $process.ExitCode } else { $null }
        return [pscustomobject]@{ Status = $outcome; ExitCode = $exitCode; Stdout = $stdoutPath; Stderr = $stderrPath; StdoutText = $capture.GetStdoutText(); StderrText = $capture.GetStderrText(); Bytes = $capture.Bytes; ElapsedSeconds = $Deadline.Elapsed.TotalSeconds }
    } catch {
        # Any unexpected post-launch exception must not let a live child survive as a nonfatal query result.
        if ($process) {
            try {
                $process.Refresh()
                if (-not $process.HasExited) {
                    $script:processSafeToCleanup = $false
                    if ($script:diagnosticTreeCleanupAttempted) {
                        throw 'Unexpected diagnostic failure followed an already exhausted process-tree cleanup bound.'
                    }
                    $script:diagnosticTreeCleanupAttempted = $true
                    $snapshotOk = $true
                    try { $childIds = @(Get-DescendantProcessIds -ParentId $process.Id) } catch { $snapshotOk = $false; $childIds = @() }
                    try { $process.Kill($true) } catch { }
                    foreach ($childId in $childIds) { try { Stop-Process -Id $childId -Force -ErrorAction SilentlyContinue } catch { } }
                    $treeExited = Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30
                    if (-not $snapshotOk -or -not $treeExited) {
                        throw 'Unexpected diagnostic failure left process-tree cleanup unconfirmed.'
                    }
                    $script:diagnosticTreeCleanupConfirmed = $true
                }
                if ($capture -and -not $capture.Finished) {
                    $script:processSafeToCleanup = $false
                    if ($script:diagnosticPumpFinalizationAttempted) {
                        throw 'Unexpected diagnostic failure followed an already exhausted pump-finalization bound.'
                    }
                    $script:diagnosticPumpFinalizationAttempted = $true
                    if (-not $capture.Finish(30000)) {
                        $script:processSafeToCleanup = $false
                        throw 'Unexpected diagnostic failure left output-pump completion unconfirmed.'
                    }
                }
                if ($process.HasExited -and (-not $capture -or $capture.Finished) -and
                    (-not $script:diagnosticTreeCleanupAttempted -or $script:diagnosticTreeCleanupConfirmed)) {
                    $script:processSafeToCleanup = $true
                }
            } catch {
                $script:processSafeToCleanup = $false
                throw
            }
        }
        throw
    } finally {
        # Every pump completion is handled explicitly with a deadline or cleanup timeout;
        # never block on an unbounded finalizer or dispose files while pumps may still write.
        if ($capture -and $script:processSafeToCleanup -and $capture.Finished) {
            try { $capture.DisposeTextBuffers() } catch { }
        }
        if ($process -and $script:processSafeToCleanup -and (-not $capture -or $capture.Finished)) {
            try { $process.Dispose() } catch { }
        }
    }
}

function Write-EvaluatedMsBuildDiagnostics([string]$MsBuildPath, [string]$ProjectPath, [string]$Gls3Home) {
    # One deadline covers launch/setup, version parsing, query, and bounded JSON parsing.
    $deadline = [System.Diagnostics.Stopwatch]::StartNew()
    $versionResult = $null
    try {
        $versionResult = Invoke-BoundedMsBuildDiagnostic -FilePath $MsBuildPath -Arguments @('-nologo', '-version') -OutputPrefix 'msbuild-version' -Deadline $deadline -OutputLimit 65536 -SharedDeadlineSeconds 60
        if ($versionResult.Status -ne 'exit' -or $versionResult.ExitCode -ne 0) {
            Write-Status "Evaluated MSBuild diagnostics: version-status=$($versionResult.Status); query-status=skipped-version-unavailable; nonfatal."
            return
        }
        $versionText = $versionResult.StdoutText
        $versionMatch = [regex]::Match($versionText, '(?m)^\s*(\d+\.\d+(?:\.\d+){0,2})(?:\+[^\r\n]*)?\s*$')
        if ($deadline.Elapsed.TotalSeconds -ge 60) {
            Write-Status 'Evaluated MSBuild diagnostics: version-status=deadline; query-status=skipped-total-deadline; nonfatal.'
            return
        }
        if (-not $versionMatch.Success) {
            Write-Status 'Evaluated MSBuild diagnostics: version-status=parse-failed; query-status=skipped-version-unavailable; nonfatal.'
            return
        }
        $version = [version]$versionMatch.Groups[1].Value
        Write-Status "MSBuild numeric version: $version"
        if ($version -lt [version]'17.8') {
            Write-Status 'Evaluated MSBuild diagnostics: query-status=unsupported-version (requires 17.8+); nonfatal.'
            return
        }
        if ($deadline.Elapsed.TotalSeconds -ge 60) {
            Write-Status 'Evaluated MSBuild diagnostics: query-status=skipped-total-deadline; nonfatal.'
            return
        }
        # Paired evaluations differ only by the exact project/solution-parent SolutionDir global.
        $baseArgs = @(("`"{0}`"" -f $ProjectPath), '-nologo', '/p:Configuration=Release', '/p:Platform=Win32', ("/p:GLS3_HOME=`"{0}`"" -f $Gls3Home), '-getProperty:IncludePath', '-getItem:ClCompile')
        $solutionDir = [System.IO.Path]::GetDirectoryName([System.IO.Path]::GetDirectoryName($ProjectPath)) + [System.IO.Path]::DirectorySeparatorChar
        # Escape a terminal Windows separator for the quoted Windows command-line argument.
        $solutionDirArgument = $solutionDir.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar + [System.IO.Path]::DirectorySeparatorChar
        $queryResults = [System.Collections.Generic.List[object]]::new()
        $usedBytes = $versionResult.Bytes
        foreach ($variant in @(@{ Name = 'baseline'; Args = $baseArgs }, @{ Name = 'solutiondir'; Args = ($baseArgs + ("/p:SolutionDir=`"{0}`"" -f $solutionDirArgument)) })) {
            if ($deadline.Elapsed.TotalSeconds -ge 60 -or $usedBytes -ge 65536) {
                Write-Status 'Evaluated MSBuild state only: query-status=shared-deadline-or-output-cap; paired result discarded; nonfatal.'
                return
            }
            $result = Invoke-BoundedMsBuildDiagnostic -FilePath $MsBuildPath -Arguments $variant.Args -OutputPrefix ("msbuild-evaluation-{0}" -f $variant.Name) -Deadline $deadline -OutputLimit (65536 - $usedBytes) -SharedDeadlineSeconds 60
            $usedBytes += $result.Bytes
            if ($result.Status -ne 'exit' -or $result.ExitCode -ne 0) {
                Write-Status "Evaluated MSBuild state only: query-status=$($variant.Name)-$($result.Status); paired result discarded; nonfatal."
                return
            }
            $queryResults.Add($result)
        }
        if ($deadline.Elapsed.TotalSeconds -ge 60) {
            Write-Status 'Evaluated MSBuild state only: query-status=total-deadline-exceeded; nonfatal; effective compiler search behavior not established.'
            return
        }
        # Delegate JSON parsing to a bounded subprocess. The input cap/depth are enforced
        # before json.loads; the same stopwatch bounds process launch, read, and parsing.
        $python = Get-Command python -ErrorAction SilentlyContinue
        if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
        if (-not $python -or $deadline.Elapsed.TotalSeconds -ge 60) {
            Write-Status 'Evaluated MSBuild state only: query-status=parser-unavailable-or-deadline; nonfatal; effective compiler search behavior not established.'
            return
        }
        $parserOutputLimit = [Math]::Min(1024, 65536 - $usedBytes)
        if ($parserOutputLimit -le 0) {
            Write-Status 'Evaluated MSBuild state only: query-status=shared-output-cap; nonfatal; effective compiler search behavior not established.'
            return
        }
        $parserPath = Join-Path $buildRoot 'parse-evaluated-msbuild.py'
        @'
import json, sys
p = sys.argv[1]
with open(p, "rb") as f:
    raw = f.read(65537)
if len(raw) > 65536:
    raise SystemExit(2)
text = raw.decode("utf-8-sig")
depth = 0
quoted = escaped = False
for ch in text:
    if quoted:
        if escaped: escaped = False
        elif ch == "\\": escaped = True
        elif ch == '"': quoted = False
    elif ch == '"': quoted = True
    elif ch in "{[":
        depth += 1
        if depth > 64: raise SystemExit(3)
    elif ch in "}]":
        depth -= 1
        if depth < 0: raise SystemExit(4)
obj = json.loads(text)
props = obj.get("Properties") or {}
items = (obj.get("Items") or {}).get("ClCompile") or []
if isinstance(items, dict): items = [items]
def hit(values):
    if not isinstance(values, list): values = [values]
    for value in values:
        if not isinstance(value, str): continue
        for part in value.split(";"):
            norm = part.strip().strip('"').replace("\\", "/").rstrip("/").lower()
            if norm == "cotopha/include/common" or norm.endswith("/cotopha/include/common"):
                return 1
    return 0
metadata = [item.get("AdditionalIncludeDirectories") for item in items if isinstance(item, dict)]
print("OK|%d|%d|%d|%d" % (len(items), sum(v is not None for v in metadata), hit(props.get("IncludePath")), hit(metadata)))
'@ | Set-Content -LiteralPath $parserPath -Encoding utf8
        if ($deadline.Elapsed.TotalSeconds -ge 60) {
            Write-Status 'Evaluated MSBuild state only: query-status=parser-setup-deadline; nonfatal; effective compiler search behavior not established.'
            return
        }
        $parsedRows = [System.Collections.Generic.List[object]]::new()
        foreach ($index in 0..1) {
            if ($deadline.Elapsed.TotalSeconds -ge 60 -or $usedBytes -ge 65536) {
                Write-Status 'Evaluated MSBuild state only: query-status=parser-shared-deadline-or-output-cap; paired result discarded; nonfatal.'
                return
            }
            $parseLimit = [Math]::Min(1024, 65536 - $usedBytes)
            $parserResult = Invoke-BoundedMsBuildDiagnostic -FilePath $python.Source -Arguments @('-B', ("`"{0}`"" -f $parserPath), ("`"{0}`"" -f $queryResults[$index].Stdout)) -OutputPrefix ("msbuild-json-parser-{0}" -f $index) -Deadline $deadline -OutputLimit $parseLimit -SharedDeadlineSeconds 60
            $usedBytes += $parserResult.Bytes
            if ($parserResult.Status -ne 'exit' -or $parserResult.ExitCode -ne 0 -or $deadline.Elapsed.TotalSeconds -ge 60) {
                Write-Status 'Evaluated MSBuild state only: query-status=parser-failed-or-deadline; paired result discarded; nonfatal.'
                return
            }
            $parsed = [regex]::Match($parserResult.StdoutText, '^OK\|(\d{1,6})\|(\d{1,6})\|([01])\|([01])\s*$')
            if (-not $parsed.Success -or $deadline.Elapsed.TotalSeconds -ge 60) {
                Write-Status 'Evaluated MSBuild state only: query-status=parser-invalid-or-deadline; paired result discarded; nonfatal.'
                return
            }
            $parsedRows.Add($parsed)
        }
        $base = $parsedRows[0].Groups
        $withSolution = $parsedRows[1].Groups
        $includePathHitChanged = ([int]$base[3].Value) -ne ([int]$withSolution[3].Value)
        $additionalIncludeDirectoriesHitChanged = ([int]$base[4].Value) -ne ([int]$withSolution[4].Value)
        Write-Status "Evaluated MSBuild state only: query-status=ok; baseline-IncludePath-hit=$($base[3].Value); SolutionDir-IncludePath-hit=$($withSolution[3].Value); baseline-AdditionalIncludeDirectories-hit=$($base[4].Value); SolutionDir-AdditionalIncludeDirectories-hit=$($withSolution[4].Value); IncludePath-hit-changed=$includePathHitChanged; AdditionalIncludeDirectories-hit-changed=$additionalIncludeDirectoriesHitChanged; ClCompile-items-baseline=$($base[1].Value),SolutionDir=$($withSolution[1].Value); AdditionalIncludeDirectories-values-baseline=$($base[2].Value),SolutionDir=$($withSolution[2].Value)."
        Write-Status 'Evaluated MSBuild metadata only; not effective compiler search behavior, include resolution, or runtime parity.'
    } catch {
        if (-not $script:processSafeToCleanup -or $script:diagnosticStartupFailed) { throw }
        Write-Status 'Evaluated MSBuild state only: query-status=parse-or-execution-error; nonfatal; effective compiler search behavior not established.'
    } finally { $deadline.Stop() }
}

function Write-EvaluatedProjectOutputDiagnostics([string]$MsBuildPath, [string]$ExtractionRoot, [string]$Gls3Home) {
    # Metadata-only evaluation: one version check, one shared deadline/output budget,
    # and no requested target. Raw MSBuild JSON stays in the private temporary root.
    $deadline = [System.Diagnostics.Stopwatch]::StartNew()
    $projects = @(
        @{ Id = 'ESL_NEW'; RelativePath = 'EntisGLS4.07.03\Makes\GLS4_VS2022\ESL_NEW\ESL_NEW.vcxproj' },
        @{ Id = 'GLS3_VS2005'; RelativePath = 'EntisGLS4.07.03\Makes\GLS4_VS2022\GLS3_VS2005\GLS3_VS2005.vcxproj' },
        @{ Id = 'GLS4_OpenGL'; RelativePath = 'EntisGLS4.07.03\Makes\GLS4_VS2022\GLS4_OpenGL\GLS4_OpenGL.vcxproj' }
    )
    $results = [System.Collections.Generic.List[object]]::new()
    $usedBytes = 0
    try {
        $version = Invoke-BoundedMsBuildDiagnostic -FilePath $MsBuildPath -Arguments @('-nologo', '-version') -OutputPrefix 'output-msbuild-version' -Deadline $deadline -OutputLimit 65536
        $usedBytes += $version.Bytes
        $versionMatch = if ($version.Status -eq 'exit' -and $version.ExitCode -eq 0) {
            [regex]::Match($version.StdoutText, '(?m)^\s*(\d+\.\d+(?:\.\d+){0,2})(?:\+[^\r\n]*)?\s*$')
        } else { [regex]::Match('', 'x') }
        if ($deadline.Elapsed.TotalSeconds -ge 30 -or -not $versionMatch.Success -or [version]$versionMatch.Groups[1].Value -lt [version]'17.8') {
            $reason = if ($deadline.Elapsed.TotalSeconds -ge 30) { 'deadline' } elseif (-not $versionMatch.Success) { 'version-unavailable' } else { 'unsupported-version' }
            foreach ($project in $projects) { $results.Add([pscustomobject]@{ Id = $project.Id; Status = $reason; Path = '' }) }
        } else {
            foreach ($project in $projects) {
                if ($deadline.Elapsed.TotalSeconds -ge 30 -or $usedBytes -ge 65536) {
                    $results.Add([pscustomobject]@{ Id = $project.Id; Status = 'budget-unavailable'; Path = '' })
                    continue
                }
                $path = Join-Path $ExtractionRoot $project.RelativePath
                if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
                    $results.Add([pscustomobject]@{ Id = $project.Id; Status = 'project-unavailable'; Path = '' })
                    continue
                }
                $remaining = 65536 - $usedBytes
                $queryArgs = @(('"{0}"' -f $path), '-nologo', '/p:Configuration=Release', '/p:Platform=Win32', ('/p:GLS3_HOME="{0}"' -f $Gls3Home), '-getProperty:ConfigurationType,TargetName,OutDir')
                $query = Invoke-BoundedMsBuildDiagnostic -FilePath $MsBuildPath -Arguments $queryArgs -OutputPrefix ("output-{0}" -f $project.Id) -Deadline $deadline -OutputLimit $remaining
                $usedBytes += $query.Bytes
                $status = if ($query.Status -ne 'exit') { 'query-unavailable' } elseif ($query.ExitCode -ne 0) { 'query-unavailable' } elseif ($deadline.Elapsed.TotalSeconds -ge 30) { 'deadline' } else { 'ok' }
                $results.Add([pscustomobject]@{ Id = $project.Id; Status = $status; Path = $query.Stdout })
            }
        }
        if ($deadline.Elapsed.TotalSeconds -ge 30) {
            foreach ($project in $projects) { Write-Status "Project output metadata: project=$($project.Id) status=unavailable type=unavailable target-name=unavailable extension=unavailable outdir=unavailable" }
            return
        }
        $python = Get-Command python -ErrorAction SilentlyContinue
        if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
        $remaining = 65536 - $usedBytes
        if (-not $python -or $remaining -le 0) {
            foreach ($project in $projects) { Write-Status "Project output metadata: project=$($project.Id) status=unavailable type=unavailable target-name=unavailable extension=unavailable outdir=unavailable" }
            return
        }
        $parserPath = Join-Path $buildRoot 'parse-project-output.py'
        @'
import json, re, sys
rows = []
for project_id, status, path in zip(sys.argv[1::3], sys.argv[2::3], sys.argv[3::3]):
    values = ('unavailable', 'unavailable', 'unavailable', 'unavailable')
    if status == 'ok':
        try:
            with open(path, 'rb') as stream: raw = stream.read(65537)
            if len(raw) <= 65536:
                obj = json.loads(raw.decode('utf-8-sig'))
                props = obj.get('Properties')
                if isinstance(props, dict) and all(isinstance(props.get(k), str) and props[k].strip() for k in ('ConfigurationType','TargetName','OutDir')):
                    config, target, outdir = (props[k].strip() for k in ('ConfigurationType','TargetName','OutDir'))
                    kinds = {'Application':'application','DynamicLibrary':'dynamic-library','StaticLibrary':'static-library','Utility':'utility','Makefile':'makefile'}
                    kind = kinds.get(config, 'other')
                    name = 'valid' if re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', target) else 'invalid'
                    normalized = outdir.replace('\\','/')
                    path_class = 'absolute' if re.match(r'^(?:[A-Za-z]:/|/)', normalized) else 'relative' if normalized and not any(ord(c)<32 or ord(c)==127 for c in normalized) else 'other'
                    values = (kind, name, 'unavailable', path_class)
                else: raise ValueError('incomplete')
            else: raise ValueError('oversize')
        except Exception: status = 'incomplete'
    if status != 'ok': values = ('unavailable','unavailable','unavailable','unavailable')
    rows.append('Project output metadata: project=%s status=%s type=%s target-name=%s extension=%s outdir=%s' % (project_id,status,*values))
for row in rows: print(row)
'@ | Set-Content -LiteralPath $parserPath -Encoding utf8
        $parserArgs = @('-B', ('"{0}"' -f $parserPath))
        foreach ($result in $results) { $parserArgs += @($result.Id, $result.Status, ('"{0}"' -f $result.Path)) }
        if ($deadline.Elapsed.TotalSeconds -ge 30) {
            foreach ($project in $projects) { Write-Status "Project output metadata: project=$($project.Id) status=unavailable type=unavailable target-name=unavailable extension=unavailable outdir=unavailable" }
            return
        }
        $parsed = Invoke-BoundedMsBuildDiagnostic -FilePath $python.Source -Arguments $parserArgs -OutputPrefix 'project-output-parser' -Deadline $deadline -OutputLimit ([Math]::Min(4096, $remaining))
        if ($parsed.Status -ne 'exit' -or $parsed.ExitCode -ne 0 -or $deadline.Elapsed.TotalSeconds -ge 30 -or $parsed.Bytes -gt 4096) {
            foreach ($project in $projects) { Write-Status "Project output metadata: project=$($project.Id) status=unavailable type=unavailable target-name=unavailable extension=unavailable outdir=unavailable" }
            return
        }
        $lines = @($parsed.StdoutText -split "`r?`n" | Where-Object { $_ })
        $validLines = @($lines | Where-Object { $_ -match '^Project output metadata: project=(ESL_NEW|GLS3_VS2005|GLS4_OpenGL) status=(ok|[a-z-]+) type=(application|dynamic-library|static-library|utility|makefile|other|unavailable) target-name=(valid|invalid|unavailable) extension=unavailable outdir=(absolute|relative|other|unavailable)$' })
        $projectIds = @($validLines | ForEach-Object { [regex]::Match($_, 'project=(ESL_NEW|GLS3_VS2005|GLS4_OpenGL)').Groups[1].Value })
        if ($lines.Count -ne 3 -or $validLines.Count -ne 3 -or ($projectIds -join ',') -ne 'ESL_NEW,GLS3_VS2005,GLS4_OpenGL') {
            foreach ($project in $projects) { Write-Status "Project output metadata: project=$($project.Id) status=unavailable type=unavailable target-name=unavailable extension=unavailable outdir=unavailable" }
            return
        }
        foreach ($line in $lines) { Write-Status $line }
        Write-Status 'Project output metadata is evaluated project state only; it does not establish produced files, linkage, runnable entrypoints, invocation, or runtime behavior.'
    } catch {
        if ($script:diagnosticStartupFailed -or -not $script:processSafeToCleanup) { throw }
        foreach ($project in $projects) { Write-Status "Project output metadata: project=$($project.Id) status=unavailable type=unavailable target-name=unavailable extension=unavailable outdir=unavailable" }
    } finally { $deadline.Stop() }
}

function Write-SolutionMembershipDiagnostics([string]$SourceDirectory) {
    $children = @(Get-ChildItem -LiteralPath $SourceDirectory -Directory -Filter 'oracle-probe-*' -ErrorAction Stop)
    if ($children.Count -ne 1) { throw 'Solution diagnostics require exactly one oracle-probe-* extraction child.' }
    $extractionRoot = (Resolve-Path -LiteralPath $children[0].FullName -ErrorAction Stop).Path
    if ([System.IO.Path]::GetDirectoryName($extractionRoot) -ne (Resolve-Path -LiteralPath $SourceDirectory).Path) {
        throw 'Solution diagnostics extraction child is not directly beneath source root.'
    }
    $relativePath = 'EntisGLS4.07.03/Makes/GLS4_VS2022/GLS4_VS2022.sln'
    $solutionPath = Join-Path $extractionRoot $relativePath.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
    if (-not (Test-Path -LiteralPath $solutionPath -PathType Leaf)) {
        Write-Status "Solution evidence: present=false project-declarations=unavailable exact-ESL_NEW-membership=unavailable path=$relativePath."
        return
    }
    $resolved = (Resolve-Path -LiteralPath $solutionPath -ErrorAction Stop).Path
    if (-not $resolved.StartsWith($extractionRoot + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'Exact solution path must remain beneath the unique extraction child.'
    }
    $maxBytes = 256 * 1024
    $maxLines = 4096
    # Enforce the cap on bytes consumed, not a racy pre-read file-size observation.
    $buffer = [byte[]]::new($maxBytes + 1)
    $stream = $null
    $readCount = 0
    try {
        $stream = [System.IO.File]::Open($resolved, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::Read)
        while ($readCount -lt $buffer.Length) {
            $read = $stream.Read($buffer, $readCount, $buffer.Length - $readCount)
            if ($read -eq 0) { break }
            $readCount += $read
        }
    } catch {
        Write-Status "Solution evidence: present=true project-declarations=unavailable exact-ESL_NEW-membership=unavailable status=read-invalid path=$relativePath."
        return
    } finally {
        if ($null -ne $stream) { $stream.Dispose() }
    }
    if ($readCount -gt $maxBytes) {
        Write-Status "Solution evidence: present=true project-declarations=unavailable exact-ESL_NEW-membership=unavailable status=byte-cap path=$relativePath."
        return
    }
    $encoding = [System.Text.UTF8Encoding]::new($false, $true)
    try { $text = $encoding.GetString($buffer, 0, $readCount) }
    catch {
        Write-Status "Solution evidence: present=true project-declarations=unavailable exact-ESL_NEW-membership=unavailable status=encoding-invalid path=$relativePath."
        return
    }
    $lines = [regex]::Split($text, "`r`n|`n|`r")
    if ($lines.Count -gt 1 -and ($text.EndsWith("`n") -or $text.EndsWith("`r"))) {
        $lines = $lines[0..($lines.Count - 2)]
    }
    if ($lines.Count -gt $maxLines) {
        Write-Status "Solution evidence: present=true project-declarations=unavailable exact-ESL_NEW-membership=unavailable status=line-cap path=$relativePath."
        return
    }
    $declarations = 0
    $membership = $false
    $malformed = $false
    foreach ($line in $lines) {
        if ($line -match '^\s*Project\s*\(') {
            $match = [regex]::Match($line, '^\s*Project\("\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}"\)\s*=\s*"[^"]*"\s*,\s*"([^"]+)"\s*,\s*"\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}"\s*$')
            if (-not $match.Success) { $malformed = $true; break }
            $declarations++
            $member = $match.Groups[1].Value.Replace('/', '\')
            if ([string]::Equals($member, 'ESL_NEW\ESL_NEW.vcxproj', [System.StringComparison]::OrdinalIgnoreCase)) { $membership = $true }
        }
    }
    if ($malformed) {
        Write-Status "Solution evidence: present=true project-declarations=unavailable exact-ESL_NEW-membership=unavailable status=malformed path=$relativePath."
        return
    }
    Write-Status "Solution evidence: present=true project-declarations=$declarations exact-ESL_NEW-membership=$membership status=ok path=$relativePath; limits=256KiB/4096-lines."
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
    $cotophaHeader = 'EntisGLS4.07.03/Cotopha/Include/common/esl/esl_object.h'
    $cotophaHeaderPath = Join-Path $extractionRoot $cotophaHeader.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
    $cotophaHeaderExists = Test-Path -LiteralPath $cotophaHeaderPath -PathType Leaf
    Write-Status "Staging dependency: path=$cotophaHeader exists=$([bool]$cotophaHeaderExists)"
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
    $all = @(Get-CimInstance -ClassName Win32_Process -OperationTimeoutSec 5 -ErrorAction Stop | Select-Object ProcessId, ParentProcessId)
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

    Write-SolutionMembershipDiagnostics -SourceDirectory $sourceRoot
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
        $target = $targets[0]
        Write-EvaluatedMsBuildDiagnostics -MsBuildPath $msbuildPath -ProjectPath $targets[0].FullName -Gls3Home $gls3Home
        Write-EvaluatedProjectOutputDiagnostics -MsBuildPath $msbuildPath -ExtractionRoot $extractionRoot -Gls3Home $gls3Home
        # Validate one exact staged candidate; never search elsewhere or widen the include path.
        $candidateRelative = 'EntisGLS4.07.03\Cotopha\Include\common'
        $candidateHeaderRelative = 'EntisGLS4.07.03\Cotopha\Include\common\esl\esl_object.h'
        $candidatePath = Join-Path $extractionRoot $candidateRelative
        $candidateHeader = Join-Path $extractionRoot $candidateHeaderRelative
        $candidateAvailable = $false
        $candidateReason = 'staged-candidate-unavailable'
        try {
            if ((Test-Path -LiteralPath $candidatePath -PathType Container -ErrorAction Stop) -and
                (Test-Path -LiteralPath $candidateHeader -PathType Leaf -ErrorAction Stop)) {
                $resolvedCandidate = (Resolve-Path -LiteralPath $candidatePath -ErrorAction Stop).Path
                $resolvedHeader = (Resolve-Path -LiteralPath $candidateHeader -ErrorAction Stop).Path
                $candidateRelativeResolved = [System.IO.Path]::GetRelativePath($extractionRoot, $resolvedCandidate)
                $headerRelativeResolved = [System.IO.Path]::GetRelativePath($extractionRoot, $resolvedHeader)
                $expectedCandidate = Join-Path $extractionRoot $candidateRelative
                $expectedHeader = Join-Path $extractionRoot $candidateHeaderRelative
                if ([System.IO.Path]::IsPathRooted($candidateRelativeResolved) -or
                    $candidateRelativeResolved -eq '..' -or $candidateRelativeResolved.StartsWith("..$([System.IO.Path]::DirectorySeparatorChar)", [System.StringComparison]::OrdinalIgnoreCase) -or
                    [System.IO.Path]::GetFullPath($resolvedCandidate) -ne [System.IO.Path]::GetFullPath($expectedCandidate) -or
                    [System.IO.Path]::IsPathRooted($headerRelativeResolved) -or
                    $headerRelativeResolved -eq '..' -or $headerRelativeResolved.StartsWith("..$([System.IO.Path]::DirectorySeparatorChar)", [System.StringComparison]::OrdinalIgnoreCase) -or
                    [System.IO.Path]::GetFullPath($resolvedHeader) -ne [System.IO.Path]::GetFullPath($expectedHeader)) {
                    $candidateReason = 'staged-candidate-containment-invalid'
                } else { $candidateAvailable = $true; $candidateReason = 'validated-exact-staged-candidate' }
            }
        } catch {
            $candidateAvailable = $false
            $candidateReason = 'staged-candidate-validation-error'
        }
        Write-Status "Build candidate: $candidateReason."
        # Attempt 1 is byte-for-byte the prior baseline argv and receives the inherited environment unchanged.
        for ($attempt = 1; $attempt -le 2; $attempt++) {
            if ($attempt -eq 2 -and -not $candidateAvailable) { break }
            if ($attempt -eq 2 -and $buildAttempts -ne 1) { throw 'Candidate build requires exactly one completed baseline attempt.' }
            $process = $null
            $nextAttempt = $buildAttempts + 1
            $outDir = Join-Path $buildRoot ("out-{0}" -f $nextAttempt)
            if ($attempt -eq 2) {
                try { New-Item -ItemType Directory -Path $outDir -ErrorAction Stop | Out-Null }
                catch { $candidateAvailable = $false; $candidateReason = 'candidate-setup-or-launch-failed'; break }
            } else {
                New-Item -ItemType Directory -Path $outDir -ErrorAction Stop | Out-Null
            }
            $stdoutLog = Join-Path $buildRoot ("msbuild-{0}.stdout.log" -f $nextAttempt)
            $stderrLog = Join-Path $buildRoot ("msbuild-{0}.stderr.log" -f $nextAttempt)
            $arguments = @(("`"{0}`"" -f $target.FullName), '/nologo', '/m:1', '/t:Build', '/p:Configuration=Release', '/p:Platform=Win32', ("/p:OutDir=`"{0}`"" -f $outDir), ("/p:GLS3_HOME=`"{0}`"" -f $gls3Home))
            if ($attempt -eq 1) {
                $process = Start-Process -FilePath $msbuildPath -ArgumentList $arguments -PassThru -Wait:$false -NoNewWindow -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
            } else {
                try {
                    if (-not (Get-Command Start-Process).Parameters.ContainsKey('Environment')) { throw 'candidate-environment-unsupported' }
                    $parentInclude = [System.Environment]::GetEnvironmentVariable('INCLUDE', 'Process')
                    $candidateInclude = if ([string]::IsNullOrEmpty($parentInclude)) { $resolvedCandidate } else { $parentInclude + [System.IO.Path]::PathSeparator + $resolvedCandidate }
                    $process = Start-Process -FilePath $msbuildPath -ArgumentList $arguments -Environment @{ INCLUDE = $candidateInclude } -PassThru -Wait:$false -NoNewWindow -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
                } catch {
                    $candidateAvailable = $false
                    $candidateReason = 'candidate-setup-or-launch-failed'
                    break
                }
            }
            $buildAttempts = $nextAttempt
            if (-not $process.WaitForExit(480000)) {
                $processSafeToCleanup = $false
                $childIds = @(Get-DescendantProcessIds -ParentId $process.Id)
                try { $process.Kill($true) } catch { }
                if (-not (Wait-ProcessTreeExit -RootProcess $process -ChildIds $childIds -TimeoutSeconds 30)) {
                    throw "MSBuild timed out and process tree did not exit within bounded 30-second cleanup wait; refusing to remove temporary root $root."
                }
                $processSafeToCleanup = $true
                $variant = if ($attempt -eq 1) { 'baseline' } else { 'candidate' }
                $buildOutcomes.Add("${variant}:timeout:$($target.Extension):terminated")
            } elseif ($process.ExitCode -eq 0) {
                $variant = if ($attempt -eq 1) { 'baseline' } else { 'candidate' }
                $buildOutcomes.Add("${variant}:success:$($target.Extension)")
            } else {
                $variant = if ($attempt -eq 1) { 'baseline' } else { 'candidate' }
                $buildOutcomes.Add("${variant}:failed:$($target.Extension):exit-$($process.ExitCode)")
            }
            Write-BuildDiagnostics -Variant $variant -StdoutPath $stdoutLog -StderrPath $stderrLog
        }
        if (-not $candidateAvailable) { Write-Status "Build candidate: skipped ($candidateReason); no alternate path searched." }
        Write-Status "Build: attempts=$buildAttempts outcomes=$($buildOutcomes -join ','); per-attempt timeout=8 minutes; diagnostic logs were kept only in temporary storage."
    }
    Write-Status 'Result: acquisition/discovery/build observations are feasibility-only, not runtime compatibility evidence.'
} catch {
    Write-Status ("Failure at stage={0}: {1}" -f $stage, $_.Exception.Message)
    if ($stage -eq 'acquisition' -or $script:diagnosticStartupFailed -or -not $processSafeToCleanup) { exit 1 }
} finally {
    $cleanupFailure = $null
    if (-not $processSafeToCleanup) {
        $cleanupFailure = "Cleanup refused: an MSBuild process tree or diagnostic output pump may still use temporary root $root."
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
