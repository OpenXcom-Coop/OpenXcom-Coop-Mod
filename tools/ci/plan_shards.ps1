# Splits the coop suite into N shards of roughly equal RUNTIME (not equal test count)
# and writes the assignment to a JSON plan the shard jobs consume.
#
# Weights: the checked-in tools/ci/test_weights.json, with the previous CI run's measured
# durations (-Timings, restored from the Actions cache) laid on top: a cached time wins
# for the tests it has, the checked-in weights fill the rest (a cache restored from
# another branch lacks the tests this branch added). A test in neither file gets the
# median, which is close enough - greedy LPT tolerates large weight error.
#
# The plan is computed ONCE per run, here, and handed to every shard, so all shards
# agree on the split even if a concurrent run refreshes the cache mid-flight.
#
# A test with three or four games (coop_tests.ps1) is planned like any other: a shard runs one
# test at a time, so it has the machine for itself. A caller that runs several shards on one
# machine gives -ManyOf <n>: these tests then go to n shards of their own, Of + 1 to Of + n, which
# the caller starts when the others have ended. The plan's `games` names every test with more
# than two games.
#
# Usage: ./tools/ci/plan_shards.ps1 [-Of 7] [-ManyOf 0] [-Timings <json>] [-Out shard-plan.json]
param(
  [int]$Of = 7,
  [int]$ManyOf = 0,
  [string]$Timings,
  [string]$Out = "shard-plan.json"
)
$ErrorActionPreference = "Stop"

# Same discovery the suite uses, so the plan can never disagree with the runner.
. (Join-Path $PSScriptRoot "coop_tests.ps1")
$testDir = Join-Path (Get-Location) "tools/coop_test"
$found = Get-CoopTests $testDir
$tests = $found.Tests
$games = $found.Games

$weights = @{}
$inputs = @()
foreach ($f in @((Join-Path (Get-Location) "tools/ci/test_weights.json"), $Timings)) {
  if ($f -and (Test-Path $f)) {
    (Get-Content $f -Raw | ConvertFrom-Json).PSObject.Properties |
      ForEach-Object { $weights[$_.Name] = [double]$_.Value }
    $inputs += $f
  }
}
$source = if ($inputs.Count) { $inputs -join " + " } else { "none" }

$known = @($tests | Where-Object { $weights.ContainsKey($_) } | ForEach-Object { $weights[$_] })
$median = if ($known.Count) { ($known | Sort-Object)[[int]($known.Count / 2)] } else { 10.0 }
$unknown = @($tests | Where-Object { -not $weights.ContainsKey($_) })

# Greedy LPT: heaviest test first into the lightest shard. Within ~1% of optimal
# here because the longest single test is a small fraction of a shard.
$bins = @(1..($Of + $ManyOf) | ForEach-Object { [pscustomobject]@{ Shard = $_; Seconds = 0.0; Tests = @() } })
foreach ($t in ($tests | Sort-Object @{ Expression = { if ($weights.ContainsKey($_)) { $weights[$_] } else { $median } } } -Descending)) {
  $w = if ($weights.ContainsKey($t)) { $weights[$t] } else { $median }
  $many = $ManyOf -gt 0 -and $games[$t] -gt 2
  $b = $bins | Where-Object { $ManyOf -eq 0 -or ($_.Shard -gt $Of) -eq $many } | Sort-Object Seconds | Select-Object -First 1
  $b.Seconds += $w
  $b.Tests += $t
}

$plan = [ordered]@{
  of      = $Of
  source  = $source
  median  = $median
  unknown = $unknown
  games   = [ordered]@{}
  shards  = [ordered]@{}
}
foreach ($t in ($tests | Where-Object { $games[$_] -gt 2 })) { $plan.games[$t] = $games[$t] }
foreach ($b in $bins) { $plan.shards["$($b.Shard)"] = $b.Tests }
$plan | ConvertTo-Json -Depth 5 | Set-Content $Out -Encoding utf8

$first = @($bins | Where-Object { $_.Shard -le $Of })
$span = ($first | Measure-Object Seconds -Maximum).Maximum - ($first | Measure-Object Seconds -Minimum).Minimum
Write-Host ("plan: {0} tests -> {1} shards, weights from {2}" -f $tests.Count, $Of, $source)
if ($unknown.Count) { Write-Host ("  {0} test(s) with no recorded time, assumed {1}s: {2}" -f $unknown.Count, $median, ($unknown -join ', ')) }
if ($found.Waiting.Count) { Write-Host "  not planned, not under 'run' in many_games.json: $($found.Waiting -join ', ')" }
foreach ($b in $bins) {
  $m = @($b.Tests | Where-Object { $games[$_] -gt 2 }).Count
  Write-Host ("  shard {0}: {1,2} tests, ~{2,6:N0}s{3}" -f $b.Shard, $b.Tests.Count, $b.Seconds, $(if ($m) { ", $m with 3 or 4 games" } else { "" }))
}
Write-Host ("  slowest-vs-fastest spread: {0:N0}s" -f $span)

if ($env:GITHUB_STEP_SUMMARY) {
  $md = @("## Shard plan ($($tests.Count) tests, weights from $source)", "",
          "| Shard | Tests | Estimated |", "| --- | ---: | ---: |")
  foreach ($b in $bins) { $md += "| $($b.Shard) | $($b.Tests.Count) | $([math]::Round($b.Seconds))s |" }
  if ($unknown.Count) { $md += ""; $md += "New/unweighted tests assumed ${median}s: $($unknown -join ', ')" }
  if ($found.Waiting.Count) { $md += ""; $md += "Not planned, not under 'run' in many_games.json: $($found.Waiting -join ', ')" }
  $md -join "`n" | Add-Content $env:GITHUB_STEP_SUMMARY
}
exit 0
