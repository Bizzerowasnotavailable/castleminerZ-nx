[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Package,
    [string]$OutputRoot = '',
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA 'Temp\opencode\castleminerz-deps'),
    [string]$DevkitPro = 'C:\devkitPro',
    [string]$CmzTool = '',
    [string]$Icon = '',
    [switch]$DependenciesReady
)

# Thin shim: the orchestration lives in buildtool/ (Python 3). Parameters are
# forwarded unchanged, so existing commands and docs keep working.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = $repo
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'py' }
$arguments = @('-m', 'buildtool', 'prepare', '--package', $Package, '--workspace', $Workspace, '--devkitpro', $DevkitPro)
if (-not [string]::IsNullOrWhiteSpace($OutputRoot)) { $arguments += @('--output-root', $OutputRoot) }
if (-not [string]::IsNullOrWhiteSpace($CmzTool)) { $arguments += @('--cmztool', $CmzTool) }
if (-not [string]::IsNullOrWhiteSpace($Icon)) { $arguments += @('--icon', $Icon) }
if ($DependenciesReady) { $arguments += '--dependencies-ready' }
& $python @arguments
exit $LASTEXITCODE
