<#
.SYNOPSIS
    Updates (or installs latest) Antigravity Harness Kit (agy-harness-kit) on Windows.

.DESCRIPTION
    1-command standalone updater for Antigravity Harness Kit (safe for both
    `.\update.ps1` and `irm https://raw.githubusercontent.com/rozetkaaaa/agy-harness-kit/main/update.ps1 | iex`):
      - If the plugin is already installed with scripts/updater.py, delegates
        directly to `python -S scripts/updater.py apply` (or check/rollback),
        giving atomic backups, SHA-256 verification, and auto-rollback.
      - If the plugin is not installed yet (or is an older pre-v2.1 copy),
        downloads the latest verified release from
        https://github.com/rozetkaaaa/agy-harness-kit and runs install.ps1
        without touching ~/.gemini/config/config.json or user data.

.PARAMETER TargetDir
    Plugin installation directory. Defaults to "$HOME\.gemini\config\plugins\agy-harness-kit".

.PARAMETER DataDir
    Optional explicit PLUGIN_DATA directory override.

.PARAMETER CheckOnly
    Check for a newer version without installing.

.PARAMETER Force
    Force update check / reinstall.

.PARAMETER Rollback
    Restore the previous backup via scripts/updater.py rollback.

.PARAMETER Json
    Emit JSON output from updater.py (or check mode).
#>
[CmdletBinding()]
param(
    [string]$TargetDir = "",
    [string]$DataDir = "",
    [switch]$CheckOnly,
    [switch]$Force,
    [switch]$Rollback,
    [switch]$Json
)

$Script:IsIexInvocation = [string]::IsNullOrEmpty($PSCommandPath)

function Exit-Updater {
    param(
        [int]$Code = 0,
        [string]$Message = ""
    )
    $global:LASTEXITCODE = $Code
    if ($Script:IsIexInvocation) {
        if ($Code -ne 0) {
            $ErrText = if (-not [string]::IsNullOrWhiteSpace($Message)) {
                $Message
            } else {
                "Antigravity Harness Kit updater failed with exit code $Code."
            }
            throw $ErrText
        }
        return
    }
    if (($Code -ne 0) -and (-not [string]::IsNullOrWhiteSpace($Message))) {
        Write-Error $Message
    }
    exit $Code
}

function Invoke-AgyHarnessUpdater {
    param(
        [string]$TargetDir = "",
        [string]$DataDir = "",
        [switch]$CheckOnly,
        [switch]$Force,
        [switch]$Rollback,
        [switch]$Json
    )

    $ErrorActionPreference = "Stop"

    try {
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    } catch {
    }

    $RepoSlug = "rozetkaaaa/agy-harness-kit"
    $ReleasesApi = "https://api.github.com/repos/$RepoSlug/releases/latest"
    $ManifestUrl = "https://raw.githubusercontent.com/$RepoSlug/main/release_manifest.json"
    $FallbackZipUrl = "https://github.com/$RepoSlug/archive/refs/heads/main.zip"
    $UserAgent = "agy-harness-kit-updater/2.1"
    $MaxDownloadBytes = 25 * 1024 * 1024
    $AllowedHosts = @(
        "github.com",
        "api.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "raw.githubusercontent.com",
        "codeload.github.com"
    )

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

    function Assert-AllowedGitHubUrl {
        param([string]$Url)
        $Uri = [System.Uri]$Url
        if ($Uri.Scheme -ne "https") {
            throw "Refusing non-HTTPS URL: $Url"
        }
        $HostLower = $Uri.Host.ToLowerInvariant()
        if ($AllowedHosts -notcontains $HostLower) {
            throw "Refusing untrusted download host '$HostLower' (allowed: $($AllowedHosts -join ', '))"
        }
    }

    function Parse-ChecksumFromText {
        param(
            [string]$Text,
            [string]$ExpectedName = ""
        )
        if ([string]::IsNullOrWhiteSpace($Text)) {
            return ""
        }
        $FallbackHash = ""
        foreach ($Line in ($Text -split "`r?`n")) {
            $Trimmed = $Line.Trim()
            if ($Trimmed -match '^([0-9a-fA-F]{64})(?:\s+\*?(.+))?$') {
                $Hash = $Matches[1].ToLowerInvariant()
                $FilePart = if ($Matches.Count -ge 3 -and $null -ne $Matches[2]) { $Matches[2].Trim() } else { "" }
                if ([string]::IsNullOrWhiteSpace($ExpectedName) -or ($FilePart -ieq $ExpectedName)) {
                    return $Hash
                }
                if ([string]::IsNullOrWhiteSpace($FallbackHash)) {
                    $FallbackHash = $Hash
                }
            }
        }
        return $FallbackHash
    }

    $DefaultTarget = Join-Path (Join-Path (Join-Path (Join-Path $HOME ".gemini") "config") "plugins") "agy-harness-kit"
    if ([string]::IsNullOrWhiteSpace($TargetDir)) {
        $TargetDir = $DefaultTarget
    }
    $TargetFull = [System.IO.Path]::GetFullPath($TargetDir)
    $DataFull = if (-not [string]::IsNullOrWhiteSpace($DataDir)) { [System.IO.Path]::GetFullPath($DataDir) } else { "" }

    # Probe real Python 3.9+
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

    # Path A: Delegate to installed scripts/updater.py when available
    $InstalledUpdater = Join-Path (Join-Path $TargetFull "scripts") "updater.py"
    if ((Test-Path -LiteralPath $InstalledUpdater) -and ($null -ne $PyExe)) {
        $Action = if ($Rollback) { "rollback" } elseif ($CheckOnly) { "check" } else { "apply" }
        $RunArgs = @()
        $RunArgs += $PyArgs
        $RunArgs += @("-S", $InstalledUpdater, $Action)
        if ($Force -and ($Action -ne "rollback")) {
            $RunArgs += "--force"
        }
        if ($Json) {
            $RunArgs += "--json"
        }

        $PrevPluginRoot = $env:PLUGIN_ROOT
        $PrevPluginData = $env:PLUGIN_DATA
        $SubCode = 0
        try {
            $env:PLUGIN_ROOT = $TargetFull
            if (-not [string]::IsNullOrWhiteSpace($DataFull)) {
                $env:PLUGIN_DATA = $DataFull
            }
            if (-not $Json) {
                Write-Host "=== Antigravity Harness Kit Updater (Windows) ===" -ForegroundColor Cyan
                Write-Host "  Plugin : $TargetFull"
                Write-Host "  Action : $Action"
            }
            & $PyExe @RunArgs
            $SubCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        } finally {
            $env:PLUGIN_ROOT = $PrevPluginRoot
            $env:PLUGIN_DATA = $PrevPluginData
        }
        Exit-Updater -Code $SubCode
        return
    }

    if ($Rollback) {
        Exit-Updater -Code 1 -Message "Cannot rollback: installed updater not found at $InstalledUpdater (or Python 3.9+ missing)."
        return
    }

    # Path B: Plugin not installed yet (or pre-v2.1) -> fetch latest verified release from GitHub
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    } catch {
    }

    if (-not $Json) {
        Write-Host "=== Antigravity Harness Kit Bootstrap Updater (Windows) ===" -ForegroundColor Cyan
        Write-Host "  Repo   : https://github.com/$RepoSlug"
        Write-Host "  Target : $TargetFull"
    }

    $Headers = @{
        "User-Agent" = $UserAgent
        "Accept"     = "application/vnd.github+json"
    }

    $LatestVersion = ""
    $DownloadUrl = ""
    $ExpectedSha256 = ""
    $ZipFilename = ""
    $SourceKind = "fallback"

    # 1. Try GitHub Releases API
    try {
        Assert-AllowedGitHubUrl -Url $ReleasesApi
        $Rel = Invoke-RestMethod -Uri $ReleasesApi -Headers $Headers -TimeoutSec 15 -UseBasicParsing
        if ($null -ne $Rel) {
            if ($Rel.tag_name) {
                $LatestVersion = ([string]$Rel.tag_name).TrimStart("v", "V")
            }
            $ZipAsset = $null
            $ShaAsset = $null
            foreach ($Asset in @($Rel.assets)) {
                if ($null -eq $Asset) { continue }
                $AName = [string]$Asset.name
                if (($AName -like "*.zip") -and ($null -eq $ZipAsset)) {
                    $ZipAsset = $Asset
                } elseif (($AName -ieq "SHA256SUMS.txt") -or ($AName -like "*.sha256")) {
                    $ShaAsset = $Asset
                }
            }
            if ($null -ne $ZipAsset) {
                $DownloadUrl = [string]$ZipAsset.browser_download_url
                $ZipFilename = [string]$ZipAsset.name
                $SourceKind = "github_release"
                if ($null -ne $ShaAsset) {
                    try {
                        $ShaUrl = [string]$ShaAsset.browser_download_url
                        Assert-AllowedGitHubUrl -Url $ShaUrl
                        $ShaResp = Invoke-WebRequest -Uri $ShaUrl -Headers @{ "User-Agent" = $UserAgent } -TimeoutSec 15 -UseBasicParsing
                        $ShaText = if ($ShaResp.Content -is [byte[]]) { [System.Text.Encoding]::UTF8.GetString($ShaResp.Content) } else { [string]$ShaResp.Content }
                        $ExpectedSha256 = Parse-ChecksumFromText -Text $ShaText -ExpectedName $ZipFilename
                    } catch {
                    }
                }
            }
        }
    } catch {
    }

    # 2. Fallback to raw release_manifest.json on main branch
    if ([string]::IsNullOrWhiteSpace($DownloadUrl)) {
        try {
            Assert-AllowedGitHubUrl -Url $ManifestUrl
            $Manifest = Invoke-RestMethod -Uri $ManifestUrl -Headers @{ "User-Agent" = $UserAgent } -TimeoutSec 15 -UseBasicParsing
            if ($null -ne $Manifest) {
                if ($Manifest.version) { $LatestVersion = ([string]$Manifest.version).TrimStart("v", "V") }
                if ($Manifest.zip_url) { $DownloadUrl = [string]$Manifest.zip_url }
                if ($Manifest.zip_filename) { $ZipFilename = [string]$Manifest.zip_filename }
                if ($Manifest.sha256) { $ExpectedSha256 = ([string]$Manifest.sha256).Trim().ToLowerInvariant() }
                if (-not [string]::IsNullOrWhiteSpace($DownloadUrl)) {
                    $SourceKind = "release_manifest"
                }
            }
        } catch {
        }
    }

    # 3. Fallback to GitHub main branch archive
    if ([string]::IsNullOrWhiteSpace($DownloadUrl)) {
        $DownloadUrl = $FallbackZipUrl
        $ZipFilename = "agy-harness-kit-main.zip"
        $SourceKind = "branch_archive"
    }

    Assert-AllowedGitHubUrl -Url $DownloadUrl

    if ($CheckOnly) {
        $InstalledVersion = ""
        $InstalledManifest = Join-Path $TargetFull "plugin.json"
        if (Test-Path -LiteralPath $InstalledManifest) {
            try {
                $PData = Get-Content -LiteralPath $InstalledManifest -Raw -Encoding UTF8 | ConvertFrom-Json
                $InstalledVersion = [string]$PData.version
            } catch {
            }
        }
        $OutObj = @{
            ok                = $true
            installed_version = $InstalledVersion
            latest_version    = $LatestVersion
            download_url      = $DownloadUrl
            source            = $SourceKind
            has_sha256        = (-not [string]::IsNullOrWhiteSpace($ExpectedSha256))
        }
        if ($Json) {
            $OutObj | ConvertTo-Json -Depth 4
        } else {
            Write-Host "  Installed : $(if ($InstalledVersion) { "v$InstalledVersion" } else { '(not installed)' })"
            Write-Host "  Latest    : $(if ($LatestVersion) { "v$LatestVersion" } else { 'main' }) ($SourceKind)"
            Write-Host "  Package   : $DownloadUrl"
        }
        Exit-Updater -Code 0
        return
    }

    $TempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("agy-harness-update-" + [System.Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $TempRoot -Force | Out-Null
    $InstallCode = 0

    try {
        $ZipPath = Join-Path $TempRoot "release.zip"
        Write-Host "  [GET] Downloading $DownloadUrl ..." -ForegroundColor Cyan
        try {
            Invoke-WebRequest -Uri $DownloadUrl -OutFile $ZipPath -Headers @{ "User-Agent" = $UserAgent } -TimeoutSec 45 -UseBasicParsing
        } catch {
            if ($DownloadUrl -ne $FallbackZipUrl) {
                Write-Warning "Release download failed; falling back to $FallbackZipUrl"
                Assert-AllowedGitHubUrl -Url $FallbackZipUrl
                $ExpectedSha256 = ""
                Invoke-WebRequest -Uri $FallbackZipUrl -OutFile $ZipPath -Headers @{ "User-Agent" = $UserAgent } -TimeoutSec 45 -UseBasicParsing
            } else {
                throw
            }
        }

        $ZipLen = (Get-Item -LiteralPath $ZipPath).Length
        if ($ZipLen -le 0 -or $ZipLen -gt $MaxDownloadBytes) {
            throw "Downloaded archive size ($ZipLen bytes) exceeds allowed limit ($MaxDownloadBytes bytes)."
        }

        if (-not [string]::IsNullOrWhiteSpace($ExpectedSha256)) {
            $ActualSha256 = (Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($ActualSha256 -ne $ExpectedSha256.ToLowerInvariant()) {
                throw "SHA-256 verification FAILED! Expected $ExpectedSha256, got $ActualSha256."
            }
            Write-Host "  [OK] SHA-256 verified ($ActualSha256)." -ForegroundColor Green
        }

        $ExtractDir = Join-Path $TempRoot "extracted"
        New-Item -ItemType Directory -Path $ExtractDir -Force | Out-Null
        $ExtractFull = [System.IO.Path]::GetFullPath($ExtractDir).TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar

        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $Archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
        try {
            foreach ($Entry in $Archive.Entries) {
                $RelEntry = $Entry.FullName -replace '/', '\'
                $DestPath = [System.IO.Path]::GetFullPath((Join-Path $ExtractDir $RelEntry))
                if (-not $DestPath.StartsWith($ExtractFull, [System.StringComparison]::OrdinalIgnoreCase)) {
                    throw "Zip-slip path traversal detected in archive entry: $($Entry.FullName)"
                }
                if ([string]::IsNullOrEmpty($Entry.Name)) {
                    New-Item -ItemType Directory -Path $DestPath -Force | Out-Null
                } else {
                    $ParentDir = Split-Path -Parent $DestPath
                    if (-not (Test-Path -LiteralPath $ParentDir)) {
                        New-Item -ItemType Directory -Path $ParentDir -Force | Out-Null
                    }
                    [System.IO.Compression.ZipFileExtensions]::ExtractToFile($Entry, $DestPath, $true)
                }
            }
        } finally {
            $Archive.Dispose()
        }

        $PluginManifest = Get-ChildItem -LiteralPath $ExtractDir -Filter "plugin.json" -Recurse -File | Select-Object -First 1
        if ($null -eq $PluginManifest) {
            throw "Downloaded archive does not contain plugin.json."
        }
        $StagedRoot = $PluginManifest.Directory.FullName

        # Install directly in-process without invoking extracted .ps1 files from disk,
        # so `irm ... | iex` works cleanly even under default Windows Restricted ExecutionPolicy.
        $DefaultFull = [System.IO.Path]::GetFullPath($DefaultTarget)
        $IsCustomTarget = -not $TargetFull.TrimEnd('\', '/').Equals($DefaultFull.TrimEnd('\', '/'), [System.StringComparison]::OrdinalIgnoreCase)

        $ResolvedDataDir = $DataFull
        if ([string]::IsNullOrWhiteSpace($ResolvedDataDir)) {
            if (-not $IsCustomTarget) {
                $EnvPluginData = $env:PLUGIN_DATA
                $EnvAppData = $env:ANTIGRAVITY_APP_DATA_DIR
                $AgyAppDir = Join-Path (Join-Path $HOME ".gemini") "antigravity"
                if ((-not [string]::IsNullOrWhiteSpace($EnvPluginData)) -and ($EnvPluginData -notlike "*`${*") -and ($EnvPluginData -notlike "*%PLUGIN_*")) {
                    $ResolvedDataDir = $EnvPluginData
                } elseif ((-not [string]::IsNullOrWhiteSpace($EnvAppData)) -and ($EnvAppData -notlike "*`${*")) {
                    $ResolvedDataDir = Join-Path (Join-Path $EnvAppData "plugin_data") "agy-harness-kit"
                } elseif (Test-Path -LiteralPath $AgyAppDir) {
                    $ResolvedDataDir = Join-Path (Join-Path $AgyAppDir "plugin_data") "agy-harness-kit"
                } else {
                    $ResolvedDataDir = Join-Path (Join-Path (Join-Path (Join-Path $HOME ".gemini") "config") "plugin-data") "agy-harness-kit"
                }
            } else {
                $ParentDir = Split-Path -Parent $TargetFull
                $ParentLeaf = Split-Path -Leaf $ParentDir
                if ($ParentLeaf -ieq "plugins") {
                    $ConfigRoot = Split-Path -Parent $ParentDir
                    $ResolvedDataDir = Join-Path (Join-Path $ConfigRoot "plugin-data") "agy-harness-kit"
                } else {
                    $ResolvedDataDir = Join-Path (Join-Path $ParentDir "plugin-data") "agy-harness-kit"
                }
            }
        }
        $ResolvedDataFull = [System.IO.Path]::GetFullPath($ResolvedDataDir)

        $InstalledVersionText = $LatestVersion
        try {
            $StagedMeta = Get-Content -LiteralPath $PluginManifest.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($StagedMeta -and $StagedMeta.version) {
                $InstalledVersionText = [string]$StagedMeta.version
            }
        } catch {
        }

        Write-Host "  [RUN] Installing v$InstalledVersionText into $TargetFull ..." -ForegroundColor Cyan
        Write-Host "  Data   : $ResolvedDataFull"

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
        $Stack.Push($StagedRoot)
        while ($Stack.Count -gt 0) {
            $Current = $Stack.Pop()
            $RelCurrent = ""
            if ($Current.Length -gt $StagedRoot.Length) {
                $RelCurrent = $Current.Substring($StagedRoot.Length).TrimStart('\', '/')
            }
            foreach ($DirInfo in (Get-ChildItem -LiteralPath $Current -Directory -Force -ErrorAction SilentlyContinue)) {
                if ($ExcludedDirs -contains $DirInfo.Name) { continue }
                $Stack.Push($DirInfo.FullName)
            }
            foreach ($FileInfo in (Get-ChildItem -LiteralPath $Current -File -Force -ErrorAction SilentlyContinue)) {
                $NameLower = $FileInfo.Name.ToLowerInvariant()
                if (($ExcludedFiles -contains $FileInfo.Name) -or ($ExcludedFiles -contains $NameLower)) { continue }
                if ($NameLower.StartsWith(".env.")) { continue }
                if ($ExcludedExts -contains $FileInfo.Extension.ToLowerInvariant()) { continue }

                $DestDir = if ([string]::IsNullOrEmpty($RelCurrent)) { $TargetFull } else { Join-Path $TargetFull $RelCurrent }
                if (-not (Test-Path -LiteralPath $DestDir)) {
                    New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
                }
                Copy-Item -LiteralPath $FileInfo.FullName -Destination (Join-Path $DestDir $FileInfo.Name) -Force
                $CopiedCount++
            }
        }
        Write-Host "  [OK] Copied $CopiedCount clean plugin file(s)." -ForegroundColor Green

        $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        $PresetFile = Join-Path (Join-Path $TargetFull "defaults") "settings.preset.json"
        $SettingsFile = Join-Path $ResolvedDataFull "settings.json"
        if (-not (Test-Path -LiteralPath $ResolvedDataFull)) {
            New-Item -ItemType Directory -Path $ResolvedDataFull -Force | Out-Null
        }
        if (Test-Path -LiteralPath $PresetFile) {
            if (-not (Test-Path -LiteralPath $SettingsFile)) {
                $PresetText = [System.IO.File]::ReadAllText($PresetFile, $Utf8NoBom)
                [System.IO.File]::WriteAllText($SettingsFile, $PresetText, $Utf8NoBom)
                Write-Host "  [OK] Seeded initial settings.json from preset -> $SettingsFile." -ForegroundColor Green
            } else {
                Write-Host "  [INFO] Preserved existing $SettingsFile." -ForegroundColor Yellow
            }
        }

        if ($null -eq $PyExe) {
            Write-Warning "Python 3.9+ was not found on PATH. Install Python 3.10+ for hooks and the MCP server."
        } else {
            Write-Host "  [OK] Verified Python 3.9+: $PyExe $($PyArgs -join ' ')" -ForegroundColor Green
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

            $VerifyScript = Join-Path (Join-Path $TargetFull "scripts") "verify_plugin.py"
            if (Test-Path -LiteralPath $VerifyScript) {
                Write-Host "  [RUN] Verifying installed plugin..." -ForegroundColor Cyan
                $VerifyArgs = @()
                $VerifyArgs += $PyArgs
                $VerifyArgs += @("-S", $VerifyScript, "--plugin-root", $TargetFull, "--skip-tests")
                & $PyExe @VerifyArgs
                $InstallCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
                if ($InstallCode -ne 0) {
                    throw "Plugin verification failed (exit code $InstallCode)."
                }
            }
        }

        Write-Host ""
        Write-Host "Update complete (Antigravity Harness Kit v$InstalledVersionText)!" -ForegroundColor Green
        Write-Host "  Restart MCP server in Antigravity (or reopen Harness Kit) to load the updated UI."
    } finally {
        if (Test-Path -LiteralPath $TempRoot) {
            Remove-Item -LiteralPath $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
        }
    }

    Exit-Updater -Code $InstallCode
}

Invoke-AgyHarnessUpdater `
    -TargetDir $TargetDir `
    -DataDir $DataDir `
    -CheckOnly:$CheckOnly `
    -Force:$Force `
    -Rollback:$Rollback `
    -Json:$Json
