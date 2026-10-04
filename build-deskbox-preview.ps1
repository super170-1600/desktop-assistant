$ErrorActionPreference = 'Stop'
$env:PATH = (Join-Path $env:USERPROFILE '.cargo\bin') + ';' + $env:PATH
if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) { throw 'Rust/Cargo is required for the complete build.' }
$localDotnet = Join-Path $PSScriptRoot '.build-tools\dotnet\dotnet.exe'
$dotnetHost = if (Test-Path -LiteralPath $localDotnet) { $localDotnet } else { 'dotnet' }
$repo = Join-Path $PSScriptRoot 'vendor\DeskBox'
$project = Join-Path $repo 'src\DeskBox\DeskBox.csproj'
if (-not (Test-Path -LiteralPath $project)) {
    throw 'DeskBox source is missing. Follow docs/deskbox-migration.md to clone v1.5.5.'
}
$expectedExe = [IO.Path]::GetFullPath((Join-Path $repo 'src\DeskBox\bin\Debug\net10.0-windows10.0.22621.0\DeskBox.exe'))
foreach ($taskProcess in @(Get-Process DeskBox -ErrorAction SilentlyContinue)) {
    if ($taskProcess.Path -eq $expectedExe) {
        throw 'Close the running DeskBox before rebuilding.'
    }
}
Push-Location $PSScriptRoot
try {
    & $dotnetHost restore (Join-Path $repo 'src\DeskBox.Updater\DeskBox.Updater.csproj') -p:Platform=x64
    if ($LASTEXITCODE -ne 0) { throw 'Updater restore failed.' }
    # Regenerate PRI resources when switching between installed and app-local runtimes.
    & $dotnetHost build $project -t:Rebuild -p:Platform=x64 -p:DeskBoxShellThumbnailProxy=true -p:WindowsAppSDKSelfContained=true -p:OutputPath=bin/Debug/net10.0-windows10.0.22621.0/ --configuration Debug
    if ($LASTEXITCODE -ne 0) { throw 'DeskBox build failed.' }
    Write-Output "Built: $expectedExe"
} finally {
    Pop-Location
}


