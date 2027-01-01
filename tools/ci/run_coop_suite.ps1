# Runs the coop test suite headless (set SDL_VIDEODRIVER/SDL_AUDIODRIVER=dummy in the
# caller's env). Exits nonzero if any non-quarantined test fails. Shared by both CI
# workflows so the quarantine list and the one-attempt rule live in exactly one place.
# Per-test durations go to the console and, on CI, to the run's Summary page
# ($GITHUB_STEP_SUMMARY) as a slowest-first table.
#
# CI runs this sharded: tools/ci/plan_shards.ps1 splits the suite by measured runtime
# and each shard job passes -PlanFile/-Shard. -TimingsOut writes this shard's measured
# durations, which the coop-tests job merges back into the cache that feeds the next
# run's plan, so a new test gets a real weight after one run.
#
#   ./tools/ci/run_coop_suite.ps1                                   # whole suite
#   ./tools/ci/run_coop_suite.ps1 -PlanFile p.json -Shard 2         # one shard
#   ./tools/ci/run_coop_suite.ps1 -PlanFile p.json -Shard 2 -ListOnly
#
# -LogDir <dir> (CI's shard step and tools/ci/run_local_suite.ps1) also writes each test's stdout +
# stderr to <dir>/<test>.log; without it the child inherits the console exactly as before. A test that did not pass
# also leaves its games' logs in <dir>/failed/<test>/ (Save-FailedTestLogs).
# -TimingsOut is rewritten after every test, so a shard cancelled mid-run (the CI job cap)
# still leaves the PASS timings it measured.
param(
  [string]$PlanFile,
  [int]$Shard,
  [string]$TimingsOut,
  [string]$LogDir,
  [switch]$ListOnly
)
$ErrorActionPreference = "Stop"

# Use the platform's normal Python command. setup-python provides both names on CI,
# but this also keeps local macOS/Linux runs working when only python3 is installed.
$python = if ($env:OS -eq "Windows_NT") { "python" } else { "python3" }

# Ensure the harness's Python deps. test_save_upgrade{,_flow}.py parse the two-document
# save streams with PyYAML; the CI runners do not ship it. Install once, only if missing
# (a no-op on dev machines that already have it). No stderr redirect: under
# ErrorActionPreference=Stop a redirected native stderr can raise NativeCommandError; an
# unredirected ImportError traceback is harmless (only prints on the miss, before install).
& $python -c "import yaml"
if ($LASTEXITCODE -ne 0) {
  Write-Host "installing pyyaml (required by the save-upgrade tests)..."
  & $python -m pip install --quiet --disable-pip-version-check pyyaml
  if ($LASTEXITCODE -ne 0) { throw "failed to install pyyaml" }
}

# Discover the checkout's actual harness so the suite never goes stale.
# Join-Path keeps this script usable on Windows, Linux, and macOS.
$testDir = Join-Path (Get-Location) "tools/coop_test"
. (Join-Path $PSScriptRoot "coop_tests.ps1")   # the same discovery as plan_shards.ps1
$found = Get-CoopTests $testDir
$tests = $found.Tests
if ($found.Waiting.Count) { Write-Host "not run, not under 'run' in many_games.json: $($found.Waiting -join ', ')" }

if ($PlanFile) {
  if (-not $Shard) { throw "-PlanFile requires -Shard" }
  $plan = Get-Content $PlanFile -Raw | ConvertFrom-Json
  $mine = @($plan.shards."$Shard")
  if (-not $mine) { throw "shard $Shard is not in $PlanFile (of=$($plan.of))" }
  # The plan comes from the same discovery on the same commit; if it does not, some
  # test belongs to no shard and would silently go untested. Fail loudly instead.
  $planned = @($plan.shards.PSObject.Properties.Value | ForEach-Object { $_ })
  $missing = @($tests | Where-Object { $planned -notcontains $_ })
  if ($missing.Count) { throw "stale shard plan; test(s) assigned to no shard: $($missing -join ', ')" }
  $tests = @($mine | Sort-Object)   # a caller may plan a test by name that the discovery leaves out
  Write-Host "shard $Shard/$($plan.of): $($tests.Count) test(s)"
}

if ($ListOnly) { $tests; exit 0 }   # to stdout, so callers can diff the shard split

# Known-broken on main (real failures, not flakes) - run but do not gate.
# Add entries here if a test regresses; remove them as they are fixed so they gate
# again. Empty = the whole suite gates (all green as of 2026-07-15).
$quarantine = @()

# --- Per-test time budgets ------------------------------------------------------
# There is no shard wall-clock timeout any more (the CI step used to cap the whole
# shard at 25 min; removed because the suite only grows). Enforcement is per-test
# instead: a test that FINISHES over its budget fails the suite even if it passed,
# and a test still running at hard_kill_multiplier x its budget is killed (with the
# game subtree it spawned) and failed, so a hang can never wedge a shard. Budgets +
# exceptions live in tools/coop_test/slow_test_exceptions.json and are shared
# verbatim with tools/coop_test/run_parallel.py (same JSON, two parsers).
$budgetFile    = Join-Path $testDir "slow_test_exceptions.json"
$defaultBudget = 180.0
$hardKillMult  = 2.0
$maxBudget     = 900.0
$budgetMap     = @{}
if (Test-Path $budgetFile) {
  $bc = Get-Content $budgetFile -Raw | ConvertFrom-Json
  if ($null -ne $bc.default_budget_s)     { $defaultBudget = [double]$bc.default_budget_s }
  if ($null -ne $bc.hard_kill_multiplier) { $hardKillMult  = [double]$bc.hard_kill_multiplier }
  if ($null -ne $bc.max_budget_s)         { $maxBudget     = [double]$bc.max_budget_s }
  if ($bc.exceptions) {
    foreach ($p in $bc.exceptions.PSObject.Properties) {
      $b = [double]$p.Value.budget_s
      if ($b -gt $maxBudget) {
        throw "${budgetFile}: '$($p.Name)' budget ${b}s exceeds max_budget_s ${maxBudget}s (no unlimited budgets)"
      }
      $budgetMap[$p.Name] = $b
    }
  }
  Write-Host "budgets: default ${defaultBudget}s, hard-kill ${hardKillMult}x, $($budgetMap.Count) exception(s), cap ${maxBudget}s"
} else {
  Write-Host "WARNING: $budgetFile not found; every test uses the ${defaultBudget}s default budget"
}
# Resolve python to a full path so the .NET process launcher below does not depend
# on PATH search semantics.
$pythonExe = (Get-Command $python).Source

# Run one test with a hard-kill ceiling. Returns Rc / Seconds / TimedOut. The child
# inherits our stdout/stderr (UseShellExecute=$false, no redirection) so test output
# still streams into the console (the path without -LogDir). On the ceiling we kill the whole process tree - on
# Windows via taskkill /T (the python test spawns the game exe), elsewhere best-effort.
function Invoke-BudgetedTest {
  param([string]$Exe, [string]$TestPath, [int]$HardKillMs)
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName        = $Exe
  $psi.Arguments       = '"' + $TestPath + '"'
  $psi.UseShellExecute = $false
  $sw = [System.Diagnostics.Stopwatch]::StartNew()
  $p  = [System.Diagnostics.Process]::Start($psi)
  if ($p.WaitForExit($HardKillMs)) {
    $sw.Stop()
    return [pscustomobject]@{ Rc = $p.ExitCode; Seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1); TimedOut = $false }
  }
  $sw.Stop()
  if ($env:OS -eq "Windows_NT") {
    & taskkill /F /T /PID $p.Id > $null 2>&1
  } else {
    try { Stop-Process -Id $p.Id -Force -ErrorAction Stop } catch {}
  }
  try { $p.WaitForExit(15000) | Out-Null } catch {}
  return [pscustomobject]@{ Rc = 124; Seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1); TimedOut = $true }
}

# -LogDir only: Invoke-BudgetedTest with the child's stdout / stderr read line by line and
# written both to this console (stdout / stderr as before) and to $LogPath. Same budget,
# hard-kill and result shape. After the test exits, a game it left running may still hold
# the pipes open, so reading stops 10 s after the exit at the latest.
function Invoke-LoggedTest {
  param([string]$Exe, [string]$TestPath, [int]$HardKillMs, [string]$LogPath)
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName               = $Exe
  $psi.Arguments              = '"' + $TestPath + '"'
  $psi.UseShellExecute        = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError  = $true
  $log = New-Object System.IO.StreamWriter($LogPath, $false, (New-Object System.Text.UTF8Encoding($false)))
  $log.AutoFlush = $true
  $sw = [System.Diagnostics.Stopwatch]::StartNew()
  $p  = [System.Diagnostics.Process]::Start($psi)
  $readers = @($p.StandardOutput, $p.StandardError)
  $sinks   = @([Console]::Out, [Console]::Error)
  $tasks   = @($readers[0].ReadLineAsync(), $readers[1].ReadLineAsync())
  $exitAt  = $null
  $killAt  = $null
  try {
    while ($true) {
      $live = @(0, 1 | Where-Object { $null -ne $tasks[$_] })
      if (-not $live.Count) {
        # a test closes its output a moment before its process ends, and the exit code is there only then
        if ($p.HasExited) { break }
        Start-Sleep -Milliseconds 20
      } else {
        [void][System.Threading.Tasks.Task]::WaitAny([System.Threading.Tasks.Task[]]@($live | ForEach-Object { $tasks[$_] }), 100)
      }
      foreach ($i in $live) {
        if (-not $tasks[$i].IsCompleted) { continue }
        $line = $tasks[$i].Result
        if ($null -eq $line) { $tasks[$i] = $null; continue }
        $sinks[$i].WriteLine($line)
        $log.WriteLine($line)
        $tasks[$i] = $readers[$i].ReadLineAsync()
      }
      if ($null -eq $exitAt -and $p.HasExited) { $exitAt = $sw.Elapsed }
      if ($null -eq $exitAt -and $null -eq $killAt -and $sw.ElapsedMilliseconds -ge $HardKillMs) {
        $killAt = $sw.Elapsed
        if ($env:OS -eq "Windows_NT") {
          & taskkill /F /T /PID $p.Id > $null 2>&1
        } else {
          try { Stop-Process -Id $p.Id -Force -ErrorAction Stop } catch {}
        }
      }
      if ($null -ne $exitAt -and ($sw.Elapsed - $exitAt).TotalSeconds -ge 10) { break }
      if ($null -ne $killAt -and ($sw.Elapsed - $killAt).TotalSeconds -ge 15) { break }
    }
  } finally {
    $log.Close()
  }
  if ($null -ne $killAt) {
    try { $p.WaitForExit(15000) | Out-Null } catch {}
    return [pscustomobject]@{ Rc = 124; Seconds = [math]::Round($killAt.TotalSeconds, 1); TimedOut = $true }
  }
  if ($null -eq $exitAt) { $exitAt = $sw.Elapsed }
  return [pscustomobject]@{ Rc = $p.ExitCode; Seconds = [math]::Round($exitAt.TotalSeconds, 1); TimedOut = $false }
}

# -LogDir only: the line of a test's log that says that one of its games crashed, or $null. A test can miss that: the
# game it closes at its end crashes, and all its checks have passed. The same rule as crash_in_log() of
# tools/coop_test/run_parallel.py: a file that crashes a game on purpose has the line CRASHES_A_GAME = True.
function Find-GameCrash {
  param([string]$TestPath, [string]$LogPath)
  if (Select-String -LiteralPath $TestPath -Pattern '^CRASHES_A_GAME = True' -CaseSensitive -Quiet) { return $null }
  $hit = Select-String -LiteralPath $LogPath -Pattern '^OpenXcom has crashed|^\[harness-crash\] \{' -CaseSensitive |
    Where-Object { $_.Line -notmatch '"crashLog": null' } | Select-Object -First 1
  if (-not $hit) { return $null }
  return $hit.Line.Substring(0, [math]::Min(200, $hit.Line.Length))
}

# Feeds the next run's plan. PASSes only: a failing test bails out early and its
# duration says nothing about how long the test actually takes. Written through a
# temp file so a reader never sees half a file.
function Write-ShardTimings {
  $timings = [ordered]@{}
  foreach ($r in ($results | Where-Object { $_.Status -eq "PASS" } | Sort-Object Test)) { $timings[$r.Test] = $r.Seconds }
  $timings | ConvertTo-Json -Depth 2 | Set-Content "$TimingsOut.tmp" -Encoding utf8
  Move-Item -LiteralPath "$TimingsOut.tmp" -Destination $TimingsOut -Force
  return $timings.Count
}
# -LogDir only, after a test that did not pass and before the next one starts: the logs its games wrote, copied to $Dest.
# TEXT FILES ONLY, named one by one (openxcom.log, crash_*.log): CI uploads -LogDir from a public repository, where
# anybody can download it, so no crash dump, no save and no game data may get in. The user folders are the ones
# run_parallel.py --fail-copy-dir takes: this slot's, with an openxcom.log written since the test started. The crash
# folder is this slot's (harness.CRASH_DIR). A file that cannot be copied is named and never fails the suite.
function Save-FailedTestLogs([datetime]$Started, [string]$Dest) {
  $slot  = if ($env:OXC_HARNESS_SLOT) { [int]$env:OXC_HARNESS_SLOT } else { 0 }
  $temp  = if ($env:TEMP) { $env:TEMP } else { [IO.Path]::GetTempPath() }
  $exe   = if ($env:OXC_TEST_EXE) { $env:OXC_TEST_EXE } else { Join-Path $testDir "..\..\bin\x64\Release\OpenXcom.exe" }
  $files = @()
  foreach ($d in @(Get-ChildItem (Join-Path $temp "oxc-coop-test\s$($slot)_*") -Directory -ErrorAction SilentlyContinue)) {
    $files += @{ From = Join-Path $d.FullName "openxcom.log"; To = Join-Path $Dest $d.Name }
  }
  foreach ($f in @(Get-ChildItem (Join-Path (Split-Path $exe) "crashlogs\s$slot\crash_*.log") -File -ErrorAction SilentlyContinue)) {
    $files += @{ From = $f.FullName; To = Join-Path $Dest "crashlogs" }
  }
  foreach ($f in $files) {
    try {
      if (-not (Test-Path -LiteralPath $f.From -PathType Leaf) -or (Get-Item -LiteralPath $f.From).LastWriteTime -lt $Started) { continue }
      New-Item -ItemType Directory -Force $f.To -ErrorAction Stop | Out-Null
      Copy-Item -LiteralPath $f.From -Destination $f.To -ErrorAction Stop
    } catch { Write-Host "  !! $($f.From) was not kept: $_" }
  }
}

if ($LogDir) {
  # Absolute, so the .NET StreamWriter (process cwd) and New-Item (PowerShell location) agree.
  $LogDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($LogDir)
  New-Item -ItemType Directory -Force $LogDir | Out-Null
}

$results = @()
$fail = 0
foreach ($t in $tests) {
  $testPath = Join-Path $testDir "$t.py"
  $budget   = if ($budgetMap.ContainsKey($t)) { $budgetMap[$t] } else { $defaultBudget }
  $hardMs   = [int][math]::Ceiling($budget * $hardKillMult * 1000.0)

  $started = Get-Date
  $r = if ($LogDir) { Invoke-LoggedTest $pythonExe $testPath $hardMs (Join-Path $LogDir "$t.log") }
       else         { Invoke-BudgetedTest $pythonExe $testPath $hardMs }
  $attempts = 1   # one attempt per test, never a retry: a rerun hides a flaky test
  $rc         = $r.Rc
  $secs       = $r.Seconds
  $timedOut   = $r.TimedOut
  $overBudget = ($rc -eq 0 -and -not $timedOut -and $secs -gt $budget)
  $crash      = if ($LogDir -and $rc -eq 0 -and -not $timedOut) { Find-GameCrash $testPath (Join-Path $LogDir "$t.log") } else { $null }

  # Classify. Precedence: hang > real failure > over-budget > a game crashed > pass. Quarantine
  # downgrades any of the failure kinds to a non-gating KNOWN-FAIL.
  $reason = $null
  if ($timedOut) {
    $hardS  = [math]::Round($budget * $hardKillMult, 1)
    $reason = "BUDGET HARD-KILL: $t still running after ${hardS}s ($($hardKillMult)x its $($budget)s budget) - killed as a hung test"
    $isFail = $true
  } elseif ($rc -ne 0) {
    $isFail = $true
  } elseif ($overBudget) {
    $reason = "BUDGET EXCEEDED: $t took ${secs}s > $($budget)s budget - re-engineer the test or add a justified exception"
    $isFail = $true
  } elseif ($crash) {
    $reason = "A GAME CRASHED: $t passed its checks, but its log says: $crash"
    $isFail = $true
  } else {
    $isFail = $false
  }

  if (-not $isFail)                 { $status = "PASS" }
  elseif ($quarantine -contains $t) { $status = "KNOWN-FAIL" }
  else                              { $status = "FAIL"; $fail++ }

  $note = @()
  if ($status -eq "KNOWN-FAIL") { $note += "quarantined" }
  if ($timedOut)                { $note += "HANG rc=124" }
  elseif ($rc -ne 0)            { $note += "rc=$rc" }
  elseif ($overBudget)          { $note += "over ${budget}s budget" }
  elseif ($crash)               { $note += "a game crashed" }
  $suffix = if ($note) { " ($($note -join ', '))" } else { "" }
  Write-Host ("{0,-11} {1,8:N1}s  {2}{3}" -f $status, $secs, $t, $suffix)
  if ($reason -and $status -eq "FAIL") { Write-Host "::error::$reason" }
  if ($LogDir -and $isFail) { Save-FailedTestLogs $started (Join-Path $LogDir "failed\$t") }

  $results += [pscustomobject]@{ Test = $t; Status = $status; Seconds = $secs; Attempts = $attempts; Rc = $rc; Budget = $budget; OverBudget = $overBudget; TimedOut = $timedOut }
  if ($TimingsOut) { $null = Write-ShardTimings }
}

if ($TimingsOut) {
  $n = Write-ShardTimings
  Write-Host "wrote $n timing(s) to $TimingsOut"
}

# Duration table on the Actions run Summary page, slowest first, so the tests
# dominating CI wall time are visible without opening the logs.
if ($env:GITHUB_STEP_SUMMARY) {
  $total = [math]::Round(($results | Measure-Object Seconds -Sum).Sum, 1)
  $title = if ($PlanFile) { "Coop test durations - shard $Shard (total $($total)s)" } else { "Coop test durations (total $($total)s)" }
  $md = @("## $title", "",
          "| Test | Status | Duration | Budget | Attempts |", "| --- | --- | ---: | ---: | ---: |")
  foreach ($r in ($results | Sort-Object Seconds -Descending)) {
    $md += "| $($r.Test) | $($r.Status) | $($r.Seconds)s | $($r.Budget)s | $($r.Attempts) |"
  }
  $md -join "`n" | Add-Content $env:GITHUB_STEP_SUMMARY
}

if ($fail -gt 0) { throw "$fail non-quarantined test(s) failed" }
exit 0
