#Requires -Version 5.1
$ErrorActionPreference = "Stop"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  XiaoVox - Windows Full 1-Click Installer" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

# Detect whether running locally inside the repo or remotely via `irm ... | iex`
$RepoRoot = if ($PSScriptRoot) { Split-Path -Parent $PSScriptRoot } else { (Get-Location).Path }
if (-not (Test-Path (Join-Path $RepoRoot "pyproject.toml"))) {
    $RepoUrl = if ($env:XIAOVOX_REPO_URL) { $env:XIAOVOX_REPO_URL } else { "https://github.com/Franklnir/xiaovox.git" }
    $TargetDir = Join-Path (Get-Location).Path "xiaovox"
    if (-not (Test-Path $TargetDir)) {
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
            throw "Git is required for remote installation. Install Git or download the ZIP archive first."
        }
        Write-Host "[0/6] Cloning XiaoVox into $TargetDir..." -ForegroundColor Yellow
        git clone $RepoUrl $TargetDir
    }
    $RepoRoot = $TargetDir
}
Set-Location $RepoRoot

# 1. Ensure uv is installed
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "[1/6] Installing uv package manager..." -ForegroundColor Yellow
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:Path"
} else {
    Write-Host "[1/6] uv detected: $(uv --version)" -ForegroundColor Green
}

# 2. Sync full Python environment, GUI, Wake Word, CLI-Anything, & all MCP tools
Write-Host "[2/6] Installing full XiaoVox environment (GUI, Wake Word, CLI-Anything, 67 MCP tools)..." -ForegroundColor Yellow
uv sync --extra gui

# 3. Install global `xiaovox` terminal command (persists across Windows restarts)
Write-Host "[3/6] Installing global 'xiaovox' command into PATH..." -ForegroundColor Yellow
$BinDir = Join-Path $env:LOCALAPPDATA "xiaovox\bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$ShimPath = Join-Path $BinDir "xiaovox.cmd"
$ShimContent = @"
@echo off
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set XIAOVOX_LOCALE=en_US
set XIAOVOX_LANG=en_US
cd /d "$RepoRoot"
"$RepoRoot\.venv\Scripts\python.exe" "$RepoRoot\main.py" %*
"@
Set-Content -Path $ShimPath -Value $ShimContent -Encoding ASCII

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $UserPath) { $UserPath = "" }
$PathEntries = $UserPath.Split(";") | Where-Object { $_ -ne "" }
if ($PathEntries -notcontains $BinDir) {
    $NewUserPath = if ($UserPath) { "$UserPath;$BinDir" } else { $BinDir }
    [Environment]::SetEnvironmentVariable("Path", $NewUserPath, "User")
    Write-Host "      Added $BinDir to your User PATH (works after reboot in any terminal)." -ForegroundColor Green
} else {
    Write-Host "      $BinDir is already in your User PATH." -ForegroundColor Green
}
if (($env:Path.Split(";")) -notcontains $BinDir) {
    $env:Path = "$BinDir;$env:Path"
}

# 4. Configure default English locale
Write-Host "[4/6] Configuring default English locale (en_US)..." -ForegroundColor Yellow
$env:XIAOVOX_LOCALE = "en_US"
$env:XIAOVOX_LANG = "en_US"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

# 5. Check Ego Lite browser agent installation (Windows supported)
Write-Host "[5/6] Checking Ego Lite (ego-browser) browser agent..." -ForegroundColor Yellow
$EgoDownloadUrl = "https://lite.ego.app/download"
$EgoBin = Get-Command ego-browser -ErrorAction SilentlyContinue
$EgoDefault = Join-Path $env:USERPROFILE ".local\share\ego\active_version_dir\ego-browser.exe"
if ($EgoBin -or (Test-Path $EgoDefault)) {
    $ResolvedEgo = if ($EgoBin) { $EgoBin.Source } else { $EgoDefault }
    Write-Host "      Ego Lite detected: $ResolvedEgo" -ForegroundColor Green
} else {
    Write-Host "      [!] XiaoVox Recommendation: Ego Lite (ego-browser) is not installed yet." -ForegroundColor Yellow
    Write-Host "          Install Ego Lite first and complete its onboarding so XiaoVox can control your browser." -ForegroundColor Yellow
    Write-Host "          Official download: $EgoDownloadUrl" -ForegroundColor Cyan
    if ([Environment]::UserInteractive -and -not $env:CI) {
        $Reply = Read-Host "      Open $EgoDownloadUrl in your default browser now? [Y/n]"
        if ([string]::IsNullOrWhiteSpace($Reply) -or $Reply -match '^[Yy]') {
            Start-Process $EgoDownloadUrl
            Write-Host "      Opened Ego Lite download page. Finish the installer & GUI onboarding, then run 'xiaovox start'." -ForegroundColor Green
        }
    }
}

# 6. Run XiaoVox Doctor & MCP Tool Verification
Write-Host "[6/6] Running XiaoVox Doctor & verifying all MCP tools..." -ForegroundColor Yellow
& "$RepoRoot\.venv\Scripts\python.exe" "$RepoRoot\main.py" doctor

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "  XiaoVox installation complete!" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "Open any terminal (even after restarting Windows) and run:"
Write-Host "  xiaovox start    - Launch the XiaoVox Desktop UI" -ForegroundColor Cyan
Write-Host "  xiaovox update   - Pull latest release & sync packages" -ForegroundColor Cyan
Write-Host "  xiaovox doctor   - Check system, Ego Lite & 67 MCP tools" -ForegroundColor Cyan
Write-Host "  xiaovox version  - Show installed version" -ForegroundColor Cyan
Write-Host "  (Or double-click start_xiaovox.bat)"
