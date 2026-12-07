[CmdletBinding()]
param(
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA "Temp\opencode\castleminerz-deps"),
    [switch]$VerifyOnly,
    [switch]$InstallWslDotnet
)

# Thin shim: the orchestration lives in buildtool/ (Python 3).
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = $repo
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'py' }
$arguments = @('-m', 'buildtool', 'setup', '--workspace', $Workspace)
if ($VerifyOnly) { $arguments += '--verify-only' }
if ($InstallWslDotnet) { $arguments += '--wsl-dotnet' }
& $python @arguments
exit $LASTEXITCODE
