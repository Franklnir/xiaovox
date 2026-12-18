"""GPIO 按键界面（状态打日志）."""

import asyncio
from typing import TYPE_CHECKING, Optional

from src.core.event_bus import EventBus, Events
from src.logging import get_logger
from src.ui.shared.event_emitter import safe_emit

from .input import GPIOInput

if TYPE_CHECKING:
    from src.core.task_manager import TaskManager

logger = get_logger()


class GpioViewManager:
    """GPIO 界面（ViewPort：与 GUI/TUI 同一套 set_*）."""

    def __init__(
        self,
        event_bus: EventBus,
        task_manager: Optional["TaskManager"] = None,
    ):
        self._event_bus = event_bus
        self._task_manager = task_manager
        self._gpio_input = GPIOInput()
        self._running = False
        self._loop: asyncio.AbstractEventLoop | None = None

        # 状态
        self._auto_mode = False

    async def start(self, mode: str = "gpio"):
        """启动 GPIO 视图.

        Args:
            mode: 运行模式（GPIO 模式下忽略此参数）
        """
        logger.info("GpioViewManager: Starting GPIO interface...")
        self._running = True
        self._loop = asyncio.get_running_loop()

        # 设置 GPIO 按键回调
        if self._gpio_input.available:
            self._gpio_input.setup(
                on_key1_pressed=self._on_key1,
                on_key2_pressed=self._on_key2,
                on_key3_pressed=self._on_key3,
                on_key4_pressed=self._on_key4,
            )
            logger.info("GPIO buttons ready")
            logger.info("KEY1: Start/stop conversation")
            logger.info("KEY2: Abort speech")
            logger.info("KEY3: Switch mode")
            logger.info("KEY4: Quit application")
        else:
            logger.warning("GPIO unavailable; button input disabled")

        # Keep running (event-driven)
        try:
            while self._running:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            logger.info("GpioViewManager: Task cancelled")

    async def close(self):
        """Close GPIO view."""
        logger.info("GpioViewManager: Closing...")
        self._running = False
        self._gpio_input.close()
        logger.info("GpioViewManager: Closed")

    # ========== Button Callbacks ==========

    def _on_key1(self):
        """KEY1: Start/stop conversation."""
        if self._auto_mode:
            self._safe_emit(Events.UI_AUTO_START)
            logger.info("[KEY1] Auto mode: toggle start/stop conversation")
        else:
            self._safe_emit(Events.UI_MANUAL_TOGGLE)
            logger.info("[KEY1] Manual mode: toggle recording")

    def _on_key2(self):
        """KEY2: Abort."""
        self._safe_emit(Events.UI_ABORT_REQUEST)
        logger.info("[KEY2] Abort speech")

    def _on_key3(self):
        """KEY3: Toggle auto/manual."""
        self._safe_emit(Events.UI_AUTO_TOGGLE)
        logger.info("[KEY3] Request to switch conversation mode")

    def _on_key4(self):
        """KEY4: Quit application."""
        self._safe_emit(Events.UI_QUIT_REQUEST)
        logger.info("[KEY4] Quit application")

    def _safe_emit(self, event: str, data=None):
        safe_emit(
            self._event_bus,
            event,
            data,
            task_manager=self._task_manager,
            loop=self._loop,
            source=type(self).__name__,
        )

    # ========== 公共 API ==========

    @property
    def is_running(self) -> bool:
        """是否正在运行."""
        return self._running

    def set_status(self, status: str, connected: bool = True):
        """设置状态."""
        logger.info(f"[状态] {status}")

    def set_chat_text(self, text: str):
        logger.info(f"[对话] {text}")

    def set_media_line(self, text: str):
        logger.info(f"[媒体] {text}")

    def set_emotion(self, emotion: str):
        logger.debug(f"[表情] {emotion}")

    def set_auto_mode(self, auto_mode: bool):
        # KEY1 分支会看这个
        self._auto_mode = auto_mode
        mode_text = "自动" if auto_mode else "手动"
        logger.info(f"[模式] {mode_text}")

    def set_button_text(self, text: str):
        logger.debug(f"GPIO set_button_text: {text}")
