"""Universal desktop window, UI automation, keyboard/mouse, and file-open MCP tools."""

from .register import register_desktop_tools
from .service import DesktopControlService

__all__ = ["DesktopControlService", "register_desktop_tools"]
