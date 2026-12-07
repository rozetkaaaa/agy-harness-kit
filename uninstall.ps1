<#
.SYNOPSIS
    Safely uninstalls Antigravity Harness Kit (agy-harness-kit) on Windows.

.DESCRIPTION
    Removes the installed plugin directory (~/.gemini/config/plugins/agy-harness-kit).
    By default preserves user settings and File Deck history in PLUGIN_DATA unless
    -PurgeData is specified. Never modifies ~/.gemini/config/config.json.

.PARAMETER TargetDir
    Plugin directory to remove. Defaults to "$HOME\.gemini\config\plugins\agy-harness-kit".

.PARAMETER DataDir
    Optional explicit PLUGIN_DATA directory (removed only when -PurgeData is passed).

.PARAMETER PurgeData
    Also delete settings.json, recent_files.json, metrics.json, and turn_state/.

.PARAMETER Force
    Skip interactive confirmation prompt.
#>
[CmdletBinding()]
param(
    [string]$TargetDir = "",
    [string]$DataDir = "",
    [switch]$PurgeData,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
} catch {
}

if ([string]::IsNullOrWhiteSpace($TargetDir)) {
    $TargetDir = Join-Path (Join-Path (Join-Path (Join-Path $HOME ".gemini") "config") "plugins") "agy-harness-kit"
}

$DataDirs = @()
if (-not [string]::IsNullOrWhiteSpace($DataDir)) {
    $DataDirs += [System.IO.Path]::GetFullPath($DataDir)
} else {
    $DataDirs += [System.IO.Path]::GetFullPath((Join-Path (Join-Path (Join-Path (Join-Path $HOME ".gemini") "antigravity") "plugin_data") "agy-harness-kit"))
    $DataDirs += [System.IO.Path]::GetFullPath((Join-Path (Join-Path (Join-Path (Join-Path $HOME ".gemini") "config") "plugin-data") "agy-harness-kit"))
}

$TargetFull = [System.IO.Path]::GetFullPath($TargetDir)
$HomeFull = [System.IO.Path]::GetFullPath($HOME)

# Safety guard against dangerous paths
foreach ($CheckPath in (@($TargetFull) + $DataDirs)) {
    $Trimmed = $CheckPath.TrimEnd('\', '/')
    if ($Trimmed.Length -lt 6 -or $Trimmed.Equals($HomeFull.TrimEnd('\', '/'), [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove unsafe path: $CheckPath"
    }
}

Write-Host "=== Antigravity Harness Kit Uninstaller ===" -ForegroundColor Cyan
Write-Host "  Plugin dir : $TargetFull"
if ($PurgeData) {
    Write-Host "  Data dirs  : $($DataDirs -join ', ') (WILL BE DELETED)" -ForegroundColor Yellow
} else {
    Write-Host "  Data dirs  : preserved (pass -PurgeData to remove)"
}

if (-not $Force) {
    $Answer = Read-Host "Proceed with uninstall? (y/N)"
    if ($Answer -notin @("y", "Y", "yes", "YES")) {
        Write-Host "Cancelled."
        exit 0
    }
}

if (Test-Path -LiteralPath $TargetFull) {
    Remove-Item -LiteralPath $TargetFull -Recurse -Force
    Write-Host "  [OK] Removed plugin directory: $TargetFull" -ForegroundColor Green
} else {
    Write-Host "  [INFO] Plugin directory not found: $TargetFull" -ForegroundColor Yellow
}

if ($PurgeData) {
    foreach ($DirToPurge in $DataDirs) {
        if (Test-Path -LiteralPath $DirToPurge) {
            Remove-Item -LiteralPath $DirToPurge -Recurse -Force
            Write-Host "  [OK] Purged plugin data directory: $DirToPurge" -ForegroundColor Green
        }
    }
}

Write-Host "Done. ~/.gemini/config/config.json was not modified."
