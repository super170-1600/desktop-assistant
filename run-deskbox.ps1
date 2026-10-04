$ErrorActionPreference = 'Stop'
$exe = Join-Path $env:LOCALAPPDATA 'Programs\DeskBox\DeskBox.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw 'DeskBox executable is missing.' }
# Keep optional integrations ready when this entry point is used after a manual exit.
$integrations = @(
    @{ Name = 'Everything'; Path = 'C:\Program Files\Everything\Everything.exe'; Args = '-startup' },
    @{ Name = 'QuickLook'; Path = (Join-Path $env:LOCALAPPDATA 'Programs\QuickLook\QuickLook.exe'); Args = $null }
)
foreach ($integration in $integrations) {
    if ((Test-Path -LiteralPath $integration.Path) -and -not (Get-Process -Name $integration.Name -ErrorAction SilentlyContinue)) {
        $start = @{ FilePath = $integration.Path; WindowStyle = 'Hidden' }
        if ($integration.Args) { $start.ArgumentList = $integration.Args }
        Start-Process @start
    }
}
$previousRoot = $env:DESKBOX_DEV_DATA_ROOT
try {
    $env:DESKBOX_DEV_DATA_ROOT = $null
    Start-Process -FilePath $exe -WorkingDirectory (Split-Path $exe) -WindowStyle Hidden
} finally {
    $env:DESKBOX_DEV_DATA_ROOT = $previousRoot
}


