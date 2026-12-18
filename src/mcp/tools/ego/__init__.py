"""MCP tools for Ego Lite (ego-browser) fast, accurate browser automation."""

from .register import register_ego_tools
from .service import EgoBrowserService

__all__ = ["EgoBrowserService", "register_ego_tools"]
