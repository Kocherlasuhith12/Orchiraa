<#
.SYNOPSIS
Replaces the saved-runs database with a backup from data\backups. Runs saved after that backup are lost.

.DESCRIPTION
Stops the backend, backs up the current database first, copies the chosen backup into the volume,
then starts the deployed version again and checks it.

.PARAMETER Backup
A file name in data\backups, as deploy.ps1 printed it.

.PARAMETER To
The version to start after the restore. Defaults to the deployed one. Name the earlier version when its
rollback failed because the newer version had already upgraded the database.

.PARAMETER Force
Restore even if runs are active, or if the current database is damaged and cannot be backed up first.
#>
param([Parameter(Mandatory = $true)] [string] $Backup, [string] $To, [switch] $Force)

trap { Write-Host "ERROR: $_" -ForegroundColor Red; exit 2 }
. "$PSScriptRoot\common.ps1"

$name = Split-Path -Leaf $Backup
if ($name -notmatch '^[\w.-]+\.db$' -or -not (Test-Path (Join-Path $BackupDir $name))) {
    throw "No backup named $name in $BackupDir."
}
$state = Get-DeployState
if (-not $state.current) { throw 'Nothing is deployed. Run deploy.ps1 first.' }
$tag = if ($To) { $To } else { $state.current }
if (-not (Test-ImagesExist $tag)) { throw "The images for $tag are not on this PC." }

if (Get-ContainerId 'backend') {
    $counts = $null
    try { $counts = Get-RunCounts } catch { Write-Warning 'Could not count active runs.' }
    if ($counts -and $counts.running -gt 0 -and -not $Force) {
        throw "$($counts.running) run(s) are active. Wait for them, or pass -Force."
    }
}

Write-Step 'Stopping the backend'
Invoke-Compose $tag stop backend

Write-Step 'Backing up the current database first'
$safety = $null
try {
    $safety = Backup-Database "orchiraa-backend:$tag" 'before-restore'
    if ($safety) { Write-Host "Saved $($safety.runs) run(s) to $($safety.path)" }
} catch {
    # A damaged database cannot be backed up. Replacing it then needs an explicit -Force.
    if (-not $Force) {
        Invoke-Compose $tag up -d --no-build backend
        throw "The current database could not be backed up ($_). Pass -Force to replace it anyway."
    }
    Write-Warning "The current database could not be backed up ($_). Replacing it because of -Force."
}

Write-Step "Restoring $name"
# Copy into a temporary file, check it, then swap it in. A failure leaves the current database untouched.
$code = @"
import os, sqlite3, sys
target_path, staging_path = "/data/orchiraa.db", "/data/restore.tmp"
if os.path.exists(staging_path):
    os.remove(staging_path)
source, staging = sqlite3.connect("/backup/${name}"), sqlite3.connect(staging_path)
source.backup(staging)
source.close()
staging.execute("PRAGMA journal_mode = DELETE")
check = staging.execute("PRAGMA integrity_check").fetchone()[0]
count = staging.execute("SELECT count(*) FROM runs").fetchone()[0]
staging.close()
if check != "ok":
    os.remove(staging_path)
    sys.exit("the backup failed its integrity check")
for suffix in ("-wal", "-shm"):
    if os.path.exists(target_path + suffix):
        os.remove(target_path + suffix)
os.replace(staging_path, target_path)
print(count)
"@
$count = (Invoke-VolumeHelper "orchiraa-backend:$tag" $code | Select-Object -Last 1).Trim()
Write-Host "Restored $count run(s)."

Write-Step "Starting $tag"
$failures = @(Start-Release $tag)
$safetyName = if ($safety) { $safety.name } else { $null }
if ($failures.Count -eq 0) {
    if ($tag -ne $state.current) {
        $state.previous = $state.current
        $state.current = $tag
    }
    Save-DeployState $state 'restore' $tag 'ok' $safetyName
    Write-Step "Restored $name on $tag"
    exit 0
}
Write-Warning ("$tag failed its checks after the restore: " + ($failures -join '; '))
Show-RecentLogs
Save-DeployState $state 'restore' $tag 'failed' $safetyName
exit 1
