"""YouTube & Spotify lightweight real-time audio streaming and confirmation flow via yt-dlp."""

from __future__ import annotations

import asyncio
import html
import re
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlparse

import requests

from src.logging import get_logger
from src.media.events import format_duration
from src.media.validation import sanitize_headers

logger = get_logger()

_STREAM_YTDLP_FORMAT = (
    "bestaudio[vcodec=none][abr<=160]/"
    "bestaudio[abr<=160][acodec!=none]/"
    "bestaudio[vcodec=none]/"
    "bestaudio[acodec!=none]/"
    "bestaudio/best"
)
_TRACK_CACHE_TTL_SEC = 120.0
_MAX_TRACK_CACHE_ENTRIES = 32

_SPOTIFY_URI_RE = re.compile(r"^spotify:(track|album|playlist):([A-Za-z0-9]+)$", re.I)
_OG_TITLE_RE = re.compile(
    r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
    re.I,
)
_OG_DESC_RE = re.compile(
    r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
    re.I,
)


@dataclass
class ResolvedTrack:
    """Resolved high-quality audio stream ready for MediaPlayer playback."""

    title: str
    artist: str
    duration: float
    duration_text: str
    stream_url: str
    webpage_url: str
    source: str
    quality: str
    headers: dict[str, str] = field(default_factory=dict)


def _is_youtube_url(text: str) -> bool:
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    return parsed.scheme in ("http", "https") and (
        host == "youtu.be"
        or host.endswith(".youtube.com")
        or host == "youtube.com"
        or host.endswith(".youtube-nocookie.com")
    )


def _is_spotify_target(text: str) -> bool:
    if _SPOTIFY_URI_RE.match(text):
        return True
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    return parsed.scheme in ("http", "https") and (
        host == "open.spotify.com" or host.endswith(".spotify.com")
    )


def _normalize_spotify_url(text: str) -> str:
    match = _SPOTIFY_URI_RE.match(text.strip())
    if match:
        kind, item_id = match.group(1).lower(), match.group(2)
        return f"https://open.spotify.com/{kind}/{item_id}"
    return text.strip()


def _extract_spotify_query(spotify_url: str) -> str:
    """Resolve track/artist text from a public Spotify URL using oEmbed / OpenGraph."""
    normalized = _normalize_spotify_url(spotify_url)
    title = ""
    artist = ""

    try:
        resp = requests.get(
            f"https://open.spotify.com/oembed?url={quote(normalized, safe='')}",
            timeout=8,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if resp.ok:
            data = resp.json()
            title = str(data.get("title") or "").strip()
    except Exception as exc:
        logger.debug("Spotify oEmbed lookup failed for %s: %s", normalized, exc)

    if not title or not artist:
        try:
            page = requests.get(
                normalized,
                timeout=8,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if page.ok:
                body = page.text
                if not title:
                    m_title = _OG_TITLE_RE.search(body)
                    if m_title:
                        title = html.unescape(m_title.group(1)).strip()
                m_desc = _OG_DESC_RE.search(body)
                if m_desc:
                    desc = html.unescape(m_desc.group(1)).strip()
                    # Typical Spotify og:description: "Artist · Song · Year"
                    parts = [p.strip() for p in desc.split("·") if p.strip()]
                    if parts and parts[0].lower() not in ("listen on spotify",):
                        artist = parts[0]
        except Exception as exc:
            logger.debug("Spotify metadata page lookup failed for %s: %s", normalized, exc)

    combined = f"{artist} - {title}".strip(" -") if artist and title else (title or artist)
    if not combined:
        raise ValueError("Gagal mengambil judul lagu dari tautan Spotify tersebut.")
    return combined


def _format_quality(info: dict[str, Any]) -> str:
    parts: list[str] = []
    asr = info.get("asr")
    if asr:
        parts.append(f"{int(round(float(asr) / 1000))}kHz")
    acodec = info.get("acodec")
    if acodec and acodec != "none":
        parts.append(str(acodec))
    abr = info.get("abr") or info.get("tbr")
    if abr:
        parts.append(f"{int(round(float(abr)))}kbps")
    return " ".join(parts) or "HD audio"


def _is_googlevideo_or_youtube(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return (
        host.endswith("googlevideo.com")
        or host == "youtu.be"
        or host == "youtube.com"
        or host.endswith(".youtube.com")
        or host.endswith(".youtube-nocookie.com")
    )


def _extract_ytdlp_sync(target: str, *, resolved_source: str) -> ResolvedTrack:
    import yt_dlp

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "extract_flat": False,
        "format": _STREAM_YTDLP_FORMAT,
        "format_sort": ["abr", "asr", "acodec:opus", "acodec:aac"],
        "socket_timeout": 15,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(target, download=False)

    if isinstance(info, dict) and "entries" in info:
        entries = [entry for entry in (info.get("entries") or []) if entry]
        if not entries:
            raise ValueError("Lagu tidak ditemukan.")
        info = entries[0]

    if not isinstance(info, dict):
        raise ValueError("Metadata media tidak valid.")

    stream_url = str(info.get("url") or "").strip()
    if not stream_url:
        candidates = info.get("requested_formats") or info.get("formats") or []
        audio_only = [
            f
            for f in candidates
            if f.get("url") and f.get("acodec") not in (None, "none")
        ]
        if audio_only:
            audio_only.sort(
                key=lambda f: (
                    1 if f.get("vcodec") in (None, "none") else 0,
                    1 if float(f.get("abr") or 0) <= 160 else 0,
                    float(f.get("abr") or 0),
                    float(f.get("asr") or 0),
                ),
                reverse=True,
            )
            best = audio_only[0]
            stream_url = str(best["url"]).strip()
            info = {**info, **best}

    if not stream_url:
        raise ValueError("URL aliran audio tidak tersedia dari yt-dlp.")

    # Do not forward browser-style Sec-Fetch-Mode / Accept headers to FFmpeg for
    # YouTube/googlevideo streams, as CDN rejects mismatched TLS/header clients with 403.
    if _is_googlevideo_or_youtube(stream_url) or _is_googlevideo_or_youtube(target):
        clean_headers: dict[str, str] = {}
    else:
        raw_headers = info.get("http_headers") or {}
        clean_headers = sanitize_headers(raw_headers) or {}
    duration = float(info.get("duration") or 0.0)
    title = str(info.get("track") or info.get("title") or "Unknown Track").strip()
    artist = str(
        info.get("artist")
        or info.get("creator")
        or info.get("uploader")
        or info.get("channel")
        or ""
    ).strip()

    return ResolvedTrack(
        title=title,
        artist=artist,
        duration=duration,
        duration_text=format_duration(duration),
        stream_url=stream_url,
        webpage_url=str(info.get("webpage_url") or info.get("original_url") or ""),
        source=resolved_source,
        quality=_format_quality(info),
        headers=clean_headers,
    )


class YtDlpMusicService:
    """Manages YouTube/Spotify lightweight streaming resolution, confirmation, and MediaPlayer."""

    OWNER_ID = "builtin:music"

    def __init__(self, player=None) -> None:
        self._player = player
        self._pending: ResolvedTrack | None = None
        self._track_cache: dict[tuple[str, str], tuple[ResolvedTrack, float]] = {}
        self._lock = asyncio.Lock()

    def set_player(self, player) -> None:
        self._player = player

    @property
    def pending_track(self) -> ResolvedTrack | None:
        return self._pending

    def _get_cached_track(self, raw: str, src: str) -> ResolvedTrack | None:
        key = (raw.casefold(), src)
        entry = self._track_cache.get(key)
        if entry is None:
            return None
        track, stored_at = entry
        if time.monotonic() - stored_at > _TRACK_CACHE_TTL_SEC:
            self._track_cache.pop(key, None)
            return None
        return track

    def _store_cached_track(self, raw: str, src: str, track: ResolvedTrack) -> None:
        now = time.monotonic()
        if len(self._track_cache) >= _MAX_TRACK_CACHE_ENTRIES:
            expired = [
                k
                for k, (_, ts) in self._track_cache.items()
                if now - ts > _TRACK_CACHE_TTL_SEC
            ]
            for k in expired:
                self._track_cache.pop(k, None)
            if len(self._track_cache) >= _MAX_TRACK_CACHE_ENTRIES:
                oldest_key = min(self._track_cache, key=lambda k: self._track_cache[k][1])
                self._track_cache.pop(oldest_key, None)
        self._track_cache[(raw.casefold(), src)] = (track, now)

    async def resolve(self, query: str, source: str = "auto") -> ResolvedTrack:
        raw = (query or "").strip()
        if not raw:
            raise ValueError("Judul lagu atau URL tidak boleh kosong.")

        src = (source or "auto").strip().lower()
        if src not in ("auto", "youtube", "spotify"):
            src = "auto"

        cached = self._get_cached_track(raw, src)
        if cached is not None:
            return cached

        if _is_spotify_target(raw):
            search_query = await asyncio.to_thread(_extract_spotify_query, raw)
            target = f"ytsearch1:{search_query} audio"
            resolved_source = "spotify"
        elif _is_youtube_url(raw) or raw.startswith(("http://", "https://")):
            target = raw
            resolved_source = "youtube"
        else:
            suffix = " official audio" if src == "spotify" else ""
            target = f"ytsearch1:{raw}{suffix}"
            resolved_source = "spotify" if src == "spotify" else "youtube"

        track = await asyncio.to_thread(
            _extract_ytdlp_sync, target, resolved_source=resolved_source
        )
        self._store_cached_track(raw, src, track)
        return track

    async def request_play(
        self,
        query: str,
        *,
        source: str = "auto",
        direct_play: bool = False,
    ) -> dict[str, Any]:
        """Resolve media stream URL; play immediately only if direct_play=True, else stage confirmation."""
        async with self._lock:
            track = await self.resolve(query, source=source)
            if not direct_play:
                self._pending = track
                return {
                    "status": "confirmation_required",
                    "needs_confirmation": True,
                    "title": track.title,
                    "artist": track.artist,
                    "duration": track.duration_text,
                    "quality": track.quality,
                    "source": track.source,
                    "webpage_url": track.webpage_url,
                    "confirmation_question": (
                        f"Kamu yakin ingin mendengar lagu {track.title}?"
                    ),
                    "instruction": (
                        "Tanyakan konfirmasi ke pengguna sekarang. "
                        "Jika pengguna setuju ('iya'/'ya'/'lanjut'/'ok'), panggil music.confirm. "
                        "Jika pengguna membatalkan ('batal'/'tidak'/'cancel'), panggil music.cancel."
                    ),
                }

            self._pending = None
            return await self._start_track(track)

    async def confirm_play(self) -> dict[str, Any]:
        """Play the pending track after user confirmation."""
        async with self._lock:
            track = self._pending
            if track is None:
                return {
                    "status": "error",
                    "message": "Tidak ada lagu yang menunggu konfirmasi.",
                }
            self._pending = None
            return await self._start_track(track)

    async def cancel_play(self) -> dict[str, Any]:
        """Cancel and clear the pending track without playing."""
        async with self._lock:
            track = self._pending
            self._pending = None
            if track is None:
                return {
                    "status": "cancelled",
                    "message": "Tidak ada permintaan lagu yang menunggu konfirmasi.",
                }
            return {
                "status": "cancelled",
                "title": track.title,
                "message": f"Pemutaran lagu {track.title} dibatalkan.",
            }

    async def _start_track(self, track: ResolvedTrack) -> dict[str, Any]:
        if self._player is None:
            return {
                "status": "error",
                "message": "MediaPlayer belum siap pada perangkat ini.",
            }

        result = await self._player.play_url(
            track.stream_url,
            title=track.title,
            headers=track.headers or None,
            owner_id=self.OWNER_ID,
            duration=track.duration,
        )
        if result.get("status") != "success":
            return {
                "status": "error",
                "title": track.title,
                "message": result.get("message", "Gagal memutar media."),
            }
        return {
            "status": "playing",
            "title": track.title,
            "artist": track.artist,
            "duration": result.get("duration") or track.duration_text,
            "quality": track.quality,
            "source": track.source,
            "webpage_url": track.webpage_url,
            "message": f"Memutar {track.title} ({track.quality})",
        }

    async def stop(self) -> dict[str, Any]:
        self._pending = None
        if self._player is None:
            return {"status": "error", "message": "MediaPlayer belum siap."}
        return await self._player.stop()

    async def pause(self) -> dict[str, Any]:
        if self._player is None:
            return {"status": "error", "message": "MediaPlayer belum siap."}
        return await self._player.pause(source="manual")

    async def resume(self) -> dict[str, Any]:
        if self._player is None:
            return {"status": "error", "message": "MediaPlayer belum siap."}
        return await self._player.resume()

    async def get_status(self) -> dict[str, Any]:
        status: dict[str, Any] = {}
        if self._player is not None:
            status = await self._player.get_status()
        else:
            status = {"status": "idle", "is_playing": False}
        if self._pending is not None:
            status["pending_confirmation"] = {
                "title": self._pending.title,
                "artist": self._pending.artist,
                "source": self._pending.source,
            }
        return status
