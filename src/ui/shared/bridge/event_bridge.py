"""EventBus 桥接器 - Python 信号与 QML 信号双向转换."""

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from src.core.event_bus import EventBus, Events
from src.logging import get_logger

logger = get_logger()


class EventBridge(QObject):
    """EventBus 与 QML 的双向桥接.

    QML → Python: QML 调用 slot，slot 内部 emit EventBus 事件
    Python → QML: EventBus 事件触发 Python Signal，QML 连接该 Signal

    设备激活由独立 GuiActivation 窗口处理，主界面桥接不再承载激活信号。
    """

    # ========== Python → QML 信号 ==========

    # 窗口控制
    showSettingsWindow = Signal()  # 控制器完成草稿重载后通知 QML 显示
    openSettingsRequested = Signal()  # QML 请求，和显示信号分开避免递归

    # ========== 构造 ==========

    def __init__(self, event_bus: EventBus, task_manager=None, parent: QObject | None = None):
        super().__init__(parent)
        self._event_bus = event_bus
        self._task_manager = task_manager

    def _emit_event(self, event: str, data=None):
        """安全地发射 EventBus 事件，在 Qt 主线程中调度到 asyncio loop."""
        if self._task_manager is None:
            logger.error("EventBridge: TaskManager not injected; cannot emit event")
            return

        def do_emit():
            try:
                task_name = f"bridge:{event.split('.')[-1]}" if '.' in event else f"bridge:{event}"
                self._task_manager.spawn(self._event_bus.emit(event, data), name=task_name)
            except Exception as e:
                logger.warning(
                    f"EventBridge: Failed to emit event {event}: {e}",
                    exc_info=True,
                )

        # Ensure execution on the Qt event loop
        QTimer.singleShot(0, do_emit)

    # ========== QML -> Python (Slots) ==========

    @Slot()
    def onButtonPress(self):
        """Manual mode button pressed."""
        logger.debug("EventBridge: button pressed")
        self._emit_event(Events.UI_BUTTON_PRESS)

    @Slot()
    def onButtonRelease(self):
        """Manual mode button released."""
        logger.debug("EventBridge: button released")
        self._emit_event(Events.UI_BUTTON_RELEASE)

    @Slot()
    def onManualToggle(self):
        """Manual mode recording toggle."""
        logger.debug("EventBridge: manual recording toggled")
        self._emit_event(Events.UI_MANUAL_TOGGLE)

    @Slot()
    def onAutoToggle(self):
        """Auto mode toggle."""
        logger.debug("EventBridge: auto mode toggled")
        self._emit_event(Events.UI_AUTO_TOGGLE)

    @Slot()
    def onAutoStart(self):
        """Auto mode: start or stop conversation."""
        logger.debug("EventBridge: auto conversation toggled")
        self._emit_event(Events.UI_AUTO_START)

    @Slot()
    def onAbort(self):
        """Abort request."""
        logger.debug("EventBridge: abort requested")
        self._emit_event(Events.UI_ABORT_REQUEST)

    @Slot(str)
    def onSendText(self, text: str):
        """Send text."""
        if text.strip():
            logger.debug(f"EventBridge: sending text: {text[:20]}...")
            from src.ui.shared.events import UISendTextRequest
            self._emit_event(Events.UI_SEND_TEXT, UISendTextRequest(text=text))

    @Slot()
    def onQuitRequest(self):
        """退出请求."""
        logger.info("EventBridge: 退出请求")
        self._emit_event(Events.UI_QUIT_REQUEST)

    @Slot()
    def onOpenSettings(self):
        """请求控制器刷新草稿后打开设置窗口."""
        logger.debug("EventBridge: 请求打开设置窗口")
        self.openSettingsRequested.emit()
