# Compatibility entry point: the preview was retired after the real-file cutover.
param([string]$ProfileRoot)
$ErrorActionPreference = 'Stop'
if ($ProfileRoot) { throw 'Preview profiles are retired. Use run-deskbox.ps1 for the active profile.' }
& (Join-Path $PSScriptRoot 'run-deskbox.ps1')
