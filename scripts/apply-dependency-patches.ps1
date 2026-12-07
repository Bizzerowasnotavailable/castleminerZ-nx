[CmdletBinding()]
param(
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA 'Temp\opencode\castleminerz-deps'),
    [ValidateSet('All', 'FNA', 'FNA3D', 'MojoShader', 'FAudio', 'mono-nx')]
    [string]$Dependency = 'All'
)

# Thin shim: the orchestration lives in buildtool/ (Python 3).
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = $repo
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'py' }
& $python @('-m', 'buildtool', 'patches', '--workspace', $Workspace, '--dependency', $Dependency)
exit $LASTEXITCODE
