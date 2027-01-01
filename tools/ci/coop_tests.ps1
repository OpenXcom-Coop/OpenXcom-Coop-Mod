# Which test files a run of the coop suite takes, and how many games each of them starts.
# Dot-sourced by plan_shards.ps1, run_coop_suite.ps1 and run_local_suite.ps1, so that the
# planner and the runners never disagree. tools/coop_test/run_parallel.py has the same rules.

# How many games a test file starts: the number in its line "GAMES = 3" or "GAMES = 4" at the
# start of a line, else 2.
function Get-TestGames([string]$Path) {
  $line = Select-String -LiteralPath $Path -Pattern '^GAMES\s*=\s*(\d+)' | Select-Object -First 1
  if ($line) { return [int]$line.Matches[0].Groups[1].Value }
  return 2
}

# boot_check + every test_*.py of $TestDir, by name, sorted, without
#   - the tests of local_only_tests.json (mod installs, private saves, CLI arguments)
#   - the tests with more than two games that many_games.json does not name under "run": .Waiting
# .Tests = the names, .Games = @{ name = number of games }, for every name in .Tests.
function Get-CoopTests([string]$TestDir) {
  $names = @(Get-ChildItem (Join-Path $TestDir "boot_check.py"), (Join-Path $TestDir "test_*.py") |
             Select-Object -ExpandProperty BaseName | Sort-Object)
  $localOnly = @((Get-Content (Join-Path $TestDir "local_only_tests.json") -Raw | ConvertFrom-Json).tests.PSObject.Properties.Name)
  $many = @((Get-Content (Join-Path $TestDir "../ci/many_games.json") -Raw | ConvertFrom-Json).run)
  $games = @{}
  $waiting = @()
  $tests = @()
  foreach ($n in $names) {
    if ($localOnly -contains $n) { continue }
    $g = Get-TestGames (Join-Path $TestDir "$n.py")
    if ($g -gt 2 -and $many -notcontains $n) { $waiting += "$n ($g games)"; continue }
    $tests += $n
    $games[$n] = $g
  }
  return [pscustomobject]@{ Tests = $tests; Games = $games; Waiting = $waiting }
}
