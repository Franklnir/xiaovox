"""MCP tool registration for yt-dlp YouTube & Spotify music playback."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from src.logging import get_logger
from src.mcp.tooling import McpTool, Property, PropertyList, PropertyType

from .service import YtDlpMusicService

if TYPE_CHECKING:
    from src.media.media_player import MediaPlayer

logger = get_logger()


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def register_music_tools(
    add_tool: Callable[[McpTool], None],
    player: MediaPlayer | None = None,
    service: YtDlpMusicService | None = None,
) -> YtDlpMusicService:
    """Register YouTube/Spotify yt-dlp playback & confirmation MCP tools."""
    music = service if service is not None else YtDlpMusicService(player=player)
    if player is not None and music._player is not player:
        music.set_player(player)

    async def _play(args: dict[str, Any]) -> str:
        query = str(args.get("query") or "").strip()
        source = str(args.get("source") or "auto").strip()
        direct_play = bool(args.get("direct_play", False))
        try:
            return _dump(
                await music.request_play(
                    query,
                    source=source,
                    direct_play=direct_play,
                )
            )
        except Exception as exc:
            logger.error("music.play gagal: %s", exc, exc_info=True)
            return _dump({"status": "error", "message": str(exc)})

    async def _confirm(_args: dict[str, Any]) -> str:
        try:
            return _dump(await music.confirm_play())
        except Exception as exc:
            logger.error("music.confirm gagal: %s", exc, exc_info=True)
            return _dump({"status": "error", "message": str(exc)})

    async def _cancel(_args: dict[str, Any]) -> str:
        return _dump(await music.cancel_play())

    async def _stop(_args: dict[str, Any]) -> str:
        return _dump(await music.stop())

    async def _pause(_args: dict[str, Any]) -> str:
        return _dump(await music.pause())

    async def _resume(_args: dict[str, Any]) -> str:
        return _dump(await music.resume())

    async def _status(_args: dict[str, Any]) -> str:
        return _dump(await music.get_status())

    tools = [
        McpTool(
            "music.play",
            "Play or prepare HD music/audio from YouTube or Spotify via yt-dlp. "
            "Set direct_play=false (DEFAULT) whenever the user did NOT explicitly say "
            "'langsung putar'/'putarkan langsung'/'play directly'/'without confirmation', "
            "then ask the user for confirmation ('Kamu yakin ingin mendengar lagu <title>?') "
            "before calling music.confirm or music.cancel. "
            "Set direct_play=true ONLY when user explicitly says 'langsung putar' or 'play immediately'.",
            PropertyList(
                [
                    Property("query", PropertyType.STRING),
                    Property("source", PropertyType.STRING, default_value="auto"),
                    Property("direct_play", PropertyType.BOOLEAN, default_value=False),
                ]
            ),
            _play,
        ),
        McpTool(
            "music.confirm",
            "Confirm and start playing the pending YouTube/Spotify track after user says yes ('iya'/'ya'/'lanjut'/'ok').",
            PropertyList(),
            _confirm,
        ),
        McpTool(
            "music.cancel",
            "Cancel the pending music playback request after user says cancel ('batal'/'tidak'/'cancel').",
            PropertyList(),
            _cancel,
        ),
        McpTool(
            "music.stop",
            "Stop currently playing YouTube/Spotify music.",
            PropertyList(),
            _stop,
        ),
        McpTool(
            "music.pause",
            "Pause currently playing YouTube/Spotify music.",
            PropertyList(),
            _pause,
        ),
        McpTool(
            "music.resume",
            "Resume paused YouTube/Spotify music.",
            PropertyList(),
            _resume,
        ),
        McpTool(
            "music.get_status",
            "Get current music playback status or pending confirmation track.",
            PropertyList(),
            _status,
        ),
    ]

    for tool in tools:
        add_tool(tool)
    logger.info("已注册 %d 个 yt-dlp 音乐 MCP 工具 (music.*)", len(tools))
    return music
