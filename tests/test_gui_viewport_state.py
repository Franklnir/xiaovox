"""GUI writes retain model signals and QML context after removing thin routing."""

from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtCore")

from src.constants.constants import DeviceState
from src.core.event_bus import EventBus
from src.core.task_manager import TaskManager
from src.plugins.ui_presenter import UiPresenter
from src.ui.gui import manager as gui_manager
from src.ui.gui.manager import GuiViewManager
from src.ui.gui.qml_host import QmlAppHost
from src.ui.gui.services import AvatarService, EmotionService
from src.ui.gui.settings_controller import SettingsController
from src.utils.config_manager import ConfigManager


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("platform", "activate_on_start"), [("win32", True), ("darwin", False)]
)
async def test_gui_viewport_keeps_qml_models_and_signal_updates(
    monkeypatch, platform, activate_on_start
):
    contexts = []
    activation_requests = []
    monkeypatch.setattr(gui_manager, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(QmlAppHost, "create_engine", lambda self: None)
    monkeypatch.setattr(
        QmlAppHost, "inject_context", lambda self, data: contexts.append(data)
    )
    monkeypatch.setattr(QmlAppHost, "load_main", lambda self: None)
    monkeypatch.setattr(
        QmlAppHost,
        "show_root",
        lambda self, *, activate: activation_requests.append(activate),
    )
    monkeypatch.setattr(GuiViewManager, "_setup_tray", lambda self: None)
    monkeypatch.setattr(SettingsController, "ensure_model", lambda self: None)
    monkeypatch.setattr(
        EmotionService, "get_emotion_url", lambda self, emotion: f"test://{emotion}"
    )
    tasks = TaskManager()
    tasks.initialize()
    view = GuiViewManager(EventBus(), tasks, ConfigManager.from_dict())
    model = view.main_model
    seen = []
    model.ttsTextChanged.connect(lambda: seen.append(("chat", model.ttsText)))
    model.mediaLineChanged.connect(lambda: seen.append(("media", model.mediaLine)))
    model.emotionUrlChanged.connect(lambda: seen.append(("emotion", model.emotionUrl)))
    model.connectedChanged.connect(lambda: seen.append(("connected", model.connected)))
    model.autoModeChanged.connect(lambda: seen.append(("auto", model.autoMode)))
    model.buttonTextChanged.connect(lambda: seen.append(("button", model.buttonText)))
    try:
        await view.start()
        assert activation_requests == [activate_on_start]
        assert contexts[0]["mainModel"] is model
        assert contexts[0]["settingsModel"] is None
        assert isinstance(contexts[0]["emotionService"], EmotionService)
        assert model.emotionUrl == "test://neutral"
        assert view.is_running
        view.set_chat_text("hello")
        view.set_media_line("lyrics")
        view.set_emotion("happy")
        view.set_status("connected", True)
        view.set_auto_mode(True)
        view.set_button_text("stop")
        assert model.ttsText == "hello" and model.mediaLine == "lyrics"
        assert model.emotionUrl == "test://happy"
        assert model.statusText == "connected" and model.connected
        assert model.autoMode and model.buttonText == "stop"
        assert ("chat", "hello") in seen
        assert ("media", "lyrics") in seen
        assert ("emotion", "test://happy") in seen
        assert ("connected", True) in seen
        assert ("auto", True) in seen
        assert ("button", "stop") in seen
    finally:
        await view.close()
        await tasks.cancel_all()
    assert not view.is_running


@pytest.mark.asyncio
async def test_gui_viewport_updates_anime_avatar_emotion_and_device_state(monkeypatch):
    monkeypatch.setattr(QmlAppHost, "create_engine", lambda self: None)
    monkeypatch.setattr(QmlAppHost, "inject_context", lambda self, data: None)
    monkeypatch.setattr(QmlAppHost, "load_main", lambda self: None)
    monkeypatch.setattr(QmlAppHost, "show_root", lambda self, *, activate: None)
    monkeypatch.setattr(GuiViewManager, "_setup_tray", lambda self: None)
    monkeypatch.setattr(SettingsController, "ensure_model", lambda self: None)

    tasks = TaskManager()
    tasks.initialize()
    view = GuiViewManager(EventBus(), tasks, ConfigManager.from_dict())
    presenter = UiPresenter(view)
    model = view.main_model

    try:
        await view.start()
        assert model.avatarMode == "anime"
        assert model.avatarUrl.endswith("assets/avatar/index.html")
        assert isinstance(AvatarService().get_avatar_url(), str)

        presenter.show_device_state(DeviceState.SPEAKING)
        assert model.deviceState == "speaking"
        assert model.emotionName == "neutral"

        presenter.show_protocol_message({"type": "llm", "emotion": "Happy"})
        assert model.emotionName == "happy"

        model.toggleAvatarMode()
        assert model.avatarMode == "emoji"
        assert model.transparentMode is True
        assert model.compactMode is True
        assert model.floatingMode is True
        model.toggleTransparentMode()
        assert model.transparentMode is False
        model.toggleCompactMode()
        assert model.compactMode is False
        model.toggleFloatingMode()
        assert model.floatingMode is False
    finally:
        await view.close()
        await tasks.cancel_all()
