"""主窗口 ViewModel."""

from PySide6.QtCore import Property, Qt, Signal, Slot

from src.i18n import off_locale_changed, on_locale_changed, t
from src.ui.gui.models.base_model import BaseModel


class MainModel(BaseModel):
    """主窗口数据模型."""

    # 信号
    ttsTextChanged = Signal()
    mediaLineChanged = Signal()
    emotionUrlChanged = Signal()
    emotionNameChanged = Signal()
    deviceStateChanged = Signal()
    avatarModeChanged = Signal()
    avatarUrlChanged = Signal()
    floatingModeChanged = Signal()
    transparentModeChanged = Signal()
    compactModeChanged = Signal()
    statusTextChanged = Signal()
    connectedChanged = Signal()
    autoModeChanged = Signal()
    modeTextChanged = Signal()
    buttonTextChanged = Signal()
    _localeChangeRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._closed = False
        self._tts_text = ""
        self._media_line = ""
        self._emotion_url = ""
        self._emotion_name = "neutral"
        self._device_state = "idle"
        self._avatar_mode = "anime"
        self._avatar_url = ""
        self._floating_mode = True
        self._transparent_mode = True
        self._compact_mode = True
        self._status_text = ""
        self._connected = False
        self._auto_mode = False
        self._mode_text = t("main.mode.manual")
        self._button_text = t("main.button.hold_to_talk")
        self._has_custom_button_text = False
        self._localeChangeRequested.connect(
            self._on_locale_changed_ui, Qt.ConnectionType.QueuedConnection
        )
        on_locale_changed(self._on_locale_changed)

    def _on_locale_changed(self, locale_code: str) -> None:
        if self._closed:
            return
        try:
            self._localeChangeRequested.emit(locale_code)
        except RuntimeError:
            pass

    @Slot(str)
    def _on_locale_changed_ui(self, _locale_code: str) -> None:
        if self._closed:
            return
        new_mode = t("main.mode.auto" if self._auto_mode else "main.mode.manual")
        if self._mode_text != new_mode:
            self._mode_text = new_mode
            self.modeTextChanged.emit()
        if not self._has_custom_button_text:
            new_btn = t(
                "main.button.start_chat"
                if self._auto_mode
                else "main.button.hold_to_talk"
            )
            if self._button_text != new_btn:
                self._button_text = new_btn
                self.buttonTextChanged.emit()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            off_locale_changed(self._on_locale_changed)

    # ========== Properties ==========

    @Property(str, notify=ttsTextChanged)
    def ttsText(self) -> str:
        # 历史属性名还是 ttsText，实际是对话内容
        return self._tts_text

    @Property(str, notify=mediaLineChanged)
    def mediaLine(self) -> str:
        return self._media_line

    @Property(str, notify=emotionUrlChanged)
    def emotionUrl(self) -> str:
        return self._emotion_url

    @Property(str, notify=emotionNameChanged)
    def emotionName(self) -> str:
        return self._emotion_name

    @Property(str, notify=deviceStateChanged)
    def deviceState(self) -> str:
        return self._device_state

    @Property(str, notify=avatarModeChanged)
    def avatarMode(self) -> str:
        return self._avatar_mode

    @Property(str, notify=avatarUrlChanged)
    def avatarUrl(self) -> str:
        return self._avatar_url

    @Property(bool, notify=floatingModeChanged)
    def floatingMode(self) -> bool:
        return self._floating_mode

    @Property(bool, notify=transparentModeChanged)
    def transparentMode(self) -> bool:
        return self._transparent_mode

    @Property(bool, notify=compactModeChanged)
    def compactMode(self) -> bool:
        return self._compact_mode

    @Property(str, notify=statusTextChanged)
    def statusText(self) -> str:
        return self._status_text

    @Property(bool, notify=connectedChanged)
    def connected(self) -> bool:
        return self._connected

    @Property(bool, notify=autoModeChanged)
    def autoMode(self) -> bool:
        return self._auto_mode

    @Property(str, notify=modeTextChanged)
    def modeText(self) -> str:
        return self._mode_text

    @Property(str, notify=buttonTextChanged)
    def buttonText(self) -> str:
        return self._button_text

    # ========== Setters ==========

    def set_chat_text(self, text: str):
        if self._tts_text != text:
            self._tts_text = text
            self.ttsTextChanged.emit()

    def set_media_line(self, text: str):
        if self._media_line != text:
            self._media_line = text
            self.mediaLineChanged.emit()

    def set_emotion_url(self, url: str):
        if self._emotion_url != url:
            self._emotion_url = url
            self.emotionUrlChanged.emit()

    def set_emotion_name(self, emotion: str):
        normalized = (emotion or "neutral").strip().lower()
        if self._emotion_name != normalized:
            self._emotion_name = normalized
            self.emotionNameChanged.emit()

    def set_device_state(self, state: str):
        normalized = (state or "idle").strip().lower()
        if self._device_state != normalized:
            self._device_state = normalized
            self.deviceStateChanged.emit()

    def set_avatar_mode(self, mode: str):
        normalized = "emoji" if mode == "emoji" else "anime"
        if self._avatar_mode != normalized:
            self._avatar_mode = normalized
            self.avatarModeChanged.emit()

    def set_avatar_url(self, url: str):
        if self._avatar_url != url:
            self._avatar_url = url
            self.avatarUrlChanged.emit()

    def set_floating_mode(self, enabled: bool):
        flag = bool(enabled)
        if self._floating_mode != flag:
            self._floating_mode = flag
            self.floatingModeChanged.emit()

    @Slot()
    def toggleAvatarMode(self):
        self.set_avatar_mode("emoji" if self._avatar_mode == "anime" else "anime")

    @Slot()
    def toggleFloatingMode(self):
        self.set_floating_mode(not self._floating_mode)

    def set_transparent_mode(self, enabled: bool):
        flag = bool(enabled)
        if self._transparent_mode != flag:
            self._transparent_mode = flag
            self.transparentModeChanged.emit()

    @Slot()
    def toggleTransparentMode(self):
        self.set_transparent_mode(not self._transparent_mode)

    def set_compact_mode(self, enabled: bool):
        flag = bool(enabled)
        if self._compact_mode != flag:
            self._compact_mode = flag
            self.compactModeChanged.emit()

    @Slot()
    def toggleCompactMode(self):
        self.set_compact_mode(not self._compact_mode)

    def set_status(self, status: str, connected: bool):
        status_changed = self._status_text != status
        connected_changed = self._connected != connected

        if status_changed:
            self._status_text = status
            self.statusTextChanged.emit()

        if connected_changed:
            self._connected = connected
            self.connectedChanged.emit()

    def set_auto_mode(self, auto: bool):
        # 默认按钮文案；对话进行中会再被 Session 改成「停止对话」
        if self._auto_mode != auto:
            self._auto_mode = auto
            self._has_custom_button_text = False
            self._mode_text = t("main.mode.auto" if auto else "main.mode.manual")
            self._button_text = t(
                "main.button.start_chat" if auto else "main.button.hold_to_talk"
            )
            self.autoModeChanged.emit()
            self.modeTextChanged.emit()
            self.buttonTextChanged.emit()

    def set_button_text(self, text: str):
        self._has_custom_button_text = True
        if self._button_text != text:
            self._button_text = text
            self.buttonTextChanged.emit()
