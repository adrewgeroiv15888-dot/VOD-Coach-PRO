param(
  [Parameter(Mandatory)][ValidateSet("install","upgrade","selftest","uninstall")][string]$Action,
  [Parameter(Mandatory)][string]$Directory,
  [string]$Report
)
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:RUNNER_TEMP $Directory
$env:VODCOACH_HOME = Join-Path $env:RUNNER_TEMP "installed-user-profile"
$sentinel = Join-Path $env:VODCOACH_HOME "data\upgrade-check.txt"
$setup = (Resolve-Path "dist\zequant_Setup.exe").Path
if ($Action -eq "install" -and $env:PREVIOUS_SETUP) { $setup = (Resolve-Path $env:PREVIOUS_SETUP).Path }
$exe = Join-Path $dir "zequant.exe"
if (($Action -eq "install" -and $env:PREVIOUS_SETUP) -or $Report -eq "inst_selftest.json") {
    $exe = Join-Path $dir "VODCoachPRO.exe"
}
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
Remove-Item Env:PYTHONHOME, Env:PYTHONPATH, Env:VIRTUAL_ENV, Env:pythonLocation -ErrorAction SilentlyContinue
function Invoke-CheckedProcess([string]$phase, [string]$file, [string[]]$arguments) {
  Write-Host "Starting $phase"
  $info = [System.Diagnostics.ProcessStartInfo]::new()
  $info.FileName = $file
  $info.UseShellExecute = $false
  foreach ($arg in $arguments) { $info.ArgumentList.Add($arg) }
  $proc = [System.Diagnostics.Process]::Start($info)
  try {
    if (-not $proc.WaitForExit(120000)) {
      Write-Host "Window at timeout: $($proc.MainWindowTitle)"
      $proc.Kill($true)
      throw "$phase timed out after 120 seconds"
    }
    if ($proc.ExitCode -ne 0) { throw "$phase exit code $($proc.ExitCode)" }
    Write-Host "Passed $phase"
  } finally {
    $proc.Dispose()
    $log = Join-Path $env:RUNNER_TEMP "$phase.log"
    if (Test-Path $log) { Get-Content $log -Tail 16 }
  }
}
$silent = @("/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/SP-")

if ($Action -eq "selftest") {
    $outputFile = Join-Path $env:RUNNER_TEMP $Report
    Invoke-CheckedProcess $Report $exe @("--selftest",$outputFile,"--expect-frozen")
    $result = Get-Content $outputFile -Raw | ConvertFrom-Json
    if (-not ($result.ok -and $result.frozen)) { throw "Invalid installed self-test report" }
    if ($Report -eq "inst_selftest.json") {
        New-Item -ItemType Directory -Force (Split-Path $sentinel) | Out-Null
        Set-Content $sentinel $env:GITHUB_RUN_ID
    }
} elseif ($Action -eq "uninstall") {
    Invoke-CheckedProcess "uninstall" "$dir\unins000.exe" ($silent + @("/LOG=$env:RUNNER_TEMP\uninstall.log"))
    if (Test-Path $exe) { throw "Installed EXE remains after uninstall" }
} else {
    # The GUI smoke test has already stopped. Never let Restart Manager close unrelated runner processes.
    Invoke-CheckedProcess $Action $setup ($silent + @("/NOCLOSEAPPLICATIONS","/NORESTARTAPPLICATIONS","/CURRENTUSER","/DIR=$dir","/LOG=$env:RUNNER_TEMP\$Action.log"))
    if (-not (Test-Path $exe)) { throw "installed EXE missing" }
}
if ($Action -ne "install" -and (Get-Content $sentinel) -ne $env:GITHUB_RUN_ID) {
    throw "User profile was not preserved"
}
