# -*- coding: utf-8 -*-
"""Anime / Live2D / VRM WebEngine avatar resource service."""

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Slot

from src.logging import get_logger
from src.utils.resource_finder import get_assets_dir

logger = get_logger()


class AvatarService(QObject):
    """Locates the bundled WebEngine anime avatar page and optional external models."""

    SUPPORTED_MODEL_EXTENSIONS = (".model3.json", ".vrm", ".glb", ".iki")

    def __init__(self, parent=None):
        super().__init__(parent)
        self._avatar_dir = get_assets_dir() / "avatar"
        self._models_dir = self._avatar_dir / "models"

    def get_avatar_url(self) -> str:
        """Return the file:// URL of assets/avatar/index.html, or empty string if missing."""
        index_file = self._avatar_dir / "index.html"
        if not index_file.exists():
            logger.warning(f"Avatar HTML not found: {index_file}")
            return ""
        return QUrl.fromLocalFile(str(index_file)).toString()

    def get_dots_url(self, style: str = "matrix", theme: str = "emerald") -> str:
        """Return the file:// URL of assets/avatar/dots.html with the selected Dots style & color theme."""
        dots_file = self._avatar_dir / "dots.html"
        if not dots_file.exists():
            return self.get_avatar_url()
        url = QUrl.fromLocalFile(str(dots_file)).toString()
        clean_style = (style or "matrix").strip().lower()
        clean_theme = (theme or "emerald").strip().lower()
        return f"{url}?style={clean_style}&theme={clean_theme}"

    def get_character_url(self, preset: str = "anime_male") -> str:
        """Return the file:// URL of assets/avatar/characters.html for built-in offline companions."""
        char_file = self._avatar_dir / "characters.html"
        if not char_file.exists():
            return self.get_avatar_url()
        url = QUrl.fromLocalFile(str(char_file)).toString()
        clean_preset = (preset or "anime_male").strip().lower()
        return f"{url}?preset={clean_preset}"

    def get_preset_url(
        self,
        preset: str = "model:Rose_Female.vrm",
        dots_theme: str = "emerald",
        custom_model_url: str = "",
    ) -> str:
        """Resolve any avatar preset (model:<file>, custom, anime_female, dots_*) to its file:// URL."""
        from urllib.parse import quote

        raw = (preset or "model:Rose_Female.vrm").strip()
        key = raw.lower()
        base_avatar = self.get_avatar_url()

        if key == "anime_female":
            return base_avatar
        if key == "custom":
            if custom_model_url:
                return f"{base_avatar}?model={quote(custom_model_url, safe='')}"
            return base_avatar
        if key.startswith("model:"):
            filename = raw.split(":", 1)[1].strip()
            model_path = self._models_dir / filename
            if model_path.is_file():
                model_url = QUrl.fromLocalFile(str(model_path)).toString()
                return f"{base_avatar}?model={quote(model_url, safe='')}"
            return base_avatar
        if key.startswith("dots_"):
            return self.get_dots_url(key.split("_", 1)[1], dots_theme)
        if key in ("anime_male", "robot_2d", "cyber_cat"):
            return self.get_character_url(key)
        return base_avatar

    def find_local_models(self) -> list[dict[str, str]]:
        """Discover optional Live2D (.model3.json) or VRM (.vrm) files in assets/avatar/models."""
        if not self._models_dir.is_dir():
            return []
        found: list[dict[str, str]] = []
        for path in sorted(self._models_dir.rglob("*")):
            if not path.is_file():
                continue
            lower_name = path.name.lower()
            if any(lower_name.endswith(ext) for ext in self.SUPPORTED_MODEL_EXTENSIONS):
                if lower_name.endswith(".vrm"):
                    model_type = "vrm"
                elif lower_name.endswith(".glb"):
                    model_type = "glb"
                elif lower_name.endswith(".iki"):
                    model_type = "iki"
                else:
                    model_type = "live2d"
                found.append(
                    {
                        "name": path.stem.replace(".model3", ""),
                        "type": model_type,
                        "url": QUrl.fromLocalFile(str(path)).toString(),
                    }
                )
        return found

    @Slot(result=str)
    def pickModelFileUrl(self) -> str:
        """Open a file picker for custom .model3.json or .vrm models."""
        try:
            from PySide6.QtWidgets import QApplication, QFileDialog

            parent = QApplication.activeWindow()
            selected, _ = QFileDialog.getOpenFileName(
                parent,
                "Select Live2D / VRM Character Model",
                str(self._models_dir if self._models_dir.is_dir() else Path.home()),
                "Anime Models (*.model3.json *.vrm);;Live2D (*.model3.json);;VRM (*.vrm)",
            )
            if selected:
                return QUrl.fromLocalFile(selected).toString()
        except Exception as exc:
            logger.warning(f"Failed to open model picker: {exc}")
        return ""
