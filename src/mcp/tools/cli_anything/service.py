"""Bridge between xiaovox MCP server and CLI-Anything / cli-hub harnesses."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from src.logging import get_logger

logger = get_logger()

_SUBPROCESS_KW = (
    {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
)
_EXECUTABLE_SUFFIXES = (".exe", ".cmd", ".bat", "")


def _split_args(raw: str) -> list[str]:
    text = (raw or "").strip()
    if not text:
        return []
    if sys.platform == "win32":
        parts = shlex.split(text, posix=False)
        cleaned: list[str] = []
        for item in parts:
            if len(item) >= 2 and (
                (item[0] == '"' and item[-1] == '"')
                or (item[0] == "'" and item[-1] == "'")
            ):
                cleaned.append(item[1:-1])
            else:
                cleaned.append(item)
        return cleaned
    return shlex.split(text, posix=True)


def _resolve_executable(entry_point: str) -> str | None:
    if not entry_point:
        return None
    scripts_dir = Path(sys.executable).resolve().parent
    for suffix in _EXECUTABLE_SUFFIXES:
        candidate = scripts_dir / f"{entry_point}{suffix}"
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(entry_point)
    return found


def _discover_local_cli_anything_bins() -> dict[str, str]:
    found: dict[str, str] = {}
    scripts_dir = Path(sys.executable).resolve().parent
    if scripts_dir.is_dir():
        for item in sorted(scripts_dir.iterdir()):
            if not item.is_file():
                continue
            stem = item.stem
            if stem.startswith("cli-anything-") and item.suffix.lower() in (
                "",
                ".exe",
                ".cmd",
                ".bat",
            ):
                app_key = stem[len("cli-anything-") :].lower()
                found.setdefault(app_key, str(item))
    return found


def _run_subprocess_sync(
    cmd: list[str], *, timeout: int = 30
) -> tuple[int, str, str]:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        **_SUBPROCESS_KW,
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _parse_json_output(stdout: str) -> Any | None:
    text = (stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Some CLIs print status lines before a trailing JSON object/array.
        for marker in ("{", "["):
            idx = text.find(marker)
            if idx > 0:
                try:
                    return json.loads(text[idx:])
                except json.JSONDecodeError:
                    pass
    return None


class CliAnythingService:
    """Discover, install, inspect, and execute CLI-Anything harnesses."""

    def _get_hub_installed(self) -> dict[str, dict[str, Any]]:
        try:
            from cli_hub.installer import get_installed

            data = get_installed()
            return dict(data) if isinstance(data, dict) else {}
        except Exception as exc:
            logger.debug("cli_hub.installer.get_installed failed: %s", exc)
            return {}

    def _resolve_installed_target(self, app: str) -> tuple[str, str]:
        raw = (app or "").strip()
        if not raw:
            raise ValueError("Nama aplikasi tidak boleh kosong.")

        normalized = raw.lower()
        short = (
            normalized[len("cli-anything-") :]
            if normalized.startswith("cli-anything-")
            else normalized
        )

        # 1. Check cli-hub installed metadata first
        installed = self._get_hub_installed()
        for key in (raw, normalized, short):
            if key in installed:
                entry_point = str(installed[key].get("entry_point") or "").strip()
                exe = _resolve_executable(entry_point)
                if exe:
                    return key, exe

        # 2. Check registry entry_point on PATH / venv Scripts (if installed outside cli-hub)
        candidates = [f"cli-anything-{short}"]
        if normalized.startswith("cli-anything-"):
            candidates.insert(0, normalized)
        try:
            from cli_hub.registry import get_cli

            cli_meta = get_cli(short)
            if cli_meta and cli_meta.get("entry_point"):
                ep = str(cli_meta["entry_point"]).strip()
                if ep not in candidates:
                    candidates.insert(0, ep)
        except Exception:
            pass

        for ep in candidates:
            exe = _resolve_executable(ep)
            if exe:
                return short, exe

        local_bins = _discover_local_cli_anything_bins()
        if short in local_bins:
            return short, local_bins[short]

        raise ValueError(
            f"CLI-Anything untuk '{raw}' belum terpasang. "
            f"Gunakan cli_anything.search atau cli_anything.install(name='{short}') terlebih dahulu."
        )

    async def list_installed(self) -> dict[str, Any]:
        def _collect() -> list[dict[str, Any]]:
            items: dict[str, dict[str, Any]] = {}
            for name, meta in self._get_hub_installed().items():
                ep = str(meta.get("entry_point") or "")
                exe = _resolve_executable(ep)
                if exe:
                    items[name.lower()] = {
                        "name": name,
                        "entry_point": ep,
                        "executable": exe,
                        "version": meta.get("version", ""),
                        "source": meta.get("source", "cli-hub"),
                    }
            for short, exe in _discover_local_cli_anything_bins().items():
                items.setdefault(
                    short,
                    {
                        "name": short,
                        "entry_point": f"cli-anything-{short}",
                        "executable": exe,
                        "version": "",
                        "source": "local",
                    },
                )
            return sorted(items.values(), key=lambda x: x["name"])

        installed = await asyncio.to_thread(_collect)
        return {
            "status": "success",
            "count": len(installed),
            "installed": installed,
        }

    async def search(self, query: str, limit: int = 10) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            raise ValueError("Kata kunci pencarian tidak boleh kosong.")
        max_rows = max(1, min(int(limit or 10), 30))

        def _search_sync() -> dict[str, Any]:
            from cli_hub.matrix import search_capabilities
            from cli_hub.registry import search_clis

            installed = {k.lower() for k in self._get_hub_installed()}
            installed |= set(_discover_local_cli_anything_bins().keys())

            clis = search_clis(q)[:max_rows]
            formatted_clis = [
                {
                    "name": c.get("name"),
                    "display_name": c.get("display_name"),
                    "category": c.get("category"),
                    "description": c.get("description"),
                    "entry_point": c.get("entry_point"),
                    "requires": c.get("requires"),
                    "installed": str(c.get("name", "")).lower() in installed
                    or bool(_resolve_executable(str(c.get("entry_point") or ""))),
                }
                for c in clis
            ]

            caps = search_capabilities(q)[:5]
            formatted_caps = [
                {
                    "matrix": m.get("matrix") or m.get("matrix_name"),
                    "capability": m.get("capability"),
                    "providers": m.get("providers"),
                }
                for m in caps
            ]
            return {
                "status": "success",
                "query": q,
                "clis": formatted_clis,
                "capabilities": formatted_caps,
            }

        return await asyncio.to_thread(_search_sync)

    async def install(self, name: str) -> dict[str, Any]:
        target = (name or "").strip()
        if not target:
            raise ValueError("Nama paket CLI-Anything tidak boleh kosong.")

        def _install_sync() -> dict[str, Any]:
            from cli_hub.installer import (
                _installed_entry,
                _install_strategy,
                _load_installed,
                _save_installed,
                install_cli,
            )
            from cli_hub.registry import get_cli

            cli = get_cli(target)
            if not cli:
                return {
                    "status": "error",
                    "message": f"CLI '{target}' tidak ditemukan di registry cli-hub.",
                }

            strategy = _install_strategy(cli)
            has_pip = importlib.util.find_spec("pip") is not None
            uv_bin = shutil.which("uv")
            install_cmd = str(cli.get("install_cmd") or "").strip()

            if (strategy == "pip" or install_cmd.startswith("pip install ")) and not has_pip and uv_bin:
                pkg_args = shlex.split(install_cmd.replace("pip install ", "", 1))
                if not pkg_args:
                    return {
                        "status": "error",
                        "message": f"Install command kosong untuk {cli['name']}.",
                    }
                rc, stdout, stderr = _run_subprocess_sync(
                    [uv_bin, "pip", "install", "--python", sys.executable, *pkg_args],
                    timeout=180,
                )
                if rc != 0:
                    return {
                        "status": "error",
                        "message": f"uv pip install gagal: {(stderr or stdout).strip()}",
                    }
                installed = _load_installed()
                installed[cli["name"]] = _installed_entry(
                    cli, cli.get("_source", "harness"), "pip"
                )
                _save_installed(installed)
                return {
                    "status": "success",
                    "name": cli["name"],
                    "display_name": cli.get("display_name", cli["name"]),
                    "entry_point": cli.get("entry_point", ""),
                    "requires": cli.get("requires", ""),
                    "message": f"Berhasil memasang {cli.get('display_name', cli['name'])} ({cli.get('entry_point', '')}).",
                }

            ok, msg = install_cli(target)
            if not ok:
                return {"status": "error", "message": msg}
            return {
                "status": "success",
                "name": cli["name"],
                "display_name": cli.get("display_name", cli["name"]),
                "entry_point": cli.get("entry_point", ""),
                "requires": cli.get("requires", ""),
                "message": msg,
            }

        return await asyncio.to_thread(_install_sync)

    async def get_help(self, app: str, subcommand: str = "") -> dict[str, Any]:
        resolved_name, exe = await asyncio.to_thread(self._resolve_installed_target, app)
        sub_args = _split_args(subcommand)
        cmd = [exe, *sub_args, "--help"]
        rc, stdout, stderr = await asyncio.to_thread(_run_subprocess_sync, cmd, timeout=15)
        output = (stdout or stderr).strip()
        return {
            "status": "success" if rc == 0 else "error",
            "app": resolved_name,
            "entry_point": Path(exe).name,
            "help": output[:4000],
        }

    async def run(
        self,
        app: str,
        args: str = "",
        *,
        use_json: bool = True,
        timeout_seconds: int = 30,
    ) -> dict[str, Any]:
        resolved_name, exe = await asyncio.to_thread(self._resolve_installed_target, app)
        argv = _split_args(args)
        timeout = max(1, min(int(timeout_seconds or 30), 120))

        def _execute() -> tuple[int, str, str, list[str]]:
            has_json_flag = "--json" in argv
            if use_json and not has_json_flag:
                # 1) Try Click root option order: <exe> --json <subcommand...>
                cmd = [exe, "--json", *argv]
                rc, out, err = _run_subprocess_sync(cmd, timeout=timeout)
                if rc == 2 and "no such option: --json" in err.lower() and argv:
                    # 2) Try subcommand option order: <exe> <subcommand...> --json
                    cmd2 = [exe, *argv, "--json"]
                    rc2, out2, err2 = _run_subprocess_sync(cmd2, timeout=timeout)
                    if rc2 == 2 and "no such option: --json" in err2.lower():
                        # 3) Fallback without --json for public CLIs without --json
                        cmd3 = [exe, *argv]
                        rc3, out3, err3 = _run_subprocess_sync(cmd3, timeout=timeout)
                        return rc3, out3, err3, cmd3
                    return rc2, out2, err2, cmd2
                if rc == 2 and "no such option: --json" in err.lower():
                    cmd3 = [exe, *argv]
                    rc3, out3, err3 = _run_subprocess_sync(cmd3, timeout=timeout)
                    return rc3, out3, err3, cmd3
                return rc, out, err, cmd

            cmd = [exe, *argv]
            rc, out, err = _run_subprocess_sync(cmd, timeout=timeout)
            return rc, out, err, cmd

        rc, stdout, stderr, final_cmd = await asyncio.to_thread(_execute)
        parsed = _parse_json_output(stdout)
        return {
            "status": "success" if rc == 0 else "error",
            "exit_code": rc,
            "app": resolved_name,
            "command": " ".join(final_cmd),
            "result": parsed if parsed is not None else stdout.strip()[:4000],
            "stderr": stderr.strip()[:1000] if stderr.strip() else "",
        }
