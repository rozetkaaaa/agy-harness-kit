<#
.SYNOPSIS
    Installs Antigravity Harness Kit (agy-harness-kit) on Windows.

.DESCRIPTION
    Copies clean plugin files into the Antigravity plugins directory (default:
    ~/.gemini/config/plugins/agy-harness-kit), ensures defaults/update_channel.json
    is installed for automatic GitHub update checks, seeds calibrated v2.1 defaults
    from defaults/settings.preset.json into PLUGIN_DATA/settings.json without
    clobbering existing user settings, adapts mcp_config.json if only `py -3`
    is installed on the target PC, and runs verify_plugin.py.
    Never modifies ~/.gemini/config/config.json.

.PARAMETER TargetDir
    Destination plugin directory. Defaults to "$HOME\.gemini\config\plugins\agy-harness-kit".

.PARAMETER DataDir
    Destination PLUGIN_DATA directory for settings.json. When -TargetDir is custom
    and -DataDir is omitted, uses an isolated sibling plugin-data directory.

.PARAMETER ForcePreset
    Overwrite existing settings.json with defaults/settings.preset.json (preserves
    recent_files.json and metrics.json). Alias: -ResetSettings.

.PARAMETER SkipVerify
    Skip running scripts/verify_plugin.py after installation.
#>
[CmdletBinding()]
param(
    [string]$TargetDir = "",
    [string]$DataDir = "",
    [Alias("ResetSettings")]
    [switch]$ForcePreset,
    [switch]$SkipVerify
)

$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
} catch {
}

function Test-RealPython39 {
    param(
        [string]$Exe,
        [string[]]$PrefixArgs = @()
    )
    $Cmd = Get-Command $Exe -ErrorAction SilentlyContinue
    if ($null -eq $Cmd) {
        return $false
    }
    try {
        $ProbeArgs = @()
        $ProbeArgs += $PrefixArgs
        $ProbeArgs += @("-S", "-c", "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 2)")
        $PrevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $null = & $Exe @ProbeArgs 2>$null
            $Code = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $PrevEap
        }
        return ($Code -eq 0)
    } catch {
        return $false
    }
}

$SourceDir = (Resolve-Path -LiteralPath $PSScriptRoot).Path
if (-not (Test-Path -LiteralPath (Join-Path $SourceDir "plugin.json"))) {
    throw "plugin.json not found in $SourceDir. Run install.ps1 from the agy-harness-kit folder."
}

$DefaultTarget = Join-Path (Join-Path (Join-Path (Join-Path $HOME ".gemini") "config") "plugins") "agy-harness-kit"
$DefaultFull = [System.IO.Path]::GetFullPath($DefaultTarget)
if ([string]::IsNullOrWhiteSpace($TargetDir)) {
    $TargetDir = $DefaultTarget
}

$TargetFull = [System.IO.Path]::GetFullPath($TargetDir)
$IsCustomTarget = -not $TargetFull.TrimEnd('\', '/').Equals($DefaultFull.TrimEnd('\', '/'), [System.StringComparison]::OrdinalIgnoreCase)
if ($TargetFull.TrimEnd('\', '/').Equals($SourceDir.TrimEnd('\', '/'), [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "TargetDir cannot be the same directory as the installer source ($SourceDir)."
}

if ([string]::IsNullOrWhiteSpace($DataDir)) {
    if (-not $IsCustomTarget) {
        $EnvPluginData = $env:PLUGIN_DATA
        $EnvAppData = $env:ANTIGRAVITY_APP_DATA_DIR
        $AgyAppDir = Join-Path (Join-Path $HOME ".gemini") "antigravity"
        if ((-not [string]::IsNullOrWhiteSpace($EnvPluginData)) -and ($EnvPluginData -notlike "*`${*") -and ($EnvPluginData -notlike "*%PLUGIN_*")) {
            $DataDir = $EnvPluginData
        } elseif ((-not [string]::IsNullOrWhiteSpace($EnvAppData)) -and ($EnvAppData -notlike "*`${*")) {
            $DataDir = Join-Path (Join-Path $EnvAppData "plugin_data") "agy-harness-kit"
        } elseif (Test-Path -LiteralPath $AgyAppDir) {
            $DataDir = Join-Path (Join-Path $AgyAppDir "plugin_data") "agy-harness-kit"
        } else {
            $DataDir = Join-Path (Join-Path (Join-Path (Join-Path $HOME ".gemini") "config") "plugin-data") "agy-harness-kit"
        }
    } else {
        $ParentDir = Split-Path -Parent $TargetFull
        $ParentLeaf = Split-Path -Leaf $ParentDir
        if ($ParentLeaf -ieq "plugins") {
            $ConfigRoot = Split-Path -Parent $ParentDir
            $DataDir = Join-Path (Join-Path $ConfigRoot "plugin-data") "agy-harness-kit"
        } else {
            $DataDir = Join-Path (Join-Path $ParentDir "plugin-data") "agy-harness-kit"
        }
    }
}
$DataFull = [System.IO.Path]::GetFullPath($DataDir)

Write-Host "=== Antigravity Harness Kit v2.1 Installer (Windows) ===" -ForegroundColor Cyan
Write-Host "  Source : $SourceDir"
Write-Host "  Target : $TargetFull"
Write-Host "  Data   : $DataFull"

$ExcludedDirs = @(
    ".git", ".github", "node_modules", "__pycache__", ".venv", "venv",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".vscode", ".idea",
    "turn_state", "plugin-data", "plugin_data", "backups", "screenshots"
)
$ExcludedFiles = @(
    "recent_files.json", "metrics.json", "settings.json", "update_state.json",
    "config.json", "release_manifest.json", "SHA256SUMS.txt",
    ".env", ".coverage", ".DS_Store", "Thumbs.db", "package-lock.json"
)
$ExcludedExts = @(".pyc", ".pyo", ".pyd", ".log", ".tmp", ".lock", ".bak", ".pem", ".key", ".zip", ".sha256")

if (-not (Test-Path -LiteralPath $TargetFull)) {
    New-Item -ItemType Directory -Path $TargetFull -Force | Out-Null
}

$CopiedCount = 0
$Stack = New-Object System.Collections.Generic.Stack[string]
$Stack.Push($SourceDir)

while ($Stack.Count -gt 0) {
    $Current = $Stack.Pop()
    $RelCurrent = ""
    if ($Current.Length -gt $SourceDir.Length) {
        $RelCurrent = $Current.Substring($SourceDir.Length).TrimStart('\', '/')
    }

    foreach ($DirInfo in (Get-ChildItem -LiteralPath $Current -Directory -Force -ErrorAction SilentlyContinue)) {
        if ($ExcludedDirs -contains $DirInfo.Name) {
            continue
        }
        $Stack.Push($DirInfo.FullName)
    }

    foreach ($FileInfo in (Get-ChildItem -LiteralPath $Current -File -Force -ErrorAction SilentlyContinue)) {
        $NameLower = $FileInfo.Name.ToLowerInvariant()
        if (($ExcludedFiles -contains $FileInfo.Name) -or ($ExcludedFiles -contains $NameLower)) {
            continue
        }
        if ($NameLower.StartsWith(".env.")) {
            continue
        }
        if ($ExcludedExts -contains $FileInfo.Extension.ToLowerInvariant()) {
            continue
        }

        $DestDir = if ([string]::IsNullOrEmpty($RelCurrent)) { $TargetFull } else { Join-Path $TargetFull $RelCurrent }
        if (-not (Test-Path -LiteralPath $DestDir)) {
            New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
        }
        $DestFile = Join-Path $DestDir $FileInfo.Name
        Copy-Item -LiteralPath $FileInfo.FullName -Destination $DestFile -Force
        $CopiedCount++
    }
}

Write-Host "  [OK] Copied $CopiedCount clean plugin file(s)." -ForegroundColor Green

# Ensure defaults/update_channel.json is present for cross-device auto-updates
$SrcChannelFile = Join-Path (Join-Path $SourceDir "defaults") "update_channel.json"
$DstChannelFile = Join-Path (Join-Path $TargetFull "defaults") "update_channel.json"
if ((Test-Path -LiteralPath $SrcChannelFile) -and (-not (Test-Path -LiteralPath $DstChannelFile))) {
    $DstDefaultsDir = Split-Path -Parent $DstChannelFile
    if (-not (Test-Path -LiteralPath $DstDefaultsDir)) {
        New-Item -ItemType Directory -Path $DstDefaultsDir -Force | Out-Null
    }
    Copy-Item -LiteralPath $SrcChannelFile -Destination $DstChannelFile -Force
}
if (Test-Path -LiteralPath $DstChannelFile) {
    Write-Host "  [OK] Installed update channel config -> $DstChannelFile." -ForegroundColor Green
} else {
    Write-Warning "defaults/update_channel.json not found; auto-updates will require channel config."
}

# Seed defaults/settings.preset.json -> PLUGIN_DATA/settings.json (UTF-8 without BOM)
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$PresetFile = Join-Path (Join-Path $TargetFull "defaults") "settings.preset.json"
$SettingsFile = Join-Path $DataFull "settings.json"
if (-not (Test-Path -LiteralPath $DataFull)) {
    New-Item -ItemType Directory -Path $DataFull -Force | Out-Null
}

if (Test-Path -LiteralPath $PresetFile) {
    if ($ForcePreset -or (-not (Test-Path -LiteralPath $SettingsFile))) {
        $PresetText = [System.IO.File]::ReadAllText($PresetFile, $Utf8NoBom)
        [System.IO.File]::WriteAllText($SettingsFile, $PresetText, $Utf8NoBom)
        if ($ForcePreset) {
            Write-Host "  [OK] Applied defaults/settings.preset.json -> $SettingsFile (-ForcePreset)." -ForegroundColor Green
        } else {
            Write-Host "  [OK] Seeded initial settings.json from preset -> $SettingsFile." -ForegroundColor Green
        }
    } else {
        Write-Host "  [INFO] Preserved existing $SettingsFile (pass -ForcePreset to overwrite toggles)." -ForegroundColor Yellow
    }
} else {
    Write-Warning "defaults/settings.preset.json not found; plugin will use built-in DEFAULT_SETTINGS."
}

# Real Python 3.9+ probe (rejects 0-byte WindowsApps Store stubs)
$PyExe = $null
$PyArgs = @()
if (Test-RealPython39 -Exe "python") {
    $PyExe = "python"
} elseif (Test-RealPython39 -Exe "py" -PrefixArgs @("-3")) {
    $PyExe = "py"
    $PyArgs = @("-3")
} elseif (Test-RealPython39 -Exe "python3") {
    $PyExe = "python3"
}

if ($null -eq $PyExe) {
    Write-Warning "Python 3.9+ was not found on PATH (Microsoft Store stubs are ignored). Install Python 3.10+ for hooks and the MCP server."
} else {
    Write-Host "  [OK] Verified Python 3.9+: $PyExe $($PyArgs -join ' ')" -ForegroundColor Green

    # If target PC only has `py -3` or `python3` (no `python`), adapt installed mcp_config.json portably
    $InstalledMcp = Join-Path $TargetFull "mcp_config.json"
    if (($PyExe -ne "python") -and (Test-Path -LiteralPath $InstalledMcp)) {
        $PatchArgs = @()
        $PatchArgs += $PyArgs
        $PatchArgs += @(
            "-S", "-c",
            "import json, pathlib, sys; p = pathlib.Path(sys.argv[1]); d = json.loads(p.read_text(encoding='utf-8')); h = d.get('mcpServers', {}).get('harness'); h['command'] = sys.argv[2]; extra = sys.argv[3:]; h['args'] = extra + [a for a in h.get('args', []) if a not in extra]; p.write_text(json.dumps(d, indent=2) + '\n', encoding='utf-8')",
            $InstalledMcp, $PyExe
        )
        $PatchArgs += $PyArgs
        & $PyExe @PatchArgs
        Write-Host "  [OK] Adapted installed mcp_config.json command -> $PyExe $($PyArgs -join ' ')" -ForegroundColor Green
    }

    if (-not $SkipVerify) {
        $VerifyScript = Join-Path (Join-Path $TargetFull "scripts") "verify_plugin.py"
        if (Test-Path -LiteralPath $VerifyScript) {
            Write-Host "  [RUN] Verifying installed plugin..." -ForegroundColor Cyan
            $RunArgs = @()
            $RunArgs += $PyArgs
            $RunArgs += @("-S", $VerifyScript, "--plugin-root", $TargetFull, "--skip-tests")
            & $PyExe @RunArgs
            if ($LASTEXITCODE -ne 0) {
                throw "Plugin verification failed (exit code $LASTEXITCODE)."
            }
        }
    }
}

Write-Host ""
Write-Host "Installation complete (Antigravity Harness Kit v2.1.0)!" -ForegroundColor Green
Write-Host "Next steps in Antigravity 2.0:"
Write-Host "  1. Open Customizations -> Antigravity Harness Kit (or click customization://agy-harness-kit)."
Write-Host "  2. Open Side Pane -> 'Harness & Files' or Global Sidebar -> 'Harness Kit'."
Write-Host "  3. Updates: background checks run automatically every 6h; apply in 1 click inside Harness Studio or run .\update.ps1."
Write-Host "  4. No restart needed (Antigravity live-reloads plugins; ~/.gemini/config/config.json was not modified)."
