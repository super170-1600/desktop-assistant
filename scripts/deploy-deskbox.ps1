[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$workspace = Split-Path $PSScriptRoot
$source = Join-Path $workspace 'vendor\DeskBox\src\DeskBox\bin\Debug\net10.0-windows10.0.22621.0'
$install = Join-Path $env:LOCALAPPDATA 'Programs\DeskBox'
$archive = Join-Path $workspace '.deskbox-cutover'
$sourceExe = Join-Path $source 'DeskBox.exe'
$targetExe = Join-Path $install 'DeskBox.exe'
if (Test-Path -LiteralPath $install) { throw 'Installation already exists; refusing to overwrite.' }
foreach ($required in @('DeskBox.exe','DeskBox.dll','DeskBox.runtimeconfig.json','DeskBox.ThumbnailProxy.exe','EverythingSdk.dll')) {
    if (-not (Test-Path -LiteralPath (Join-Path $source $required))) { throw "Missing component: $required" }
}
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$oldRun = (Get-ItemProperty -LiteralPath $runKey).DeskBox
@{Source=$source;Installation=$install;PreviousStartup=$oldRun;Date=(Get-Date).ToString('o')} |
    ConvertTo-Json | Set-Content (Join-Path $archive 'deployment-backup.json') -Encoding UTF8
# Copy while the current app remains available; personal files are not moved.
New-Item -ItemType Directory -Path $install | Out-Null
Get-ChildItem -LiteralPath $source -Force | Copy-Item -Destination $install -Recurse
Copy-Item -LiteralPath (Join-Path $workspace 'vendor\DeskBox\LICENSE') -Destination (Join-Path $install 'LICENSE')
$hashes = foreach ($file in Get-ChildItem -LiteralPath $source -Recurse -File) {
    $relative = $file.FullName.Substring($source.Length + 1)
    $expected = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    if ((Get-FileHash -LiteralPath (Join-Path $install $relative) -Algorithm SHA256).Hash -ne $expected) { throw "Copy verification failed: $relative" }
    @{Path=$relative;SHA256=$expected}
}
$hashes | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $archive 'deployment-files.json') -Encoding UTF8
@'
DeskBox v1.5.5, GPL-3.0-only
Source: https://github.com/Tianyu199509/DeskBox
Commit: d4b0a7a25ad7e50b135938c60a7041dd03057c73
Complete local Debug build with Windows App SDK runtime and thumbnail/context-menu proxy.
Requires system .NET 10. Does not require the source workspace at runtime.
User files: %USERPROFILE%\DeskBoxFiles
Settings: %LOCALAPPDATA%\DeskBox\data
'@ | Set-Content (Join-Path $install 'BUILD-INFO.txt') -Encoding UTF8
foreach ($process in @(Get-Process DeskBox -ErrorAction SilentlyContinue)) {
    if ($process.Path -eq $sourceExe) { $process.Kill(); $process.WaitForExit(10000) | Out-Null }
    else { throw "Unexpected DeskBox instance: $($process.Path)" }
}
try {
    New-ItemProperty -LiteralPath $runKey -Name DeskBox -Value ('"'+$targetExe+'" --startup --startup-source=run') -PropertyType String -Force | Out-Null
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\DeskBox.lnk'))
    $shortcut.TargetPath = $targetExe
    $shortcut.WorkingDirectory = $install
    $shortcut.IconLocation = $targetExe
    $shortcut.Save()
    $env:DESKBOX_DEV_DATA_ROOT = $null
    Start-Process -FilePath $targetExe -ArgumentList '--startup','--startup-source=run' -WorkingDirectory $install -WindowStyle Hidden
} catch {
    New-ItemProperty -LiteralPath $runKey -Name DeskBox -Value $oldRun -PropertyType String -Force | Out-Null
    Start-Process -FilePath $sourceExe -WorkingDirectory $source -WindowStyle Hidden
    throw
}
Write-Output "Installed $($hashes.Count) verified files to $install"
