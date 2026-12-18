<#
.SYNOPSIS
Deploys the current commit to this PC and rolls back on its own if the new version fails its checks.

.DESCRIPTION
Builds both images tagged with the commit, stops the running version, backs up the saved-runs database,
starts the new version and checks it. If a check fails, the previous version starts again.
Exit codes: 0 deployed, 1 failed and rolled back, 2 failed and not rolled back.

.PARAMETER AllowDirty
Deploy uncommitted changes. The tag becomes <commit>-dirty-<time>.

.PARAMETER Force
Deploy even if runs are active (they end as interrupted) or the previous images are gone.

.PARAMETER KeepImages
Recent successful deploys whose images are kept for rollback, besides the current and previous ones.
Images of failed deploys and other old tags are removed after a successful deploy.
#>
param([switch] $AllowDirty, [switch] $Force, [ValidateRange(1, 20)] [int] $KeepImages = 3)

# An unexpected error exits 2, never 1, which means "failed and rolled back".
trap { Write-Host "ERROR: $_" -ForegroundColor Red; exit 2 }
. "$PSScriptRoot\common.ps1"

Push-Location $Root
try {
    $commit = (& git rev-parse --short=12 HEAD).Trim()
    $dirty = & git status --porcelain
} finally { Pop-Location }
if ($dirty -and -not $AllowDirty) { throw 'The working tree has changes. Commit them, or pass -AllowDirty.' }
$tag = if ($dirty) { '{0}-dirty-{1}' -f $commit, (Get-Date).ToString('yyyyMMddHHmmss') } else { $commit }

$state = Get-DeployState
$previous = $state.current
if ($previous -eq $tag) { Write-Host "$tag is already deployed."; exit 0 }
if ($previous -and -not (Test-ImagesExist $previous) -and -not $Force) {
    throw "The images for the running version $previous are gone, so a rollback would be impossible. Pass -Force to continue."
}

function Assert-NoActiveRuns {
    if (-not (Get-ContainerId 'backend')) { return }
    $counts = $null
    try { $counts = Get-RunCounts } catch { Write-Warning 'Could not count active runs.' }
    if ($counts -and $counts.running -gt 0 -and -not $Force) {
        throw "$($counts.running) run(s) are active. Wait for them, or pass -Force to end them as interrupted."
    }
}

# Check before the build so a refused deploy costs nothing, and again after it, since a build takes minutes.
Assert-NoActiveRuns
Write-Step "Building $tag"
Invoke-Compose $tag build
Assert-NoActiveRuns

Write-Step 'Stopping the running version'
Invoke-Compose $tag stop

Write-Step 'Backing up saved runs'
$backup = Backup-Database "orchiraa-backend:$tag" $(if ($previous) { $previous } else { 'initial' })
if ($backup) { Write-Host "Saved $($backup.runs) run(s) to $($backup.path)" } else { Write-Host 'No database yet.' }
$backupName = if ($backup) { $backup.name } else { $null }

Write-Step "Starting $tag"
$failures = @(Start-Release $tag)

if ($failures.Count -eq 0) {
    $state.previous = $previous
    $state.current = $tag
    Save-DeployState $state 'deploy' $tag 'ok' $backupName
    Write-Step "Deployed $tag"

    # Keep the current and previous versions, the last KeepImages good deploys, and dev. Failed builds go.
    $good = @($state.history | Where-Object { $_.result -eq 'ok' -and $_.action -eq 'deploy' } |
        ForEach-Object { $_.tag } | Select-Object -Unique)
    [array]::Reverse($good)
    $keep = @($tag, $previous, 'dev') + @($good | Select-Object -First $KeepImages) | Where-Object { $_ }
    foreach ($repository in $Repositories) {
        $old = @(& docker image ls $repository --format '{{.Tag}}' | Where-Object { $_ -and $_ -ne '<none>' -and $keep -notcontains $_ })
        foreach ($oldTag in $old) { & docker image rm "${repository}:$oldTag" *> $null }
        if ($old.Count) { Write-Host "Removed $($old.Count) old $repository image(s)." }
    }
    exit 0
}

Write-Warning ("$tag failed its checks: " + ($failures -join '; '))
Show-RecentLogs
Save-DeployState $state 'deploy' $tag 'failed' $backupName

if (-not $previous -or -not (Test-ImagesExist $previous)) {
    Write-Warning 'No previous version to roll back to. The failed version is left running for inspection.'
    exit 2
}

Write-Step "Rolling back to $previous"
$rollbackFailures = @(Start-Release $previous)
if ($rollbackFailures.Count -eq 0) {
    Save-DeployState $state 'auto-rollback' $previous 'ok' $null
    Write-Step "Rolled back to $previous. The database was not changed; the backup is $backupName"
    exit 1
}
Save-DeployState $state 'auto-rollback' $previous 'failed' $null
Write-Warning ("The rollback also failed: " + ($rollbackFailures -join '; ') + ". If the new version changed the database, run restore.ps1 with $backupName.")
exit 2
