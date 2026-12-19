# Shared helpers for deploy.ps1, rollback.ps1 and restore.ps1. Windows PowerShell 5.1 compatible.
# Never redirect docker's stderr: in PowerShell 5.1 that turns progress output into errors.

$ErrorActionPreference = 'Stop'
# Each script has its own trap: a trap here would not cover the script that dot-sources this file.
$Root = Split-Path -Parent $PSScriptRoot
$StateDir = Join-Path $Root 'data\deploy'
$StatePath = Join-Path $StateDir 'state.json'
$BackupDir = Join-Path $Root 'data\backups'
$Volume = 'orchiraa_orchiraa-data'  # The fixed name in compose.yaml
$Repositories = @('orchiraa-backend', 'orchiraa-dashboard')

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    $bundled = 'C:\Program Files\Docker\Docker\resources\bin'
    if (Test-Path (Join-Path $bundled 'docker.exe')) { $env:Path += ";$bundled" }
    else { throw 'Docker is not installed or not on PATH.' }
}

function Write-Step([string] $Message) { Write-Host "==> $Message" -ForegroundColor Cyan }

function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "docker $($args -join ' ') failed with exit code $LASTEXITCODE" }
}

function Invoke-Compose([string] $Tag) {
    # Run docker compose from the repository root with IMAGE_TAG set for this call only.
    $previous = $env:IMAGE_TAG
    $env:IMAGE_TAG = $Tag
    Push-Location $Root
    try {
        & docker compose @args
        if ($LASTEXITCODE -ne 0) { throw "docker compose $($args -join ' ') failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
        $env:IMAGE_TAG = $previous
    }
}

function Get-DeployState {
    if (Test-Path $StatePath) { return Get-Content $StatePath -Raw | ConvertFrom-Json }
    return [pscustomobject]@{ current = $null; previous = $null; history = @() }
}

function Save-DeployState($State, [string] $Action, [string] $Tag, [string] $Result, [string] $Backup) {
    New-Item -ItemType Directory -Force $StateDir | Out-Null
    $entry = [pscustomobject]@{
        time = (Get-Date).ToUniversalTime().ToString('o'); action = $Action; tag = $Tag; result = $Result; backup = $Backup
    }
    $State.history = @(@($State.history) + $entry | Select-Object -Last 50)
    $State | ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 $StatePath
}

function Test-ImagesExist([string] $Tag) {
    foreach ($repository in $Repositories) {
        & docker image inspect "${repository}:$Tag" *> $null
        if ($LASTEXITCODE -ne 0) { return $false }
    }
    return $true
}

function Get-ContainerId([string] $Service) {
    Push-Location $Root
    try { $id = & docker compose ps -q $Service } finally { Pop-Location }
    if ($id) { return ($id | Select-Object -First 1).Trim() }
    return $null
}

function Invoke-InBackend([string] $Code) {
    # Runs Python in the backend container. The token stays in the container environment.
    $id = Get-ContainerId 'backend'
    if (-not $id) { throw 'The backend container is not running.' }
    $output = $Code | & docker exec -i $id python -
    if ($LASTEXITCODE -ne 0) { throw 'A check inside the backend container failed.' }
    return $output
}

$RunsProbe = @'
import json, os, urllib.request
request = urllib.request.Request("http://127.0.0.1:8000/api/v1/runs",
                                 headers={"Authorization": "Bearer " + os.environ["ORCHIRAA_API_TOKEN"]})
with urllib.request.urlopen(request, timeout=10) as response:
    runs = json.loads(response.read())["runs"]
print(json.dumps({"total": len(runs), "running": sum(run["status"] == "running" for run in runs)}))
'@

function Get-RunCounts {
    return (Invoke-InBackend $RunsProbe | Select-Object -Last 1) | ConvertFrom-Json
}

function Wait-Healthy([int] $TimeoutSeconds = 120) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $states = foreach ($service in 'backend', 'dashboard', 'proxy') {
            $id = Get-ContainerId $service
            if ($id) { (& docker inspect -f '{{.State.Health.Status}}' $id).Trim() } else { 'missing' }
        }
        if (@($states | Where-Object { $_ -ne 'healthy' }).Count -eq 0) { return $true }
        if ($states -contains 'unhealthy') { return $false }
        Start-Sleep -Seconds 3
    }
    return $false
}

function Start-Release([string] $Tag) {
    # Starts a version and checks it. Returns a list of failures; empty means healthy.
    # compose up fails by itself when the backend is unhealthy, so that counts as a failed check.
    try { Invoke-Compose $Tag up -d --no-build --remove-orphans } catch { return @("compose up failed: $_") }
    return @(Test-Release $Tag)
}

function Test-Release([string] $Tag) {
    # Health, image tags, authentication, database access and the dashboard. Returns a list of failures.
    $failures = @()
    if (-not (Wait-Healthy)) { return @('containers did not become healthy') }
    foreach ($service in 'backend', 'dashboard') {
        $image = (& docker inspect -f '{{.Config.Image}}' (Get-ContainerId $service)).Trim()
        if ($image -notlike "*:$Tag") { $failures += "$service runs $image, expected tag $Tag" }
    }
    try {
        $health = Invoke-RestMethod -TimeoutSec 10 'http://127.0.0.1:8000/health'
        if ($health.status -ne 'ok') { $failures += 'health status is not ok' }
    } catch { $failures += 'health request failed' }
    try {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 'http://127.0.0.1:8000/api/v1/runs' | Out-Null
        $failures += 'runs list answered without a token'
    } catch {
        if ($null -eq $_.Exception.Response -or [int]$_.Exception.Response.StatusCode -ne 401) {
            $failures += 'runs list without a token did not return 401'
        }
    }
    try { Get-RunCounts | Out-Null } catch { $failures += 'authenticated runs list failed' }
    try {
        $page = Invoke-WebRequest -UseBasicParsing -TimeoutSec 15 'http://127.0.0.1:3000/'
        if ($page.StatusCode -ne 200) { $failures += "dashboard returned $($page.StatusCode)" }
    } catch { $failures += 'dashboard request failed' }
    # The page reaches the API on its own address, through the proxy.
    try {
        $proxied = Invoke-RestMethod -TimeoutSec 10 'http://127.0.0.1:3000/health'
        if ($proxied.status -ne 'ok') { $failures += 'health through the proxy is not ok' }
    } catch { $failures += 'health request through the proxy failed' }
    return $failures
}

function Show-RecentLogs {
    Push-Location $Root
    try { & docker compose logs --no-color --tail 30 } finally { Pop-Location }
}

function Invoke-VolumeHelper([string] $Image, [string] $Code) {
    # A short-lived container with the data volume and the backup folder, as the backend's user.
    # Docker would create a missing volume silently, so a wrong name would back up nothing.
    & docker volume inspect $Volume *> $null
    if ($LASTEXITCODE -ne 0) { throw "The data volume $Volume does not exist." }
    New-Item -ItemType Directory -Force $BackupDir | Out-Null
    $output = $Code | & docker run --rm -i --user 10001 --network none `
        -v "${Volume}:/data" -v "${BackupDir}:/backup" --entrypoint python $Image -
    if ($LASTEXITCODE -ne 0) { throw 'The database helper container failed.' }
    return $output
}

function Backup-Database([string] $Image, [string] $Label) {
    # Call only while the backend is stopped: the running backend holds an exclusive lock.
    $name = '{0}-{1}.db' -f (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'), $Label
    $code = @"
import os, sqlite3, sys
source_path, target_path = "/data/orchiraa.db", "/backup/${name}"
if not os.path.exists(source_path):
    print("none"); sys.exit(0)
source, target = sqlite3.connect(source_path), sqlite3.connect(target_path)
source.backup(target)
source.close()
# A single self-contained file: no -wal or -shm companions to lose when copying it.
target.execute("PRAGMA journal_mode = DELETE")
target.close()
check_db = sqlite3.connect(target_path)
check = check_db.execute("PRAGMA integrity_check").fetchone()[0]
count = check_db.execute("SELECT count(*) FROM runs").fetchone()[0]
check_db.close()
if check != "ok":
    sys.exit("backup failed its integrity check")
print("${name}", count)
"@
    $result = (Invoke-VolumeHelper $Image $code | Select-Object -Last 1).Trim()
    if ($result -eq 'none') { return $null }
    $parts = $result -split ' '
    return [pscustomobject]@{ name = $parts[0]; path = Join-Path $BackupDir $parts[0]; runs = [int]$parts[1] }
}
