"""CLI-Anything MCP integration for controlling desktop & web apps via voice."""

from .register import register_cli_anything_tools
from .service import CliAnythingService

__all__ = ["CliAnythingService", "register_cli_anything_tools"]
