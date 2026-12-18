"""Verify media playback keeps device in SPEAKING and resumes LISTENING on completion."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.bootstrap.adapters import PluginContextAdapter
from src.bootstrap.session import ConversationSession
from src.constants.constants import AudioConfig, DeviceState, ListeningMode
from src.core.event_bus import EventBus, Events
from src.core.state_manager import StateManager
from src.media import MediaPlayer
from src.media.events import MediaStateData
from src.utils.config_manager import ConfigManager


def _make_runtime(*, aec_enabled: bool = False):
    bus = EventBus()
    state = StateManager(bus, aec_enabled=aec_enabled)
    audio = SimpleNamespace(aec_active=aec_enabled, clear_audio_queue=AsyncMock())
    channel_open = {"value": True}
    protocol = SimpleNamespace(
        is_audio_channel_opened=lambda: channel_open["value"],
        connect=AsyncMock(
            side_effect=lambda: channel_open.__setitem__("value", True) or True
        ),
        send_start_listening=AsyncMock(return_value=True),
        send_stop_listening=AsyncMock(return_value=True),
        send_abort_speaking=AsyncMock(return_value=True),
        send_wake_word_detected=AsyncMock(return_value=True),
    )
    config = ConfigManager.from_dict({"AEC_OPTIONS": {"ENABLED": aec_enabled}})
    session = ConversationSession(
        state,
        protocol,
        audio=audio,
        event_bus=bus,
        config=config,
    )
    session.bind_events(bus)
    container = SimpleNamespace(
        state=state,
        session=session,
        protocol=protocol,
        config=config,
        audio_config=AudioConfig(),
        event_bus=bus,
    )
    ctx = PluginContextAdapter(container)
    return bus, state, session, protocol, ctx, channel_open


@pytest.mark.asyncio
@pytest.mark.parametrize("aec_enabled", [False, True])
async def test_media_playing_enters_speaking_mutes_capture_and_completed_resumes_listening(
    aec_enabled,
):
    bus, state, session, protocol, ctx, _ = _make_runtime(aec_enabled=aec_enabled)
    assert await session.start_auto_conversation()
    assert state.device_state == DeviceState.LISTENING
    assert ctx.should_capture_audio() is True

    await bus.emit(Events.MEDIA_STATE_CHANGED, MediaStateData(state="playing", title="Despacito"))
    assert state.device_state == DeviceState.SPEAKING
    assert ctx.is_speaking() is True
    assert ctx.is_tts_speaking() is False
    assert ctx.should_capture_audio() is False
    assert await session.sync_audio_state() is False
    protocol.send_stop_listening.assert_awaited_once()

    protocol.send_start_listening.reset_mock()
    await bus.emit(Events.MEDIA_STATE_CHANGED, MediaStateData(state="completed", title="Despacito"))
    assert state.device_state == DeviceState.LISTENING
    assert ctx.should_capture_audio() is True
    expected_mode = ListeningMode.REALTIME if aec_enabled else ListeningMode.AUTO_STOP
    protocol.send_start_listening.assert_awaited_once_with(expected_mode)


@pytest.mark.asyncio
async def test_long_song_keeps_speaking_across_ws_close_and_reconnects_on_completion():
    bus, state, session, protocol, ctx, channel_open = _make_runtime()
    await session.start_auto_conversation()
    await bus.emit(Events.MEDIA_STATE_CHANGED, MediaStateData(state="playing", title="Long Song"))
    assert state.device_state == DeviceState.SPEAKING

    # Server closes idle WebSocket mid-song: must stay SPEAKING until song finishes
    channel_open["value"] = False
    await bus.emit(Events.AUDIO_CHANNEL_CLOSED, None)
    assert state.device_state == DeviceState.SPEAKING

    protocol.send_start_listening.reset_mock()
    await bus.emit(Events.MEDIA_STATE_CHANGED, MediaStateData(state="completed", title="Long Song"))
    protocol.connect.assert_awaited_once()
    protocol.send_start_listening.assert_awaited_once_with(ListeningMode.AUTO_STOP)
    assert state.device_state == DeviceState.LISTENING
    assert ctx.should_capture_audio() is True


@pytest.mark.asyncio
async def test_wake_during_media_pauses_player_for_listening_and_resumes_on_idle(monkeypatch):
    from src.media import media_player as mp_mod

    class _DummyTrack:
        async def write_pcm(self, _pcm):
            pass

        async def clear(self):
            return 0

    class _DummyCodec:
        audio_config = AudioConfig()
        aec_active = False

        def get_background_track(self):
            return _DummyTrack()

    class _FakeDecoder:
        get_duration = AsyncMock(return_value=180.0)

        def __init__(self, **_kwargs):
            self.error = None
            self.completed_successfully = False
            self.stop = AsyncMock()

        def is_running(self):
            return True

        async def start_decode(self, _src, _q, *_a, **_kw):
            return True

    monkeypatch.setattr(mp_mod, "AudioDecoder", _FakeDecoder)

    bus, state, session, protocol, ctx, _ = _make_runtime()
    player = MediaPlayer(ConfigManager.from_dict())
    player.attach(bus, ctx)
    await player.bind_audio_codec(_DummyCodec())

    try:
        res = await player.play_url("https://example.test/song.mp3", title="Song")
        assert res["status"] == "success"
        assert state.device_state == DeviceState.SPEAKING

        # Seek while SPEAKING (due to media, not TTS) must not hang waiting for TTS stop
        seek_res = await player.seek(position=30.0)
        assert seek_res["status"] == "success"
        assert not player.paused

        # Wake word while music is playing switches to LISTENING and pauses media cleanly
        await session.wake()
        protocol.send_abort_speaking.assert_not_awaited()
        assert state.device_state == DeviceState.LISTENING
        assert player.is_playing and player.paused and player.pause_source == "listening"

        # If listening ends idle without TTS, media resumes and state returns to SPEAKING
        await session.stop_listening()
        assert player.is_playing and not player.paused
        assert state.device_state == DeviceState.SPEAKING
    finally:
        await player.detach()


@pytest.mark.asyncio
async def test_tts_then_media_stays_speaking_until_song_completes(monkeypatch):
    from src.media import media_player as mp_mod

    class _DummyTrack:
        async def write_pcm(self, _pcm):
            pass

        async def clear(self):
            return 0

    class _DummyCodec:
        audio_config = AudioConfig()
        aec_active = False

        def get_background_track(self):
            return _DummyTrack()

    class _FakeDecoder:
        get_duration = AsyncMock(return_value=120.0)

        def __init__(self, **_kwargs):
            self.error = None
            self.completed_successfully = False
            self.stop = AsyncMock()

        def is_running(self):
            return True

        async def start_decode(self, _src, _q, *_a, **_kw):
            return True

    monkeypatch.setattr(mp_mod, "AudioDecoder", _FakeDecoder)

    bus, state, session, _protocol, _ctx, _ = _make_runtime()
    player = MediaPlayer(ConfigManager.from_dict())
    player.attach(bus, _make_ctx := PluginContextAdapter(
        SimpleNamespace(state=state, session=session, protocol=_protocol, config=ConfigManager.from_dict(), audio_config=AudioConfig(), event_bus=bus)
    ))
    await player.bind_audio_codec(_DummyCodec())

    try:
        await session.start_auto_conversation()
        await bus.emit(Events.INCOMING_JSON, {"type": "tts", "state": "start"})
        assert state.device_state == DeviceState.SPEAKING

        # Music requested while TTS is active -> deferred with pause_source="tts"
        await player.play_url("https://example.test/yt.mp3", title="YouTube Song")
        assert player.paused and player.pause_source == "tts"

        # TTS stops -> MediaPlayer resumes and ConversationSession enters SPEAKING for media
        await bus.emit(Events.INCOMING_JSON, {"type": "tts", "state": "stop"})
        assert player.is_playing and not player.paused
        assert state.device_state == DeviceState.SPEAKING

        # When music completes -> ConversationSession returns to LISTENING
        await bus.emit(Events.MEDIA_STATE_CHANGED, MediaStateData(state="completed", title="YouTube Song"))
        assert state.device_state == DeviceState.LISTENING
    finally:
        await player.detach()
