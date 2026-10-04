param([Parameter(Mandatory)][string]$ProfileRoot)
$ErrorActionPreference = 'Stop'
$profilePath = (Resolve-Path -LiteralPath $ProfileRoot).Path
$manifest = Get-Content -LiteralPath (Join-Path $profilePath 'migration-manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$shell = New-Object -ComObject WScript.Shell
foreach ($item in $manifest.links) {
    $target = [IO.Path]::GetFullPath($item.target)
    if (-not $target.StartsWith($profilePath + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Shortcut destination is outside profile: $target"
    }
    if (Test-Path -LiteralPath $target) { throw "Already exists: $target" }
    $shortcut = $shell.CreateShortcut($target)
    $shortcut.TargetPath = $item.source
    $shortcut.Save()
}
Write-Output "Created $($manifest.links.Count) references; original files unchanged."
