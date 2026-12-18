# XiaoVox Installation & Setup Guide

XiaoVox installs **everything in one step** (GUI, Wake Word, 2D/3D Avatars, `CLI-Anything`, and all 67 MCP tools) using [`uv`](https://docs.astral.sh/uv/), and registers the global **`xiaovox`** command so you can launch it from any terminal even after rebooting your PC.

---

## 1. Windows (Double-Click or PowerShell)

### Option A: Double-Click (Easiest)
1. Clone or download the `xiaovox` repository.
2. **Double-click `install.bat`** in the project root.
   - Installs `uv` if missing.
   - Syncs the full `.venv` (`PySide6`, `qasync`, `sherpa-onnx`, `cli-anything-hub`, `psutil`, `yt-dlp`, etc.).
   - Installs the global `xiaovox` command (`%LOCALAPPDATA%\xiaovox\bin\xiaovox.cmd`) into your User `PATH`.
   - Checks **Ego Lite (`ego-browser`)** and automatically offers to open [lite.ego.app/download](https://lite.ego.app/download) in your default browser if missing (finish Ego Lite GUI onboarding so `ego-browser` registers on `PATH`).
   - Runs `xiaovox doctor` to confirm all 67 MCP tools are active.

### Option B: PowerShell (1-Command from GitHub or Local)
```powershell
# Direct from GitHub:
irm https://raw.githubusercontent.com/Franklnir/xiaovox/main/scripts/install.ps1 | iex

# Or inside a cloned repository:
.\scripts\install.ps1
```

### After Restarting Windows
Open **any** terminal (PowerShell, CMD, or Windows Terminal) and run:
```powershell
xiaovox start
```
*(You can also double-click `start_xiaovox.bat`.)*

---

## 2. macOS (1 Command)

```bash
# Direct from GitHub:
curl -fsSL https://raw.githubusercontent.com/Franklnir/xiaovox/main/scripts/install.sh | bash

# Or inside a cloned repository:
bash ./scripts/install.sh
```
- Installs `uv`, syncs all dependencies (`--extra gui`), creates `~/.local/bin/xiaovox`, and adds `~/.local/bin` to `~/.zshrc` / `~/.bashrc`.
- Checks whether **Ego Lite (`ego-browser`)** is installed; if missing, automatically offers to open [lite.ego.app/download](https://lite.ego.app/download) in your default browser (finish GUI onboarding so `ego-browser` registers on `PATH`).
- After restarting macOS, open Terminal and run:
  ```bash
  xiaovox start
  ```

---

## 3. Linux (1 Command + Existing Browser Session via CDP)

```bash
bash ./scripts/install.sh
```
- Installs `uv`, syncs all dependencies (`--extra gui`), and registers `~/.local/bin/xiaovox`.
- **Browser Automation on Linux (No Ego Lite Needed)**:
  XiaoVox automatically bridges `ego.*` tools to your **existing Chrome, Chromium, Brave, or Edge session** using the **Chrome DevTools Protocol (CDP)** on port `9222`:
  - To reuse your currently logged-in browser profile (cookies, tabs, DevTools):
    ```bash
    google-chrome --remote-debugging-port=9222
    # or: chromium --remote-debugging-port=9222
    ```
  - You can customize the port or URL with `XIAOVOX_CDP_PORT` or `XIAOVOX_CDP_URL`.
  - If no CDP browser is running when a browser tool is called, XiaoVox automatically launches your installed Chromium/Chrome browser with remote debugging enabled.
- After restarting Linux, open any terminal and run:
  ```bash
  xiaovox start
  ```

---

## 4. Updating XiaoVox & Checking Health

```bash
xiaovox update        # Pull latest Git release & sync dependencies
xiaovox version       # Display installed XiaoVox version
xiaovox doctor        # Check OS, Browser Agent, CLI-Anything & 67 MCP tools
xiaovox doctor --json # Machine-readable diagnostics
```

---

## 5. Alternative Launch Modes

```bash
xiaovox start                  # Desktop GUI (default, with Native Settings & 2D/3D Avatars)
xiaovox start --mode tui       # Headless Terminal UI (requires `uv sync --extra tui`)
```
