"""激活验证码副作用：剪贴板与语音播报."""

from __future__ import annotations

from typing import Optional

from src.logging import get_logger

logger = get_logger()


def _resolve_announcer_locale() -> str:
    from src.i18n import get_locale

    loc = get_locale()
    mapping = {
        "en_US": "en-US",
        "zh_CN": "zh-CN",
        "vi_VN": "vi-VN",
    }
    return mapping.get(loc, "en-US")


def _persist_activation_state(code: str, message: str) -> None:
    """Save the latest verification code so the Local Dashboard can display it."""
    try:
        import json
        from datetime import datetime, timezone
        from pathlib import Path

        state_path = Path.cwd() / "config" / "activation_state.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "code": code,
            "message": message,
            "portal_url": "https://xiaozhi.me",
            "status": "pending",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.debug(f"Failed to persist activation state for dashboard: {exc}")


def apply_code_side_effects(code: str, message: Optional[str] = None) -> None:
    """Logging, dashboard state persistence, clipboard copy, and voice announcement."""
    if not code:
        return
    msg = message or "Please enter the verification code in the control panel"
    logger.info(f"Activation prompt: {msg}")
    logger.info(f"Verification code: {code}")
    _persist_activation_state(code, msg)

    try:
        from src.utils.common_utils import copy_to_clipboard

        copy_to_clipboard(code)
    except Exception as e:
        logger.debug(f"Failed to copy verification code: {e}")

    try:
        from src.utils.activation_announcer import announce_activation_code

        announce_activation_code(code, locale=_resolve_announcer_locale())
    except Exception as e:
        logger.debug(f"Failed to announce verification code: {e}")


def announce_code(code: str) -> None:
    """Announce code only during retry polling without interrupting ongoing playback."""
    if not code:
        return
    from src.utils.activation_announcer import announce_activation_code

    announce_activation_code(
        code, locale=_resolve_announcer_locale(), interrupt=False
    )


def stop_code_announcement() -> None:
    """Stop any ongoing activation code announcement."""
    try:
        from src.utils.activation_announcer import stop_activation_announcement

        stop_activation_announcement()
    except Exception as e:
        logger.debug(f"Failed to stop verification code announcement: {e}")
