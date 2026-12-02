$ErrorActionPreference = "Stop"
if (Test-Path dist\SubRenamer) {
    Remove-Item dist\SubRenamer -Recurse -Force
}

if (Test-Path dist\SubRenamer_windows_amd64.zip) {
    Remove-Item dist\SubRenamer_windows_amd64.zip -Force
}

dotnet publish ..\SubRenamer\SubRenamer.csproj -c Release -r win-x64 -o dist\SubRenamer
if ($LASTEXITCODE -ne 0) { throw 'dotnet publish failed' }

$files = Get-ChildItem -Path dist\SubRenamer
$files | Where-Object { $_.Name -ne "SubRenamer.exe" } | Remove-Item -Force

$upx = Get-Command upx -ErrorAction SilentlyContinue
if ($upx) {
    & $upx -fq dist\SubRenamer\SubRenamer.exe
}

if (Test-Path engines\ffsubsync_bin_win_amd64) {
    Copy-Item engines\ffsubsync_bin_win_amd64 dist\SubRenamer\ffsubsync_bin.exe
}
Compress-Archive -Path dist\SubRenamer -DestinationPath dist\SubRenamer_windows_amd64.zip
