param(
    [string]$PythonPath = "",
    [string]$DistPath = (Join-Path $PSScriptRoot "dist"),
    [string]$WorkPath = (Join-Path $PSScriptRoot "build"),
    [string]$SpecPath = $PSScriptRoot,
    [string]$Name = "DesktopAssistant",
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"

function Test-PythonRuntime {
    param([string]$Candidate)

    if ([string]::IsNullOrWhiteSpace($Candidate)) {
        return $false
    }

    try {
        & $Candidate -c "import sys; print(sys.executable)" *> $null
        return $LASTEXITCODE -eq 0
    }
    catch {
        return $false
    }
}

if (-not [string]::IsNullOrWhiteSpace($PythonPath)) {
    if (-not (Test-PythonRuntime $PythonPath)) {
        throw "Python runtime is not usable: $PythonPath"
    }
    $python = $PythonPath
}
else {
    $candidates = @(
        (Join-Path $PSScriptRoot ".venv\Scripts\python.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"),
        (Join-Path $HOME "anaconda3\python.exe"),
        (Join-Path $HOME "miniconda3\python.exe")
    )

    $pathCandidates = Get-Command python -All -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notlike "*\Microsoft\WindowsApps\python.exe" } |
        ForEach-Object { $_.Source }
    $candidates += $pathCandidates

    $python = $candidates |
        Select-Object -Unique |
        Where-Object { Test-PythonRuntime $_ } |
        Select-Object -First 1

    if (-not $python) {
        throw "No usable Python runtime was found. Pass one with -PythonPath."
    }
}

$buildTools = Join-Path $PSScriptRoot ".build-tools"
$requirements = Join-Path $PSScriptRoot "requirements.txt"
$buildRequirements = Join-Path $PSScriptRoot "requirements-build.txt"
$entryPoint = Join-Path $PSScriptRoot "desktop-assistant.py"
$launcher = Join-Path $PSScriptRoot "run-desktop-assistant.vbs"

& $python -c "import PySide6" 2>$null
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install -r $requirements
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install runtime dependencies."
    }
}

$pyInstaller = Join-Path $buildTools "PyInstaller"
if (-not (Test-Path $pyInstaller)) {
    & $python -m pip install -r $buildRequirements --target $buildTools --upgrade
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install build dependencies."
    }
}

$env:PYTHONPATH = $buildTools
$pyInstallerArguments = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--windowed",
    "--name", $Name,
    "--distpath", $DistPath,
    "--workpath", $WorkPath,
    "--specpath", $SpecPath,
    "--add-data", "$launcher;."
)
if ($OneFile) {
    $pyInstallerArguments += "--onefile"
}
$pyInstallerArguments += $entryPoint
& $python @pyInstallerArguments

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE."
}

$executable = if ($OneFile) {
    Join-Path $DistPath "$Name.exe"
}
else {
    Join-Path $DistPath "$Name\$Name.exe"
}
if (-not (Test-Path $executable)) {
    throw "Build completed without the expected executable: $executable"
}

if (-not $OneFile) {
    $internalPath = Join-Path $DistPath "$Name\_internal"
    $pythonDll = Get-ChildItem -LiteralPath $internalPath -Filter "python3*.dll" -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -ne "python3.dll" } |
        Select-Object -First 1
    $requiredArtifacts = @(
        $pythonDll,
        (Get-Item -LiteralPath (Join-Path $internalPath "PySide6\QtCore.pyd") -ErrorAction SilentlyContinue),
        (Get-Item -LiteralPath (Join-Path $internalPath "PySide6\plugins\platforms\qwindows.dll") -ErrorAction SilentlyContinue)
    )
    if ($requiredArtifacts -contains $null) {
        throw "Build output is incomplete. Python or PySide6 runtime files are missing from: $internalPath"
    }
}

Write-Host ""
Write-Host "Runtime: $(& $python -c 'import sys; print(sys.version.split()[0])')"
Write-Host "Done: $executable"
