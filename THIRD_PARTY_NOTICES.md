# Third-Party Notices & Attributions

**XiaoVox** is an open-source voice AI desktop agent and derivative distribution
built upon the work of the open-source community. We gratefully acknowledge and
attribute the following projects:

## Core Upstream Project
- **py-xiaozhi** — Copyright (c) 2025 Junsen
  - License: MIT License
  - Repository: https://github.com/huangjunsen0406/py-xiaozhi
  - Role: Core voice client, WebSocket/MQTT audio protocol, MCP bridge, and Qt desktop foundation.

## 2D & 3D Avatar Ecosystem (MIT License)
- **@pixiv/three-vrm** — Pixiv Inc.
  - License: MIT License
  - Repository: https://github.com/pixiv/three-vrm
  - Role: 3D VRM 1.0 avatar rendering on Three.js (expressions, blinking, WebGL).
- **TalkingHead (`@met4citizen/talkinghead`)** — Mika Suominen (met4citizen)
  - License: MIT License
  - Repository: https://github.com/met4citizen/talkinghead
  - Role: 3D GLB full-body/bust avatar engine with real-time lip-sync and animations.
- **iki** — zeikar
  - License: MIT License
  - Repository: https://github.com/zeikar/iki
  - Role: Open-source 2D VTuber / Live2D alternative with WebGL2 runtime.
- **hyperframes-avatar** — MIt9
  - License: MIT License
  - Repository: https://github.com/MIt9/hyperframes-avatar
  - Role: Lightweight 2D layered sprite & talking portrait renderer.
- **Three.js** — Mr.doob & contributors
  - License: MIT License
  - Repository: https://github.com/mrdoob/three.js
- **Bundled 3D Sample Avatars (`assets/avatar/models/`)** — CC0 1.0 Universal (Public Domain)
  - Includes `RobotExpressive.glb` (Three.js CC0 sample) and CC0 VRM avatar models (`Robert_Male.vrm`, `Rose_Female.vrm`, `Mikel_Male.vrm`, `Observer_SciFi.vrm`, `Rabbit_Mascot.vrm`).

## Runtime, Audio, UI & Packaging Dependencies
All external Python and system packages are installed dynamically via `uv`/`pip`
and retain their respective licenses:
- **PySide6** — LGPLv3 (dynamically installed via `pip`/`uv`, not statically bundled)
- **sherpa-onnx** — Apache-2.0 License
- **cli-anything-hub (CLI-Anything)** — Open-source CLI-to-Agent harness hub
- **yt-dlp** — The Unlicense
- **psutil** — BSD-3-Clause License
- **aiohttp** — Apache-2.0 License
- **websockets** — BSD-3-Clause License
- **uv** — Apache-2.0 / MIT dual license
- **ego-browser (Ego Lite)** — Optional external browser automation app (Windows & macOS, installed separately by user from https://lite.ego.app/download; Linux uses local Chrome DevTools Protocol)
