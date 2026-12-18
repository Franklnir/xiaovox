"""Non-blocking audible wake-word chime for XiaoVox."""

from __future__ import annotations

import math
import sys
import threading

from src.logging import get_logger

logger = get_logger()


def _play_chime_sync() -> None:
    """Play a gentle ascending two-tone chime (D5 -> A5) without blocking."""
    try:
        import numpy as np
        import sounddevice as sd

        sr = 24000
        tone_dur = 0.085
        gap_dur = 0.02

        def _tone(freq: float, dur: float) -> "np.ndarray":
            n = int(sr * dur)
            t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
            # Soft sine + subtle harmonic with smooth attack/release envelope
            wave = 0.22 * np.sin(2.0 * math.pi * freq * t) + 0.05 * np.sin(
                4.0 * math.pi * freq * t
            )
            env = np.minimum(1.0, t / 0.012) * np.minimum(1.0, (dur - t) / 0.03)
            return (wave * env).astype(np.float32)

        gap = np.zeros(int(sr * gap_dur), dtype=np.float32)
        audio = np.concatenate([_tone(587.33, tone_dur), gap, _tone(880.0, tone_dur + 0.03)])
        sd.play(audio, samplerate=sr, blocking=True)
        return
    except Exception as exc:
        logger.debug("sounddevice wake chime unavailable (%s); trying fallback", exc)

    if sys.platform == "win32":
        try:
            import winsound

            winsound.Beep(587, 85)
            winsound.Beep(880, 115)
        except Exception as exc:
            logger.debug("winsound wake chime fallback failed: %s", exc)


def play_wake_chime(enabled: bool = True) -> None:
    """Trigger the wake-word chime asynchronously in a daemon thread."""
    if not enabled:
        return
    thread = threading.Thread(target=_play_chime_sync, name="xiaovox:wake_chime", daemon=True)
    thread.start()
