[CmdletBinding()]
param(
    [Parameter(Mandatory)][string[]]$Assembly,
    [string]$Output = '',
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA "Temp\opencode\castleminerz-deps"),
    [string]$Framework = ""
)

# Thin shim: the orchestration lives in buildtool/ (Python 3).
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = $repo
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'py' }
$arguments = @('-m', 'buildtool', 'relink', '--workspace', $Workspace)
foreach ($path in $Assembly) { $arguments += @('--assembly', $path) }
if (-not [string]::IsNullOrWhiteSpace($Output)) { $arguments += @('--output', $Output) }
if (-not [string]::IsNullOrWhiteSpace($Framework)) { $arguments += @('--framework', $Framework) }
& $python @arguments
exit $LASTEXITCODE
