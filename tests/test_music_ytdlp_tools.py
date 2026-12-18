"""Unit tests for built-in yt-dlp YouTube & Spotify music MCP tools."""

import json
from unittest.mock import AsyncMock

import pytest

from src.mcp.mcp_server import McpServer
from src.mcp.tool_catalog import discover_builtin_catalog_rows
from src.mcp.tools.music.register import register_music_tools
from src.mcp.tools.music.service import ResolvedTrack, YtDlpMusicService


def _text(reply: str) -> dict:
    return json.loads(json.loads(reply)["content"][0]["text"])


def _fake_track(title: str = "Luis Fonsi - Despacito", source: str = "youtube") -> ResolvedTrack:
    return ResolvedTrack(
        title=title,
        artist="Luis Fonsi",
        duration=281.0,
        duration_text="04:41",
        stream_url="https://example.com/audio.webm",
        webpage_url="https://www.youtube.com/watch?v=kJQP7kiw5Fk",
        source=source,
        quality="48kHz opus 131kbps",
        headers={"User-Agent": "Mozilla/5.0"},
    )


def _make_player() -> AsyncMock:
    player = AsyncMock()
    player.play_url = AsyncMock(
        return_value={"status": "success", "duration": "04:41"}
    )
    player.pause = AsyncMock(return_value={"status": "success", "message": "paused"})
    player.resume = AsyncMock(return_value={"status": "success", "message": "resumed"})
    player.stop = AsyncMock(return_value={"status": "success", "message": "stopped"})
    player.get_status = AsyncMock(return_value={"status": "idle", "is_playing": False})
    return player


@pytest.mark.asyncio
async def test_play_requires_confirmation_then_confirm_plays(monkeypatch):
    player = _make_player()
    tools: dict[str, object] = {}
    service = YtDlpMusicService(player=player)
    monkeypatch.setattr(
        service, "resolve", AsyncMock(return_value=_fake_track())
    )
    register_music_tools(lambda t: tools.__setitem__(t.name, t), player=player, service=service)

    res = _text(await tools["music.play"].call({"query": "Despacito"}))
    assert res["status"] == "confirmation_required"
    assert res["needs_confirmation"] is True
    assert "Despacito" in res["confirmation_question"]
    player.play_url.assert_not_awaited()

    res2 = _text(await tools["music.confirm"].call({}))
    assert res2["status"] == "playing"
    assert res2["quality"] == "48kHz opus 131kbps"
    player.play_url.assert_awaited_once_with(
        "https://example.com/audio.webm",
        title="Luis Fonsi - Despacito",
        headers={"User-Agent": "Mozilla/5.0"},
        owner_id="builtin:music",
        duration=281.0,
    )
    assert service.pending_track is None


@pytest.mark.asyncio
async def test_play_confirmation_can_be_cancelled(monkeypatch):
    player = _make_player()
    tools: dict[str, object] = {}
    service = YtDlpMusicService(player=player)
    monkeypatch.setattr(
        service, "resolve", AsyncMock(return_value=_fake_track())
    )
    register_music_tools(lambda t: tools.__setitem__(t.name, t), player=player, service=service)

    res = _text(await tools["music.play"].call({"query": "Despacito"}))
    assert res["status"] == "confirmation_required"

    cancelled = _text(await tools["music.cancel"].call({}))
    assert cancelled["status"] == "cancelled"
    assert service.pending_track is None
    player.play_url.assert_not_awaited()

    after_cancel = _text(await tools["music.confirm"].call({}))
    assert after_cancel["status"] == "error"


@pytest.mark.asyncio
async def test_direct_play_skips_confirmation_and_streams_without_disk_download(monkeypatch):
    player = _make_player()
    tools: dict[str, object] = {}
    service = YtDlpMusicService(player=player)
    track = ResolvedTrack(
        title="Luis Fonsi - Despacito",
        artist="Luis Fonsi",
        duration=281.0,
        duration_text="04:41",
        stream_url="https://rr1---sn.googlevideo.com/videoplayback?itag=251",
        webpage_url="https://www.youtube.com/watch?v=kJQP7kiw5Fk",
        source="youtube",
        quality="48kHz opus 131kbps",
        headers={},
    )
    monkeypatch.setattr(service, "resolve", AsyncMock(return_value=track))
    register_music_tools(lambda t: tools.__setitem__(t.name, t), player=player, service=service)

    res = _text(
        await tools["music.play"].call({"query": "Despacito", "direct_play": True})
    )
    assert res["status"] == "playing"
    player.play_url.assert_awaited_once_with(
        "https://rr1---sn.googlevideo.com/videoplayback?itag=251",
        title="Luis Fonsi - Despacito",
        headers=None,
        owner_id="builtin:music",
        duration=281.0,
    )
    assert service.pending_track is None


def test_extract_ytdlp_uses_download_false_and_strips_googlevideo_headers(monkeypatch):
    import sys
    from types import SimpleNamespace
    from src.mcp.tools.music import service as music_mod

    captured_opts: list[dict] = []
    captured_download: list[bool] = []

    class _FakeYDL:
        def __init__(self, opts):
            captured_opts.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, _target, download=False):
            captured_download.append(download)
            return {
                "title": "Test Song",
                "artist": "Artist",
                "duration": 200,
                "url": "https://rr2---sn.googlevideo.com/videoplayback?itag=251",
                "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "asr": 48000,
                "acodec": "opus",
                "abr": 130,
                "http_headers": {
                    "User-Agent": "Mozilla/5.0",
                    "Sec-Fetch-Mode": "navigate",
                    "Accept": "text/html",
                },
            }

    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=_FakeYDL))
    track = music_mod._extract_ytdlp_sync("ytsearch1:Test Song", resolved_source="youtube")
    assert captured_download == [False]
    assert "abr<=160" in captured_opts[0]["format"]
    assert "vcodec=none" in captured_opts[0]["format"]
    assert track.headers == {}
    assert track.quality == "48kHz opus 130kbps"


@pytest.mark.asyncio
async def test_spotify_url_resolves_via_oembed_and_ytdlp(monkeypatch):
    from src.mcp.tools.music import service as music_mod

    monkeypatch.setattr(
        music_mod,
        "_extract_spotify_query",
        lambda url: "Luis Fonsi - Despacito",
    )
    captured: list[tuple[str, str]] = []

    def fake_extract(target: str, *, resolved_source: str) -> ResolvedTrack:
        captured.append((target, resolved_source))
        return _fake_track(source=resolved_source)

    monkeypatch.setattr(music_mod, "_extract_ytdlp_sync", fake_extract)
    svc = YtDlpMusicService(player=_make_player())
    track = await svc.resolve("https://open.spotify.com/track/6habFhsOp2NvshLv26DqMb")
    assert track.source == "spotify"
    assert captured == [("ytsearch1:Luis Fonsi - Despacito audio", "spotify")]


def test_music_tools_discovered_and_registered_on_mcp_server():
    discover_builtin_catalog_rows.cache_clear()
    rows = {r["name"] for r in discover_builtin_catalog_rows()}
    assert {
        "music.play",
        "music.confirm",
        "music.cancel",
        "music.stop",
        "music.pause",
        "music.resume",
        "music.get_status",
    } <= rows

    server = McpServer()
    server.set_media_player(_make_player())
    server.register_builtin_tools()
    names = {t.name for t in server.tools}
    assert "music.play" in names
    assert "music.confirm" in names
    assert "music.cancel" in names
