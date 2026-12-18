# -*- coding: utf-8 -*-
"""统一激活服务门面：组合 identity / ota / client / side_effects."""

from __future__ import annotations

import asyncio
from typing import Dict, Optional, TypedDict

from src.activation.client import ActivationHttpClient
from src.activation.identity import DeviceIdentity
from src.activation.ota import OtaConfigClient
from src.activation.side_effects import (
    announce_code,
    apply_code_side_effects,
    stop_code_announcement,
)
from src.logging import get_logger
from src.utils.config_manager import ConfigManager

logger = get_logger()


class ActivationResult(TypedDict, total=False):
    """激活结果类型."""

    success: bool
    need_activation_ui: bool
    message: str
    error: str
    local_activated: bool
    server_activated: bool
    status_consistent: bool
    activation_version: str


class ActivationService:
    """设备激活门面（由 create() 构造，非单例）."""

    def __init__(self, config: ConfigManager | None = None) -> None:
        self.logger = get_logger()
        self._initialized = False
        self.config_manager = (
            config if config is not None else ConfigManager.from_dict()
        )

        self._identity = DeviceIdentity()
        self._ota = OtaConfigClient(self.config_manager, self._identity)
        self._http = ActivationHttpClient(self.config_manager, self._identity)

        self._activation_data: Optional[Dict] = None
        self._activation_status = {
            "local_activated": False,
            "server_activated": False,
            "status_consistent": True,
        }
        self._activation_task: Optional[asyncio.Task] = None

    @classmethod
    async def create(cls, config: ConfigManager | None = None) -> "ActivationService":
        instance = cls(config=config)
        await instance._async_init()
        return instance

    async def _async_init(self) -> None:
        if self._initialized:
            return
        self._identity.init_paths()
        self._identity.ensure_efuse_file()
        await self._ota.ensure_local_ip()
        self._initialized = True
        self.logger.info("ActivationService initialized")

    # ---------- Public API ----------

    async def initialize(self) -> ActivationResult:
        self.logger.info("Starting system initialization")
        try:
            serial_number, hmac_key, is_activated = (
                self._identity.ensure_device_identity()
            )
            self._activation_status["local_activated"] = is_activated
            self.logger.info(f"Device serial number: {serial_number}")
            self.logger.info(
                f"Local activation status: {'Activated' if is_activated else 'Not activated'}"
            )

            self._ota.initialize_config()
            await self._ota.fetch_ota_config()
            self._activation_data = self._ota.activation_data
            self._activation_status["server_activated"] = self._ota.server_activated

            activation_version = self.config_manager.get_config(
                "SYSTEM_OPTIONS.NETWORK.ACTIVATION_VERSION", "v1"
            )
            self.logger.info(f"Activation version: {activation_version}")

            if activation_version == "v1":
                self.logger.info("v1 protocol: activation flow not required")
                return ActivationResult(
                    success=True,
                    need_activation_ui=False,
                    message="v1 protocol initialization complete",
                    local_activated=True,
                    server_activated=True,
                    status_consistent=True,
                    activation_version=activation_version,
                )

            result = self._analyze_activation_status()
            result["activation_version"] = activation_version
            return result
        except Exception as e:
            self.logger.error(f"System initialization failed: {type(e).__name__}: {e}", exc_info=True)
            return ActivationResult(
                success=False,
                need_activation_ui=False,
                message="Initialization failed",
                error=str(e),
            )

    async def activate(self, activation_data: Optional[Dict] = None) -> bool:
        data = activation_data or self._activation_data
        if not data:
            self.logger.error("No activation data available")
            return False

        challenge = data.get("challenge")
        code = data.get("code")
        if not challenge or not code:
            self.logger.error("Activation data is missing required fields")
            return False

        try:
            self._activation_task = asyncio.current_task()
            apply_code_side_effects(code, data.get("message"))
            activated = await self._http.activate(
                challenge,
                code,
                on_retry_announce=announce_code,
            )
            if activated:
                await self._refresh_ota_after_activation()
            return activated
        except asyncio.CancelledError:
            self.logger.info("Activation flow cancelled")
            return False
        finally:
            stop_code_announcement()
            self._activation_task = None

    async def _refresh_ota_after_activation(self) -> None:
        """Fetch OTA config once after 200 activation to refresh bound MQTT/WS credentials."""
        try:
            await self._ota.fetch_ota_config()
            self._activation_data = self._ota.activation_data
            self._activation_status["server_activated"] = self._ota.server_activated
            self.logger.info("Refreshed OTA network config after activation")
        except Exception as exc:
            self.logger.warning("Failed to refresh OTA config after activation (keeping existing config): %s", exc)

    def cancel_activation(self) -> None:
        if self._activation_task and not self._activation_task.done():
            self.logger.info("Cancelling activation task")
            self._activation_task.cancel()

    def get_serial_number(self) -> Optional[str]:
        return self._identity.get_serial_number()

    def get_mac_address(self) -> Optional[str]:
        return self._identity.get_mac_address()

    def get_activation_status(self) -> Dict:
        return self._activation_status.copy()

    def get_activation_data(self) -> Optional[Dict]:
        return self._activation_data

    def get_config_manager(self) -> ConfigManager:
        return self.config_manager

    def _analyze_activation_status(self) -> ActivationResult:
        local = self._activation_status["local_activated"]
        server = self._activation_status["server_activated"]
        consistent = local == server
        self._activation_status["status_consistent"] = consistent
        self.logger.info(f"Activation status analysis: local={local}, server={server}")

        if not local and not server:
            return ActivationResult(
                success=True,
                need_activation_ui=True,
                message="Device requires activation",
                local_activated=local,
                server_activated=server,
                status_consistent=consistent,
            )
        if local and server:
            return ActivationResult(
                success=True,
                need_activation_ui=False,
                message="Device already activated",
                local_activated=local,
                server_activated=server,
                status_consistent=consistent,
            )
        if not local and server:
            self.logger.warning("Auto-repairing local activation status")
            self._identity.set_activation_status(True)
            return ActivationResult(
                success=True,
                need_activation_ui=False,
                message="Activation status auto-repaired",
                local_activated=True,
                server_activated=server,
                status_consistent=True,
            )

        self.logger.warning("Server revoked authorization; re-activation required")
        if self._activation_data and "code" in self._activation_data:
            return ActivationResult(
                success=True,
                need_activation_ui=True,
                message="Server revoked authorization; re-activation required",
                local_activated=local,
                server_activated=server,
                status_consistent=consistent,
            )
        return ActivationResult(
            success=True,
            need_activation_ui=False,
            message="Keeping local activation status",
            local_activated=local,
            server_activated=True,
            status_consistent=True,
        )
