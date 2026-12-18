"""Safe workspace file operations and script execution service."""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from src.logging import get_logger

logger = get_logger()

_SUBPROCESS_KW = (
    {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
)
_SKIP_DIRS = frozenset({".git", ".venv", "__pycache__", "node_modules", ".pytest_cache"})
_MAX_OUTPUT_CHARS = 6000
_MAX_WRITE_BYTES = 512 * 1024

_DANGEROUS_CMD_PATTERNS = (
    re.compile(r"\b(?:diskpart|bcdedit|cipher\s+/w)\b", re.I),
    re.compile(r"\bformat\s+[a-z]:", re.I),
    re.compile(r"\bshutdown\b", re.I),
    re.compile(r"\breg\s+(?:delete|add)\s+hklm\b", re.I),
    re.compile(r"(?:rm\s+-rf\s+/|del\s+/[sqf]+\s+[a-z]:\\(?:\*|$)|rmdir\s+/[sq]+\s+[a-z]:\\)", re.I),
)


def default_workspace_dir() -> Path:
    docs = Path.home() / "Documents"
    base = docs if docs.is_dir() else Path.home()
    return (base / "XiaoVoxWorkspace").resolve()


def _is_protected_system_path(resolved: Path) -> bool:
    if sys.platform != "win32":
        norm = str(resolved)
        return norm in ("/", "/etc", "/bin", "/sbin", "/usr", "/System") or norm.startswith(
            ("/etc/", "/bin/", "/sbin/", "/usr/", "/System/")
        )
    low = str(resolved).lower().rstrip("\\")
    protected_roots = [
        os.environ.get("WINDIR", r"C:\Windows"),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramData", r"C:\ProgramData"),
    ]
    for root in protected_roots:
        r = str(Path(root).resolve()).lower().rstrip("\\")
        if low == r or low.startswith(r + "\\"):
            return True
    if len(low) <= 3 and low.endswith(":"):
        return True
    return False


def _resolve_target_path(raw_path: str, *, workspace: Path, create_workspace: bool = False) -> Path:
    if create_workspace:
        workspace.mkdir(parents=True, exist_ok=True)
    raw = (raw_path or "").strip()
    if not raw:
        return workspace
    expanded = os.path.expandvars(os.path.expanduser(raw))
    candidate = Path(expanded)
    if not candidate.is_absolute():
        candidate = workspace / candidate
    resolved = candidate.resolve()
    if _is_protected_system_path(resolved):
        raise ValueError(f"Akses ke folder sistem dilindungi ditolak: {resolved}")
    return resolved


def _validate_command(command: str) -> str:
    cmd = (command or "").strip()
    if not cmd:
        raise ValueError("Perintah tidak boleh kosong.")
    for pattern in _DANGEROUS_CMD_PATTERNS:
        if pattern.search(cmd):
            raise ValueError("Perintah diblokir demi keamanan sistem.")
    return cmd


def _rewrite_python_executable(command: str) -> str:
    """Route bare `python` / `python3` invocations to the active venv interpreter."""
    match = re.match(r"^(python3?|py)(?=\s|$)", command.strip(), re.I)
    if not match:
        return command
    rest = command.strip()[match.end() :]
    exe = str(Path(sys.executable).resolve())
    if sys.platform == "win32":
        return f'& "{exe}"{rest}'
    return f'"{exe}"{rest}'


def _truncate_text(text: str, limit: int = _MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


class DevWorkspaceService:
    """Create/edit/read scripts & files and execute commands in a safe local workspace."""

    def __init__(self, workspace: Path | None = None) -> None:
        self._workspace = workspace.resolve() if workspace is not None else None

    def get_workspace(self) -> Path:
        return self._workspace if self._workspace is not None else default_workspace_dir()

    async def list_files(
        self, path: str = "", *, pattern: str = "", limit: int = 80
    ) -> dict[str, Any]:
        ws = self.get_workspace()
        target = _resolve_target_path(path, workspace=ws, create_workspace=not path.strip())
        if not target.exists():
            raise ValueError(f"Folder tidak ditemukan: {target}")
        if not target.is_dir():
            raise ValueError(f"Path bukan folder: {target}")

        max_items = max(1, min(int(limit or 80), 200))
        needle = (pattern or "").strip().lower()

        def _scan() -> list[dict[str, Any]]:
            entries: list[dict[str, Any]] = []
            for root, dirs, files in os.walk(target):
                dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
                rel_root = Path(root).relative_to(target)
                for fname in sorted(files):
                    if needle and needle not in fname.lower():
                        continue
                    full = Path(root) / fname
                    rel = fname if str(rel_root) == "." else str(rel_root / fname)
                    try:
                        size = full.stat().st_size
                    except OSError:
                        size = 0
                    entries.append({"path": rel.replace("\\", "/"), "size_bytes": size})
                    if len(entries) >= max_items:
                        return entries
            return entries

        items = await asyncio.to_thread(_scan)
        return {
            "status": "success",
            "directory": str(target),
            "count": len(items),
            "files": items,
        }

    async def read_file(
        self, path: str, *, start_line: int = 1, end_line: int = 80
    ) -> dict[str, Any]:
        raw = (path or "").strip()
        if not raw:
            raise ValueError("Path file tidak boleh kosong.")
        target = _resolve_target_path(raw, workspace=self.get_workspace())
        if not target.is_file():
            raise ValueError(f"File tidak ditemukan: {target}")

        start = max(1, int(start_line or 1))
        end = max(start, min(int(end_line or (start + 79)), start + 149))

        def _read() -> tuple[int, str]:
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
            selected = lines[start - 1 : end]
            numbered = [f"{start + idx}: {line}" for idx, line in enumerate(selected)]
            return len(lines), _truncate_text("\n".join(numbered), limit=2800)

        total_lines, content = await asyncio.to_thread(_read)
        return {
            "status": "success",
            "path": str(target),
            "total_lines": total_lines,
            "start_line": start,
            "end_line": min(end, total_lines),
            "content": content,
        }

    async def write_file(
        self, path: str, content: str, *, overwrite: bool = True
    ) -> dict[str, Any]:
        raw = (path or "").strip()
        if not raw:
            raise ValueError("Path file tidak boleh kosong.")
        data = content if content is not None else ""
        encoded = data.encode("utf-8")
        if len(encoded) > _MAX_WRITE_BYTES:
            raise ValueError(f"Ukuran file melebihi batas {_MAX_WRITE_BYTES // 1024} KB.")

        ws = self.get_workspace()
        target = _resolve_target_path(raw, workspace=ws, create_workspace=True)
        if target.exists() and not overwrite:
            raise ValueError(f"File sudah ada dan overwrite=false: {target}")

        def _write() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(data, encoding="utf-8")

        await asyncio.to_thread(_write)
        return {
            "status": "success",
            "path": str(target),
            "bytes": len(encoded),
            "lines": len(data.splitlines()),
        }

    async def edit_file(
        self,
        path: str,
        old_text: str,
        new_text: str,
        *,
        replace_all: bool = False,
    ) -> dict[str, Any]:
        raw = (path or "").strip()
        if not raw:
            raise ValueError("Path file tidak boleh kosong.")
        if not old_text:
            raise ValueError("old_text tidak boleh kosong.")
        target = _resolve_target_path(raw, workspace=self.get_workspace())
        if not target.is_file():
            raise ValueError(f"File tidak ditemukan: {target}")

        def _edit() -> int:
            original = target.read_text(encoding="utf-8")
            count = original.count(old_text)
            if count == 0:
                raise ValueError("old_text tidak ditemukan di dalam file.")
            if count > 1 and not replace_all:
                raise ValueError(
                    f"old_text muncul {count} kali; buat lebih spesifik atau set replace_all=true."
                )
            updated = (
                original.replace(old_text, new_text)
                if replace_all
                else original.replace(old_text, new_text, 1)
            )
            target.write_text(updated, encoding="utf-8")
            return count if replace_all else 1

        replacements = await asyncio.to_thread(_edit)
        return {
            "status": "success",
            "path": str(target),
            "replacements": replacements,
        }

    async def run_command(
        self,
        command: str,
        *,
        cwd: str = "",
        timeout_seconds: int = 60,
    ) -> dict[str, Any]:
        cmd_raw = _validate_command(command)
        ws = self.get_workspace()
        work_dir = _resolve_target_path(cwd, workspace=ws, create_workspace=True)
        if not work_dir.is_dir():
            raise ValueError(f"Direktori kerja tidak ditemukan: {work_dir}")

        timeout = max(1, min(int(timeout_seconds or 60), 300))
        effective_cmd = _rewrite_python_executable(cmd_raw)
        cmd_preview = cmd_raw if len(cmd_raw) <= 160 else cmd_raw[:157] + "..."

        def _exec() -> dict[str, Any]:
            shell_cmd = (
                ["powershell", "-NoProfile", "-Command", effective_cmd]
                if sys.platform == "win32"
                else effective_cmd
            )
            use_shell = sys.platform != "win32"
            try:
                proc = subprocess.run(
                    shell_cmd,
                    cwd=str(work_dir),
                    shell=use_shell,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    **_SUBPROCESS_KW,
                )
                stdout_text = _truncate_text(proc.stdout or "")
                stderr_text = _truncate_text(proc.stderr or "")
                if proc.returncode != 0:
                    err_snippet = (stderr_text or stdout_text).strip().replace("\n", " ")[:240]
                    logger.warning(
                        "[dev.run_command] 命令执行失败 (exit_code=%s, cwd=%s): %s | %s",
                        proc.returncode,
                        work_dir,
                        cmd_preview,
                        err_snippet,
                    )
                return {
                    "status": "success" if proc.returncode == 0 else "error",
                    "exit_code": proc.returncode,
                    "cwd": str(work_dir),
                    "stdout": stdout_text,
                    "stderr": stderr_text,
                }
            except subprocess.TimeoutExpired as exc:
                logger.warning(
                    "[dev.run_command] 命令超时 (%ss, cwd=%s): %s",
                    timeout,
                    work_dir,
                    cmd_preview,
                )
                return {
                    "status": "timeout",
                    "exit_code": -1,
                    "cwd": str(work_dir),
                    "stdout": _truncate_text((exc.stdout or "") if isinstance(exc.stdout, str) else ""),
                    "stderr": f"Perintah melebihi batas waktu {timeout} detik.",
                }

        return await asyncio.to_thread(_exec)
