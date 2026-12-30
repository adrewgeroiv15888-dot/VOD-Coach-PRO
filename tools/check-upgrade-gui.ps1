param([Parameter(Mandatory)][string]$Directory, [switch]$Upgraded)
$ErrorActionPreference = 'Stop'
$env:VODCOACH_HOME = Join-Path $env:RUNNER_TEMP 'installed-user-profile'
$binary = if ($Upgraded) { 'zequant.exe' } else { 'VODCoachPRO.exe' }
$exe = Join-Path (Join-Path $env:RUNNER_TEMP $Directory) $binary
$log = Join-Path $env:VODCOACH_HOME 'logs\vodcoach.log'
$backups = Join-Path $env:VODCOACH_HOME 'backups'
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLowerInvariant()
$previous = Join-Path $env:RUNNER_TEMP 'previous-build.txt'
if ($Upgraded) {
    if ((Get-Content $previous -Raw).Trim() -eq $hash) { throw 'Upgrade did not replace the previous executable' }
} else {
    Set-Content $previous $hash
}
$passes = if ($Upgraded) { 2 } else { 1 }
for ($pass = 0; $pass -lt $passes; $pass++) {
    $oldLines = if (Test-Path $log) { @(Get-Content $log).Count } else { 0 }
    $proc = Start-Process -FilePath $exe -PassThru
    try {
        $url = $null
        for ($i = 0; $i -lt 100 -and -not $url; $i++) {
            Start-Sleep 1
            if ($proc.HasExited) { throw 'Profile startup failed' }
            if (Test-Path $log) {
                $m = Get-Content $log | Select-Object -Skip $oldLines | Select-String 'http://127\.0\.0\.1:\d+/' | Select-Object -Last 1
                if ($m) { $url = $m.Matches[0].Value }
            }
        }
        if (-not $url) { throw 'No local server for installed profile' }
        $mode = if ($Upgraded) { 'verify-upgraded' } else { 'verify' }
        python tools/check_profile_upgrade.py $mode $url
        if ($LASTEXITCODE -ne 0) { throw 'Offline profile verification failed' }
        if ($Upgraded) {
            $copies = @(Get-ChildItem $backups -Directory)
            if ($copies.Count -ne 1) { throw 'Missing or repeated upgrade backup' }
            python tools/check_profile_upgrade.py backup $copies[0].FullName
            if ($LASTEXITCODE -ne 0) { throw 'Snapshot verification failed' }
        }
    } finally {
        if (-not $proc.HasExited) { taskkill /PID $proc.Id /T /F | Out-Null }
    }
}
