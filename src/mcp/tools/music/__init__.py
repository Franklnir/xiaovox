"""Built-in yt-dlp music tools for YouTube & Spotify."""

from .register import register_music_tools
from .service import ResolvedTrack, YtDlpMusicService

__all__ = ["ResolvedTrack", "YtDlpMusicService", "register_music_tools"]
