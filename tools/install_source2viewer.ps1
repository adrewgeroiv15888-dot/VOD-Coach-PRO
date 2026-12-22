$ErrorActionPreference = 'Stop'
$Version = '21.2'
$ArchiveSha256 = 'baf2c34a5d6a7b8424a9f67444823871bdf585f3a3be8d1bd1c2e92974da41ba'
$Root = Split-Path -Parent $PSScriptRoot
$Destination = Join-Path $Root 'tools\source2viewer'
$Archive = Join-Path ([IO.Path]::GetTempPath()) "source2viewer-$Version-$PID.zip"
$Required = @('Source2Viewer-CLI.exe','libSkiaSharp.dll','spirv-cross.dll','THIRD_PARTY_NOTICES.txt')
New-Item -ItemType Directory -Force $Destination | Out-Null
$Marker = Join-Path $Destination '.bundled-version'
$Ready = (Test-Path $Marker) -and ((Get-Content $Marker -Raw).Trim() -eq $Version)
if ($Ready) { foreach ($Name in $Required) { if (-not (Test-Path (Join-Path $Destination $Name))) { $Ready=$false } } }
if ($Ready) { Write-Host "ValveResourceFormat $Version already provisioned."; exit 0 }
$Url = "https://github.com/ValveResourceFormat/ValveResourceFormat/releases/download/$Version/cli-windows-x64.zip"
try {
  $ProgressPreference = 'SilentlyContinue'
  Invoke-WebRequest -Uri $Url -OutFile $Archive -UseBasicParsing
  if ((Get-FileHash $Archive -Algorithm SHA256).Hash.ToLower() -ne $ArchiveSha256) {
    throw "ValveResourceFormat archive SHA-256 mismatch."
  }
  Expand-Archive -LiteralPath $Archive -DestinationPath $Destination -Force
} finally {
  if (Test-Path $Archive) { Remove-Item $Archive -Force }
}
foreach ($Name in $Required) {
  if (-not (Test-Path (Join-Path $Destination $Name))) { throw "Extractor archive missing $Name" }
}
Set-Content -LiteralPath $Marker -Value $Version -NoNewline
Write-Host "ValveResourceFormat $Version provisioned."
