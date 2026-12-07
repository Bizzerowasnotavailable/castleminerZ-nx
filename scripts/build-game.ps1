[CmdletBinding()]
param(
    [string]$DevkitPro = "C:\devkitPro",
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA "Temp\opencode\castleminerz-deps"),
    [string]$ManagedSource = (Join-Path $env:LOCALAPPDATA "Temp\opencode\castleminerz-analysis\game-extracted\584E07D1"),
    [string]$OutputDirectory = (Split-Path -Parent $PSScriptRoot),
    [string]$Icon = ''
)

# Thin shim: the orchestration lives in buildtool/ (Python 3). Parameters are
# forwarded unchanged, so existing commands and docs keep working.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = $repo
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'py' }
$arguments = @('-m', 'buildtool', 'build-game',
    '--managed-source', $ManagedSource,
    '--workspace', $Workspace,
    '--devkitpro', $DevkitPro,
    '--output-directory', $OutputDirectory)
if (-not [string]::IsNullOrWhiteSpace($Icon)) { $arguments += @('--icon', $Icon) }
& $python @arguments
exit $LASTEXITCODE
