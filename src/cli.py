"""Application entry point shared by source, wheel and frozen launches.

Importing this module does not parse arguments, initialize configuration or load Qt.
"""

import argparse
import asyncio
import locale
import logging
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.bootstrap.container import ServiceContainer

logger = logging.getLogger(__name__)
_container: "ServiceContainer | None" = None
_SUBCOMMANDS = frozenset({"start", "update", "doctor", "version"})


def _get_repo_root() -> Path:
    """Resolve the XiaoVox repository root directory."""
    return Path(__file__).resolve().parents[1]


def _get_version_string() -> str:
    from src.constants.system import SystemConstants

    version = SystemConstants.APP_VERSION
    repo_root = _get_repo_root()
    if (repo_root / ".git").exists() and shutil.which("git"):
        try:
            res = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                timeout=3,
            )
            if res.returncode == 0 and res.stdout.strip():
                return f"{SystemConstants.APP_DISPLAY_NAME} v{version} ({res.stdout.strip()})"
        except Exception:
            pass
    return f"{SystemConstants.APP_DISPLAY_NAME} v{version}"


def _run_update() -> int:
    """Pull latest XiaoVox release from Git and sync dependencies."""
    from src.constants.system import SystemConstants

    repo_root = _get_repo_root()
    print(f"Current version : {_get_version_string()}")
    print(f"Install folder  : {repo_root}")

    if not (repo_root / ".git").exists():
        print(
            "[XiaoVox Update] This installation is not a Git repository. "
            "Download the latest release or clone via Git to enable 'xiaovox update'."
        )
        return 1
    if not shutil.which("git"):
        print("[XiaoVox Update] 'git' was not found in PATH. Please install Git first.")
        return 1

    print("[1/2] Fetching latest XiaoVox release (git pull --ff-only)...")
    pull = subprocess.run(
        ["git", "pull", "--ff-only"],
        cwd=str(repo_root),
        text=True,
    )
    if pull.returncode != 0:
        print(
            "[XiaoVox Update] git pull failed (you may have local uncommitted changes). "
            "Commit or stash your changes and run 'xiaovox update' again."
        )
        return pull.returncode

    print("[2/2] Syncing dependencies...")
    uv_bin = shutil.which("uv")
    if uv_bin:
        sync = subprocess.run(
            [uv_bin, "sync", "--extra", "gui"],
            cwd=str(repo_root),
            text=True,
        )
        if sync.returncode != 0:
            return sync.returncode
    else:
        sync = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-e", ".[gui]"],
            cwd=str(repo_root),
            text=True,
        )
        if sync.returncode != 0:
            return sync.returncode

    # Re-read version file in case git pull bumped APP_VERSION
    version_file = repo_root / "src" / "constants" / "system.py"
    new_ver = SystemConstants.APP_VERSION
    if version_file.is_file():
        for line in version_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "APP_VERSION" in line and "=" in line:
                new_ver = line.split("=", 1)[1].strip().strip("\"'")
                break
    print(f"Update complete! Active version: {SystemConstants.APP_DISPLAY_NAME} v{new_ver}")
    print("Run 'xiaovox start' to launch XiaoVox.")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse only the supplied arguments, or sys.argv for a command-line launch."""
    from src.constants.system import SystemConstants
    from src.i18n import set_language, t

    if env_lang := os.environ.get("XIAOVOX_LANG"):
        set_language(env_lang)

    raw_argv = list(sys.argv[1:] if argv is None else argv)
    command = "start"
    if raw_argv and raw_argv[0] in _SUBCOMMANDS:
        command = raw_argv.pop(0)

    parser = argparse.ArgumentParser(
        prog="xiaovox",
        description=f"{SystemConstants.APP_DISPLAY_NAME} v{SystemConstants.APP_VERSION} — Voice AI Desktop Agent",
        epilog=(
            "Commands:\n"
            "  xiaovox start    Launch the XiaoVox desktop UI (default)\n"
            "  xiaovox update   Pull latest updates and sync dependencies\n"
            "  xiaovox doctor   Run environment, browser agent, and MCP diagnostics\n"
            "  xiaovox version  Print the installed XiaoVox version\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--mode",
        choices=["gui", "tui", "gpio"],
        default="gui",
        help=t("cli.mode_help"),
    )
    parser.add_argument(
        "--protocol",
        choices=["mqtt", "websocket"],
        default="websocket",
        metavar="PROTOCOL",
        help=t("cli.protocol_help"),
    )
    parser.add_argument(
        "--skip-activation",
        action="store_true",
        help=t("cli.skip_activation_help"),
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Run XiaoVox environment diagnostics and MCP tool discovery",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output doctor diagnostics as JSON (used with 'xiaovox doctor --json')",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="store_true",
        help="Print installed XiaoVox version and exit",
    )
    args = parser.parse_args(raw_argv)
    args.command = command
    return args


def _configure_environment(mode: str) -> None:
    """Apply startup settings before importing the runtime or Qt."""
    if sys.platform == "win32":
        os.environ["PYTHONIOENCODING"] = "utf-8"
        try:
            locale.setlocale(locale.LC_ALL, ".UTF-8")
        except locale.Error:
            pass
    # Windows 上强行使用 OpenGL + 透明无边框窗口在高频拖拽时易触发 WGL/DWM 合成卡死，
    # 优先使用 Qt 6 原生 Direct3D 11 后端；其余平台沿用 opengl（均可由外部环境变量覆盖）。
    default_rhi = "d3d11" if sys.platform == "win32" else "opengl"
    os.environ.setdefault("QSG_RHI_BACKEND", default_rhi)
    # qasync and the GUI must use the same binding as our PySide6 imports.
    os.environ["QT_API"] = "pyside6"
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    is_wayland = (
        os.environ.get("WAYLAND_DISPLAY")
        or os.environ.get("XDG_SESSION_TYPE") == "wayland"
    )
    if mode == "gui" and is_wayland:
        os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
        os.environ.setdefault("QT_WAYLAND_DISABLE_WINDOWDECORATION", "1")


async def handle_activation(mode: str, config=None) -> bool:
    """Run the existing activation flow for the selected UI."""
    try:
        from src.activation import ActivationService, create_activation_ui

        logger.info("Starting device activation check...")
        service = await ActivationService.create(config=config)
        result = await service.initialize()
        if not result.get("success", False):
            logger.error("Initialization failed: %s", result.get("error", "Unknown error"))
            return False
        if not result.get("need_activation_ui", False):
            logger.info("Device already activated; skipping activation flow")
            return True
        return await create_activation_ui(mode, service, result).run()
    except Exception as exc:
        logger.error("Activation flow error: %s", exc, exc_info=True)
        return False


def _check_browser_agent_on_startup(mode: str) -> None:
    """Log (and gently notify on GUI) if Ego Lite is missing on Windows/macOS."""
    try:
        from src.utils.platform_support import get_platform_summary

        summary = get_platform_summary()
        backend = summary.get("browser_backend")
        if backend == "ego_lite" and not summary.get("ego_binary_found"):
            advice = summary.get("ego_install_advice") or (
                "Ego Lite (ego-browser) is not installed yet. "
                "Please install Ego Lite first as XiaoVox's browser automation agent."
            )
            logger.warning("[XiaoVox Browser Agent] %s", advice)
            if mode == "gui":
                try:
                    from src.mcp.tools.desktop.service import DesktopService

                    DesktopService().notify(
                        "XiaoVox — Install Ego Lite",
                        "Ego Lite (ego-browser) is not installed yet. Download at https://lite.ego.app/download and complete onboarding to enable browser agent control.",
                    )
                except Exception:
                    pass
        elif backend == "cdp":
            logger.info(
                "[XiaoVox Browser Agent] Linux Chrome CDP bridge active (port 9222, browser=%s)",
                summary.get("linux_browser_path") or "not found",
            )
    except Exception as exc:
        logger.debug("Browser agent startup check skipped: %s", exc)


async def start_app(
    mode: str, protocol: str, skip_activation: bool, config=None
) -> int:
    """Create the runtime only after configuration and logging are ready."""
    from src.bootstrap.container import ServiceContainer
    from src.constants.system import SystemConstants

    global _container
    logger.info("Starting %s v%s", SystemConstants.APP_DISPLAY_NAME, SystemConstants.APP_VERSION)
    _check_browser_agent_on_startup(mode)
    try:
        if not skip_activation:
            activated = await handle_activation(mode, config=config)
            if not activated:
                logger.error("Device activation failed, exiting")
                return 1
        else:
            logger.warning("Skipping activation flow (debug mode)")
        _container = ServiceContainer(config=config)
        return await _container.run(mode=mode, protocol=protocol)
    finally:
        if mode == "gui":
            try:
                from PySide6.QtWidgets import QApplication

                app = QApplication.instance()
                if app is not None:
                    app.quit()
            except ImportError:
                pass


def _run_gui_loop(run_startup, install_signal, sigint_handler) -> int:
    try:
        import qasync
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        logger.error(
            "GUI mode requires PySide6 + qasync. Install: pip install 'xiaovox[gui]' "
            "or run 'uv sync --extra gui' in the source directory. "
            "For headless/terminal mode, install 'xiaovox[tui]' or run 'uv sync --extra tui', "
            "then launch with --mode tui. Original error: %s",
            exc,
        )
        return 1
    if getattr(QApplication, "__module__", "").startswith("PySide6"):
        try:
            from PySide6.QtWebEngineQuick import QtWebEngineQuick

            QtWebEngineQuick.initialize()
        except ImportError:
            logger.debug("QtWebEngineQuick unavailable; anime WebEngine avatar disabled")
    qt_app = QApplication.instance() or QApplication([sys.argv[0]])
    qt_app.setQuitOnLastWindowClosed(False)
    loop = qasync.QEventLoop(qt_app)
    asyncio.set_event_loop(loop)
    install_signal(signal.SIGINT, sigint_handler)
    try:
        with loop:
            return loop.run_until_complete(run_startup())
    except RuntimeError as exc:
        if "Event loop stopped before Future completed" in str(exc):
            logger.debug("Event loop stopped cleanly")
            return 0
        raise


def _run(args: argparse.Namespace, config=None) -> int:
    """Choose an event loop and restore signal handlers after it exits."""
    previous_signals = {}
    requested = False
    startup_task = None

    async def run_startup():
        nonlocal startup_task
        startup_task = asyncio.current_task()
        if requested:
            return 0
        try:
            result = await start_app(
                args.mode, args.protocol, args.skip_activation, config=config
            )
        except asyncio.CancelledError:
            if requested:
                return 0
            raise
        # Some activation services translate cancellation to False internally.
        return 0 if requested else result

    def request_shutdown():
        if _container and _container.tasks:
            _container.tasks.request_shutdown()
        elif startup_task is not None:
            startup_task.cancel()

    def make_sigint_handler(*, force_exit_on_repeat: bool):
        def _handler(*_):
            nonlocal requested
            if requested:
                if force_exit_on_repeat:
                    logger.warning("Received second SIGINT; forcing exit")
                    os._exit(130)
                return
            requested = True
            logger.info("Received SIGINT; shutting down...")
            request_shutdown()

        return _handler

    def install_signal(sig, handler):
        previous_signals[sig] = signal.getsignal(sig)
        signal.signal(sig, handler)

    try:
        if hasattr(signal, "SIGTRAP"):
            try:
                install_signal(signal.SIGTRAP, signal.SIG_IGN)
            except (OSError, ValueError):
                pass
        if args.mode == "gui":
            return _run_gui_loop(
                run_startup,
                install_signal,
                make_sigint_handler(force_exit_on_repeat=False),
            )
        if args.mode == "tui":
            try:
                import textual  # noqa: F401
            except ImportError as exc:
                logger.error(
                    "TUI mode requires textual. Install: pip install 'xiaovox[tui]' "
                    "or run 'uv sync --extra tui' in the source directory. Original error: %s",
                    exc,
                )
                return 1
        install_signal(signal.SIGINT, make_sigint_handler(force_exit_on_repeat=True))
        return asyncio.run(run_startup())
    finally:
        for sig, handler in previous_signals.items():
            signal.signal(sig, handler)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the application and return its exit status.

    ArgumentParser handles --help and invalid arguments before any initialization.
    """
    args = parse_args(argv)
    cmd = getattr(args, "command", "start")
    if cmd == "version" or getattr(args, "version", False):
        print(_get_version_string())
        return 0
    if cmd == "update":
        return _run_update()
    if cmd == "doctor" or getattr(args, "doctor", False):
        from src.utils.doctor import main as doctor_main

        doctor_argv = ["--json"] if getattr(args, "json", False) else []
        return doctor_main(doctor_argv)
    global _container
    _container = None
    try:
        _configure_environment(args.mode)
        from src.utils.config_manager import initialize_config

        config = initialize_config()
        from src.i18n import apply_language_from_config

        apply_language_from_config(config)
        from src.logging import load_logging_config, setup_logging

        logging_config = load_logging_config(config)
        setup_logging(
            enable_console=args.mode != "tui",
            config=logging_config,
        )
        return _run(args, config=config)
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        return 0
    except Exception as exc:
        logger.error("Application exited with error: %s", exc, exc_info=True)
        return 1
    finally:
        _container = None
