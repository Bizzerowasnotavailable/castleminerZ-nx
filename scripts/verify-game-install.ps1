[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SdRoot
)

# Thin shim: the orchestration lives in buildtool/ (Python 3).
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = $repo
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'py' }
& $python @('-m', 'buildtool', 'verify-install', '--sd-root', $SdRoot)
exit $LASTEXITCODE
