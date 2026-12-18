<#
.SYNOPSIS
Switches this PC back to an earlier deployed version. The database is left as it is.

.DESCRIPTION
Starts the images of the previous version, or of -To, and checks them. Runs saved since the deploy stay.
If the earlier version cannot read the database, restore the backup made by that deploy with restore.ps1.
Exit codes: 0 rolled back, 1 the earlier version failed its checks.

.PARAMETER To
The tag to start. Defaults to the version deployed before the current one.

.PARAMETER Force
Roll back even if runs are active. They end as interrupted.
#>
param([string] $To, [switch] $Force)

trap { Write-Host "ERROR: $_" -ForegroundColor Red; exit 2 }
. "$PSScriptRoot\common.ps1"

$state = Get-DeployState
$target = if ($To) { $To } else { $state.previous }
if (-not $target) { throw 'No earlier version is recorded. Pass -To <tag>.' }
if ($target -eq $state.current) { Write-Host "$target is already running."; exit 0 }
if (-not (Test-ImagesExist $target)) { throw "The images for $target are not on this PC." }

if (Get-ContainerId 'backend') {
    $counts = $null
    try { $counts = Get-RunCounts } catch { Write-Warning 'Could not count active runs.' }
    if ($counts -and $counts.running -gt 0 -and -not $Force) {
        throw "$($counts.running) run(s) are active. Wait for them, or pass -Force to end them as interrupted."
    }
}

Write-Step "Rolling back from $($state.current) to $target"
$failures = @(Start-Release $target)
if ($failures.Count -eq 0) {
    $state.previous = $state.current
    $state.current = $target
    Save-DeployState $state 'rollback' $target 'ok' $null
    Write-Step "Running $target. The database was not changed."
    exit 0
}

Write-Warning ("$target failed its checks: " + ($failures -join '; '))
Show-RecentLogs
Save-DeployState $state 'rollback' $target 'failed' $null
$last = @($state.history | Where-Object { $_.backup -and $_.action -eq 'deploy' } | Select-Object -Last 1)
if ($last) {
    # A newer version may have upgraded the database. Its deploy backup predates that upgrade.
    Write-Warning "If the database is the problem, run: .\infrastructure\restore.ps1 -Backup $($last[0].backup) -To $target"
}
exit 1
