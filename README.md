# XiaoVox

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Version](https://img.shields.io/badge/Version-2.2.2-brightgreen.svg)](./src/constants/system.py)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](#os-compatibility-matrix)

**XiaoVox** is an ethical, open-source, English-first **voice AI desktop agent**, local MCP task orchestrator, and 2D/3D avatar companion built on top of [py-xiaozhi](https://github.com/huangjunsen0406/py-xiaozhi).

Speak a wake word (`ALEXA` by default) or type a command, and XiaoVox can control your PC, automate browsers, orchestrate long-running multi-step tasks without timing out, run developer workflows, and invoke any software CLI via **CLI-Anything** — all from a single cross-platform 1-command install.

---

## Why XiaoVox? (Key Capabilities & Benefits)

- **Full PC & Desktop Control (`desktop.*`)**: Open/close/focus/minimize/maximize/snap/resize windows, inspect Windows UI Automation trees, click/type/hotkey, read/write clipboard, take screenshots, check CPU/RAM/disk/battery, lock screen, send native desktop notifications, and run shell commands or background jobs.
- **CLI-Anything Integration (`cli_anything.*`)**: Built-in `cli-anything-hub` lets XiaoVox discover, install, and invoke structured CLI wrappers for external desktop & creative software (e.g., LibreOffice, GIMP, Blender, FFmpeg, etc.) directly as reliable MCP tools instead of fragile mouse clicks.
- **Cross-Platform Browser Agent (`ego.*`)**:
  - **Windows & macOS**: Powered by **Ego Lite (`ego-browser`)** — supports multi-tab TaskSpaces, accessibility snapshots, clicking/filling/scrolling, JS scripting, and importing existing Chrome/Edge/Brave profiles. If Ego Lite is not installed yet, XiaoVox proactively advises you during installation and startup to install it first.
  - **Linux (Zero Extra Browser Required)**: Automatically falls back to your **existing Chrome / Chromium / Brave / Edge session via Chrome DevTools Protocol (CDP, port 9222)** — preserving cookies, logins, DOM inspection, and DevTools `Runtime.evaluate` without needing an Ego Lite Linux binary.
- **Anti-Timeout Background Orchestrator (`agent.*`)**: Long-running or multi-step tasks run asynchronously in the local orchestrator with persistent state (`logs/tasks/state.json`), loop detection, automatic retries, session-guard hints, and **Auto-Nudge** callbacks that automatically resume the WebSocket conversation when background work finishes.
- **2D & 3D Interactive Avatars**: Native Qt6 GUI with built-in **Settings & Avatar Studio** supporting 3D VRM (`@pixiv/three-vrm`), 3D GLB (`Three.js`), and lightweight 2D Anime avatars with real-time status animations (`idle`, `listening`, `speaking`) and one-click asset downloads.
- **1-Command Install, Post-Reboot Global CLI & Easy Updates**: Install once and launch from any terminal on Windows, macOS, or Linux with `xiaovox start`, update with `xiaovox update`, and inspect health with `xiaovox doctor`.

---

## Verified Reliability & Test Results

Metrics below are measured directly from XiaoVox's real local execution log (`logs/tool_calls.jsonl`) and automated test suite (`pytest`):

| Metric | Measured Result | Source |
| :--- | :--- | :--- |
| **Live MCP Tool Success Rate** | **93.3%** (**111** succeeded / **119** total calls, **8** failed) | `logs/tool_calls.jsonl` |
| **Built-in Active MCP Tools** | **67 tools** across **10 namespaces** (`65` built-in + `camera` & `screenshot`) | `xiaovox doctor` |
| **Automated Unit Test Suite** | **100% passing** (`pytest tests/test_xiaovox.py`) | `tests/test_xiaovox.py` |

---

## Built-in MCP Tools (67 Total)

Every installation ships with all MCP namespaces ready out of the box:

| Namespace | Count | What It Enables |
| :--- | :---: | :--- |
| `desktop.*` | 17 | Shell commands, background jobs, window management (`focus`, `close`, `set_window_state`, `resize_move_window`), mouse/keyboard, UI Automation, clipboard, system info, lock screen, notifications |
| `ego.*` | 10 | Browser automation (`open`, `snapshot`, `act`, `batch`, `spaces`, `import_profile`, `run_script`, `find`, `finish`, `guide`) via Ego Lite (Win/macOS) or Chrome CDP (Linux) |
| `agent.*` | 7 | Anti-timeout background task orchestration (`start_task`, `task_status`, `list_tasks`, `resume_task`, `cancel_task`, `step_log`, `health`) |
| `music.*` | 7 | Local & streaming music search, playback, queue, and controls (`yt-dlp` + audio player) |
| `self.*` | 7 | Volume control, app launcher, weather, and core device utilities |
| `cli_anything.*` | 5 | Discover, install, inspect, and run **CLI-Anything** software harnesses |
| `dev.*` | 5 | File read/write/edit, directory listing, and code/file search |
| `skills.*` | 5 | Persistent learned skills & website/shortcut memory across sessions |
| `core` | 2 | Core system status & diagnostics |
| `camera` / `screenshot` | 2 | Webcam capture & desktop screenshot inspection |

---

## OS Compatibility Matrix

| Operating System | Core Voice, Wake Word, 67 MCP Tools & Avatars | Global CLI (`xiaovox start` / `update`) | Browser Agent (`ego.*`) |
| :--- | :---: | :---: | :--- |
| **Windows 10 / 11** | Full Support | Full Support (`%LOCALAPPDATA%\xiaovox\bin`) | **Ego Lite** (auto-checked; startup advisory if missing) |
| **macOS** | Full Support | Full Support (`~/.local/bin/xiaovox`) | **Ego Lite** (auto-checked; startup advisory if missing) |
| **Linux** | Full Support | Full Support (`~/.local/bin/xiaovox`) | **Existing Chrome/Chromium/Brave/Edge via CDP (port 9222)** |

---

## Quick Start (Install Once, Use Everywhere)

See [INSTALL.md](./INSTALL.md) for detailed OS-specific instructions.

### Windows (1-Command or Double-Click)
- **PowerShell (Direct from GitHub)**:
  ```powershell
  irm https://raw.githubusercontent.com/Franklnir/xiaovox/main/scripts/install.ps1 | iex
  ```
- **Or if already cloned**: Double-click **`install.bat`** or run `.\scripts\install.ps1`.
- **Ego Lite**: If Ego Lite (`ego-browser`) is not yet installed, the installer automatically offers to open the official download page ([lite.ego.app/download](https://lite.ego.app/download)) in your default browser so you can install it and finish onboarding.

### macOS & Linux (1 Command)
```bash
curl -fsSL https://raw.githubusercontent.com/Franklnir/xiaovox/main/scripts/install.sh | bash
```
*(Or if already cloned: `bash ./scripts/install.sh`)*
- **macOS**: If **Ego Lite** is not installed yet, the installer automatically offers to open [lite.ego.app/download](https://lite.ego.app/download) in your default browser (auto-detects Intel / Apple Silicon). Finish GUI onboarding so `ego-browser` is registered in `PATH`.
- **Linux**: No Ego Lite required. To let XiaoVox reuse your already-logged-in Chrome/Chromium session & DevTools, start your browser with:
  ```bash
  google-chrome --remote-debugging-port=9222
  ```
  *(If no CDP session is running, XiaoVox automatically launches Chromium/Chrome with remote debugging on port 9222 when needed.)*

---

## Daily Usage (Even After Restarting Your PC)

Once installed, open **any terminal** on Windows, macOS, or Linux:

```bash
xiaovox start     # Launch the XiaoVox Desktop UI (Avatar, Wake Word & Native Settings)
xiaovox update    # Pull the latest release from Git & sync dependencies
xiaovox doctor    # Verify OS, Browser Agent (Ego Lite / Linux CDP), CLI-Anything & 67 MCP tools
xiaovox version   # Show installed XiaoVox version
```

---

## Ethical Open-Source Attribution & License

XiaoVox is released under the **MIT License** ([LICENSE](./LICENSE)).

We ethically credit and preserve upstream copyrights:
- **[py-xiaozhi](https://github.com/huangjunsen0406/py-xiaozhi)** — Original voice client foundation (`Copyright (c) 2025 Junsen`, MIT License).
- **CLI-Anything (`cli-anything-hub`)** — Structured CLI-to-Agent tool integration.
- **3D & 2D Avatar Ecosystem** — [`@pixiv/three-vrm`](https://github.com/pixiv/three-vrm), `Three.js`, and CC0-licensed 3D models.
- **Wake Word & Speech** — [`sherpa-onnx`](https://github.com/k2-fsa/sherpa-onnx).

Full third-party notices are documented in [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md). Security guidelines and vulnerability reporting are in [SECURITY.md](./SECURITY.md).
