[CmdletBinding()]
param(
    [string]$DevkitPro = "C:\devkitPro",
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA "Temp\opencode\castleminerz-deps"),
    [switch]$Clean
)

# Thin shim: the orchestration lives in buildtool/ (Python 3).
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = $repo
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'py' }
$arguments = @('-m', 'buildtool', 'native-deps', '--workspace', $Workspace, '--devkitpro', $DevkitPro)
if ($Clean) { $arguments += '--clean' }
& $python @arguments
exit $LASTEXITCODE
