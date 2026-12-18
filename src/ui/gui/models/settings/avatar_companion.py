"""Avatar & Dots companion settings and CC0 3D model gallery mixin."""

from __future__ import annotations

import json
import urllib.request
import webbrowser
from pathlib import Path

from PySide6.QtCore import Slot

from src.logging import get_logger
from src.utils.resource_finder import get_assets_dir

logger = get_logger()

_CURATED_CC0_MODELS: list[dict[str, str]] = [
    {
        "id": "robot_expressive",
        "name": "Expressive Bot (Animated 3D Robot)",
        "category": "Robot · 3D GLB",
        "license": "CC0 1.0 (Three.js / Tomas Laulhe)",
        "filename": "RobotExpressive.glb",
        "url": "https://raw.githubusercontent.com/mrdoob/three.js/dev/examples/models/gltf/RobotExpressive/RobotExpressive.glb",
    },
    {
        "id": "cute_robot",
        "name": "Nova (Cute Teal-White 3D Robot)",
        "category": "Robot · 3D GLB",
        "license": "CC0 1.0 (Mint Free 3D Models)",
        "filename": "CuteRobot.glb",
        "url": "https://mint.gg/free-3d-models/download/cute-robot-character.glb",
    },
    {
        "id": "cute_companion",
        "name": "Buddy (Cute Companion 3D Robot)",
        "category": "Robot · 3D GLB",
        "license": "CC0 1.0 (Mint Free 3D Models)",
        "filename": "CuteCompanion.glb",
        "url": "https://mint.gg/free-3d-models/download/cute-companion-robot.glb",
    },
    {
        "id": "chibi_robot",
        "name": "Chibi (Mini Cute 3D Robot)",
        "category": "Robot · 3D GLB",
        "license": "CC0 1.0 (Mint Free 3D Models)",
        "filename": "ChibiRobot.glb",
        "url": "https://mint.gg/free-3d-models/download/chibi-robot-character.glb",
    },
    {
        "id": "cartoon_blue_robot",
        "name": "Bloo (Glossy Blue 3D Robot)",
        "category": "Robot · 3D GLB",
        "license": "CC0 1.0 (Mint Free 3D Models)",
        "filename": "CartoonBlueRobot.glb",
        "url": "https://mint.gg/free-3d-models/download/cartoon-blue-robot.glb",
    },
    {
        "id": "cartoon_yellow_robot",
        "name": "Sunny (Glossy Yellow 3D Robot)",
        "category": "Robot · 3D GLB",
        "license": "CC0 1.0 (Mint Free 3D Models)",
        "filename": "CartoonYellowRobot.glb",
        "url": "https://mint.gg/free-3d-models/download/cartoon-yellow-robot.glb",
    },
]

_OSA_R1_URL = (
    "https://raw.githubusercontent.com/ToxSam/open-source-avatars/main/data/avatars/100avatars-r1.json"
)


class SettingsAvatarCompanionMixin:
    """Provides CC0 3D avatar catalog download and local model selection for SettingsModel."""

    def _init_avatar_companion_state(self) -> None:
        self._cc0_gallery: list[dict[str, object]] = self._annotate_gallery(_CURATED_CC0_MODELS)
        self._cc0_gallery_loading: bool = False
        self._cc0_downloading_file: str = ""
        self._cc0_download_status: str = ""
        self._cc0_download_ok: bool = True

    def _annotate_gallery(self, items: list[dict[str, object]]) -> list[dict[str, object]]:
        models_dir = self._models_dir()
        downloading = getattr(self, "_cc0_downloading_file", "")
        annotated: list[dict[str, object]] = []
        for item in items:
            entry = dict(item)
            fname = Path(str(entry.get("filename") or "")).name
            entry["installed"] = bool(fname and (models_dir / fname).is_file())
            entry["downloading"] = bool(fname and fname == downloading)
            annotated.append(entry)
        return annotated

    def _get_avatarGalleryJson(self) -> str:
        return json.dumps(self._annotate_gallery(self._cc0_gallery), ensure_ascii=False)

    def _get_avatarGalleryLoading(self) -> bool:
        return self._cc0_gallery_loading

    def _get_avatarDownloadStatus(self) -> str:
        return getattr(self, "_cc0_download_status", "")

    def _get_avatarDownloadOk(self) -> bool:
        return getattr(self, "_cc0_download_ok", True)

    def _models_dir(self) -> Path:
        path = get_assets_dir() / "avatar" / "models"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @Slot()
    def fetchCc0AvatarGallery(self) -> None:
        """Fetch additional verified CC0 VRM avatars from ToxSam/open-source-avatars (100Avatars R1)."""
        if self._cc0_gallery_loading:
            return
        self._cc0_gallery_loading = True
        self.avatarGalleryChanged.emit()

        def _worker():
            items = list(_CURATED_CC0_MODELS)
            try:
                req = urllib.request.Request(
                    _OSA_R1_URL,
                    headers={"User-Agent": "XiaoVox-AvatarGallery/1.0"},
                )
                with urllib.request.urlopen(req, timeout=12) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                if isinstance(raw, list):
                    for entry in raw[:24]:
                        if not isinstance(entry, dict):
                            continue
                        vrm_url = str(entry.get("model_file_url") or "").strip()
                        name = str(entry.get("name") or "").strip()
                        if not vrm_url or not name:
                            continue
                        safe_file = "".join(c if c.isalnum() or c in "-_" else "_" for c in name) + ".vrm"
                        items.append(
                            {
                                "id": safe_file,
                                "name": f"{name} (3D VRM)",
                                "category": "100Avatars R1 · 3D VRM",
                                "license": "CC0 1.0 (Open Source Avatars)",
                                "filename": safe_file,
                                "url": vrm_url,
                            }
                        )
            except Exception as exc:
                logger.warning("Could not fetch remote CC0 avatar catalog: %s", exc)

            def _apply():
                self._cc0_gallery = items
                self._cc0_gallery_loading = False
                self.avatarGalleryChanged.emit()
                self.statusMessage.emit(f"Loaded {len(items)} free CC0 3D avatars")

            self._schedule_ui(_apply)

        self._run_worker(
            _worker,
            name="settings:cc0_gallery",
            clear_flags=lambda: (
                setattr(self, "_cc0_gallery_loading", False),
                self.avatarGalleryChanged.emit(),
            ),
        )

    @Slot(str, str)
    def downloadCc0Model(self, url: str, filename: str) -> None:
        """Download a CC0 3D model (.vrm / .glb) into assets/avatar/models and select it."""
        clean_url = (url or "").strip()
        clean_name = Path(filename or "model.vrm").name
        if not clean_url:
            return
        dest = self._models_dir() / clean_name

        # If already installed locally, select it immediately without re-downloading.
        if dest.is_file() and dest.stat().st_size > 1024:
            from PySide6.QtCore import QUrl

            file_url = QUrl.fromLocalFile(str(dest)).toString()
            self._set_value("AVATAR_OPTIONS.CUSTOM_MODEL_URL", file_url)
            self._set_value("AVATAR_OPTIONS.PRESET", "custom")
            self._cc0_download_ok = True
            self._cc0_download_status = f"Installed & selected: {clean_name} — click Save to apply."
            self.avatarGalleryChanged.emit()
            self.statusMessage.emit(self._cc0_download_status)
            return

        self._cc0_downloading_file = clean_name
        self._cc0_download_ok = True
        self._cc0_download_status = f"Downloading {clean_name}..."
        self.avatarGalleryChanged.emit()
        self.statusMessage.emit(self._cc0_download_status)

        def _worker():
            try:
                req = urllib.request.Request(
                    clean_url,
                    headers={"User-Agent": "XiaoVox-AvatarDownloader/1.0"},
                )
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = resp.read()
                if not data or len(data) < 1024:
                    raise ValueError("Downloaded file is empty or too small")
                dest.write_bytes(data)
                size_mb = len(data) / (1024 * 1024)

                def _done():
                    from PySide6.QtCore import QUrl

                    file_url = QUrl.fromLocalFile(str(dest)).toString()
                    self._cc0_downloading_file = ""
                    self._cc0_download_ok = True
                    self._cc0_download_status = (
                        f"Installed {clean_name} ({size_mb:.2f} MB) — click Save to apply."
                    )
                    self._set_value("AVATAR_OPTIONS.CUSTOM_MODEL_URL", file_url)
                    self._set_value("AVATAR_OPTIONS.PRESET", "custom")
                    self.avatarGalleryChanged.emit()
                    self.statusMessage.emit(self._cc0_download_status)

                self._schedule_ui(_done)
            except Exception as exc:
                err_msg = str(exc)

                def _fail():
                    self._cc0_downloading_file = ""
                    self._cc0_download_ok = False
                    self._cc0_download_status = f"Download failed ({clean_name}): {err_msg}"
                    self.avatarGalleryChanged.emit()
                    self.statusMessage.emit(self._cc0_download_status)

                self._schedule_ui(_fail)

        self._run_worker(_worker, name="settings:download_cc0")

    @Slot()
    def browseLocalAvatarModel(self) -> None:
        """Open file picker for local .vrm, .glb, or Live2D .model3.json files."""
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtWidgets import QApplication, QFileDialog

            parent = QApplication.activeWindow()
            selected, _ = QFileDialog.getOpenFileName(
                parent,
                "Select 3D / 2D Avatar Model",
                str(self._models_dir()),
                "Avatar Models (*.vrm *.glb *.model3.json);;VRM (*.vrm);;GLB (*.glb);;Live2D (*.model3.json)",
            )
            if selected:
                self._set_value("AVATAR_OPTIONS.CUSTOM_MODEL_URL", QUrl.fromLocalFile(selected).toString())
                self.statusMessage.emit(f"Selected model: {Path(selected).name}")
        except Exception as exc:
            logger.warning("Failed to browse avatar model: %s", exc)

    @Slot()
    def clearCustomAvatarModel(self) -> None:
        """Clear custom model URL to use the selected built-in character or Dots preset."""
        self._set_value("AVATAR_OPTIONS.CUSTOM_MODEL_URL", "")
        self.statusMessage.emit("Cleared custom model; using built-in preset")

    @Slot()
    def openAvatarGalleryWebsite(self) -> None:
        """Open opensourceavatars.com in the system browser for browsing 4,260+ CC0 VRM models."""
        try:
            webbrowser.open("https://www.opensourceavatars.com/")
        except Exception:
            pass
