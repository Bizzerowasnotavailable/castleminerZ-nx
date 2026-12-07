[CmdletBinding()]
param(
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA 'Temp\opencode\castleminerz-deps'),
    [string]$Output = ''
)

# Thin shim: the orchestration lives in buildtool/ (Python 3).
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = $repo
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'py' }
$arguments = @('-m', 'buildtool', 'effects', '--workspace', $Workspace)
if (-not [string]::IsNullOrWhiteSpace($Output)) { $arguments += @('--output', $Output) }
& $python @arguments
exit $LASTEXITCODE
