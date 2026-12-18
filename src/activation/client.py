"""激活 HTTP 客户端."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Callable, Optional

import aiohttp

from src.constants.system import SystemConstants
from src.logging import get_logger

if TYPE_CHECKING:
    from src.activation.identity import DeviceIdentity
    from src.utils.config_manager import ConfigManager

logger = get_logger()


class ActivationHttpClient:
    """向 OTA activate 端点轮询直到成功或超时."""

    def __init__(
        self,
        config_manager: "ConfigManager",
        identity: "DeviceIdentity",
    ) -> None:
        self._config = config_manager
        self._identity = identity

    async def activate(
        self,
        challenge: str,
        code: str,
        *,
        on_retry_announce: Optional[Callable[[str], None]] = None,
    ) -> bool:
        serial_number = self._identity.get_serial_number()
        if not serial_number:
            logger.error("No serial number available; cannot activate")
            return False

        hmac_signature = self._identity.generate_hmac_signature(challenge)
        if not hmac_signature:
            logger.error("Failed to generate HMAC signature")
            return False

        payload = {
            "Payload": {
                "algorithm": "hmac-sha256",
                "serial_number": serial_number,
                "challenge": challenge,
                "hmac": hmac_signature,
            }
        }

        ota_url = self._config.get_config("SYSTEM_OPTIONS.NETWORK.OTA_VERSION_URL")
        if not ota_url:
            logger.error("OTA URL is not configured")
            return False

        activate_url = f"{ota_url.rstrip('/')}/activate"
        headers = {
            "Activation-Version": "2",
            "Serial-Number": serial_number,
            "Device-Id": self._config.get_config("SYSTEM_OPTIONS.DEVICE_ID"),
            "Client-Id": self._config.get_config("SYSTEM_OPTIONS.CLIENT_ID"),
            "User-Agent": (
                f"{SystemConstants.BOARD_TYPE}/"
                f"{SystemConstants.APP_NAME}-{SystemConstants.APP_VERSION}"
            ),
            "Accept-Language": "en-US",
            "Content-Type": "application/json",
        }
        logger.info(f"Activation URL: {activate_url}")

        max_retries = 60
        pending_interval = 3
        error_interval = 5
        timeout = aiohttp.ClientTimeout(total=10)

        async with aiohttp.ClientSession(timeout=timeout) as session:
            for attempt in range(max_retries):
                logger.info(f"Activation attempt {attempt + 1}/{max_retries}")
                status = await self._poll_once(session, activate_url, headers, payload)
                if status == "activated":
                    return True
                if status == "pending":
                    if on_retry_announce:
                        try:
                            on_retry_announce(code)
                        except Exception as e:
                            logger.warning(f"Failed to announce activation code: {e}", exc_info=True)
                    await asyncio.sleep(pending_interval)
                else:
                    await asyncio.sleep(error_interval)

        logger.error(f"Activation failed after maximum retries ({max_retries})")
        return False

    async def _poll_once(
        self,
        session: aiohttp.ClientSession,
        activate_url: str,
        headers: dict,
        payload: dict,
    ) -> str:
        try:
            async with session.post(
                activate_url, headers=headers, json=payload
            ) as response:
                logger.debug(f"Activation response: HTTP {response.status}")
                if response.status == 200:
                    logger.info("Device activated successfully!")
                    self._identity.set_activation_status(True)
                    return "activated"
                if response.status == 202:
                    logger.info("Waiting for user to enter verification code...")
                    return "pending"
                body = (await response.text())[:200]
                logger.warning(
                    "Server returned HTTP %s, retrying: %s", response.status, body
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"Activation request failed: {e}, retrying...", exc_info=True)
        return "error"
