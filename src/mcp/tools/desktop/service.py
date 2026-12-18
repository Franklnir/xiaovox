"""Universal desktop GUI control service (Windows UIA + pynput + file opener)."""

from __future__ import annotations

import asyncio
import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import psutil

from src.logging import get_logger

logger = get_logger()

# Interactive Windows UI Automation ControlType IDs
_INTERACTIVE_CONTROL_TYPES: dict[int, str] = {
    50000: "Button",
    50002: "CheckBox",
    50003: "ComboBox",
    50004: "Edit",
    50005: "Hyperlink",
    50007: "ListItem",
    50009: "Menu",
    50010: "MenuBar",
    50011: "MenuItem",
    50013: "RadioButton",
    50019: "TabItem",
    50021: "ToolBar",
    50024: "TreeItem",
    50030: "Document",
    50031: "SplitButton",
}


def _special_key_map():
    from pynput.keyboard import Key

    mapping = {
        "ctrl": Key.ctrl_l,
        "control": Key.ctrl_l,
        "alt": Key.alt_l,
        "shift": Key.shift,
        "win": Key.cmd,
        "cmd": Key.cmd,
        "super": Key.cmd,
        "enter": Key.enter,
        "return": Key.enter,
        "esc": Key.esc,
        "escape": Key.esc,
        "tab": Key.tab,
        "space": Key.space,
        "backspace": Key.backspace,
        "delete": Key.delete,
        "del": Key.delete,
        "home": Key.home,
        "end": Key.end,
        "pageup": Key.page_up,
        "page_up": Key.page_up,
        "pagedown": Key.page_down,
        "page_down": Key.page_down,
        "up": Key.up,
        "down": Key.down,
        "left": Key.left,
        "right": Key.right,
        "insert": Key.insert,
        "caps_lock": Key.caps_lock,
    }
    for idx in range(1, 13):
        fn = getattr(Key, f"f{idx}", None)
        if fn is not None:
            mapping[f"f{idx}"] = fn
    return mapping


def _parse_hotkey_tokens(keys: str) -> list[Any]:
    from pynput.keyboard import KeyCode

    raw = (keys or "").strip()
    if not raw:
        raise ValueError("Kombinasi tombol tidak boleh kosong.")
    specials = _special_key_map()
    parsed: list[Any] = []
    for part in raw.replace("-", "+").split("+"):
        token = part.strip().lower()
        if not token:
            continue
        if token in specials:
            parsed.append(specials[token])
        elif len(token) == 1:
            parsed.append(KeyCode.from_char(token))
        else:
            raise ValueError(f"Tombol tidak dikenal: {part}")
    if not parsed:
        raise ValueError("Tidak ada tombol valid untuk dijalankan.")
    return parsed


def _get_process_name(pid: int) -> str:
    try:
        return psutil.Process(pid).name()
    except Exception:
        return ""


def _enum_windows_win32() -> list[dict[str, Any]]:
    import win32gui
    import win32process

    fg_hwnd = win32gui.GetForegroundWindow()
    results: list[dict[str, Any]] = []

    def _cb(hwnd: int, _extra: Any) -> None:
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        if not title:
            return
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        except Exception:
            return
        width = right - left
        height = bottom - top
        if width < 40 or height < 40:
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            pid = 0
        results.append(
            {
                "hwnd": int(hwnd),
                "title": title,
                "process_name": _get_process_name(pid) if pid else "",
                "pid": int(pid),
                "is_foreground": hwnd == fg_hwnd,
                "x": int(left),
                "y": int(top),
                "width": int(width),
                "height": int(height),
            }
        )

    win32gui.EnumWindows(_cb, None)
    return results


def _find_window_win32(app_or_title: str) -> dict[str, Any]:
    needle = (app_or_title or "").strip().lower()
    if not needle:
        raise ValueError("Nama aplikasi atau judul jendela tidak boleh kosong.")
    windows = _enum_windows_win32()
    # Prefer exact process stem or exact title, then substring match
    for win in windows:
        proc_stem = Path(win["process_name"]).stem.lower()
        if proc_stem == needle or win["title"].lower() == needle:
            return win
    for win in windows:
        if needle in win["title"].lower() or needle in win["process_name"].lower():
            return win
    raise ValueError(f"Jendela '{app_or_title}' tidak ditemukan sedang terbuka.")


def _focus_hwnd_win32(hwnd: int) -> None:
    import win32api
    import win32con
    import win32gui
    import win32process

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)

    fg = win32gui.GetForegroundWindow()
    if fg == hwnd:
        return

    fg_tid = win32process.GetWindowThreadProcessId(fg)[0] if fg else 0
    cur_tid = win32api.GetCurrentThreadId()
    attached = False
    try:
        if fg_tid and fg_tid != cur_tid:
            win32process.AttachThreadInput(cur_tid, fg_tid, True)
            attached = True
        win32gui.BringWindowToTop(hwnd)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        # Alt-tap fallback bypasses Windows foreground lock
        try:
            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
    finally:
        if attached:
            try:
                win32process.AttachThreadInput(cur_tid, fg_tid, False)
            except Exception:
                pass


def _inspect_uia_win32(
    hwnd: int, *, query: str = "", limit: int = 40
) -> list[dict[str, Any]]:
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    try:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import (
            CUIAutomation,
            IUIAutomation,
            TreeScope_Descendants,
        )

        uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
        root = uia.ElementFromHandle(hwnd)
        arr = root.FindAll(TreeScope_Descendants, uia.CreateTrueCondition())
        needle = (query or "").strip().lower()
        found: list[dict[str, Any]] = []
        seen: set[tuple[str, str, int, int]] = set()
        max_scan = min(arr.Length, 1200)

        for idx in range(max_scan):
            item = arr.GetElement(idx)
            try:
                ct = int(item.CurrentControlType)
                if ct not in _INTERACTIVE_CONTROL_TYPES:
                    continue
                name = (item.CurrentName or "").strip()
                if not name:
                    continue
                if needle and needle not in name.lower():
                    continue
                rect = item.CurrentBoundingRectangle
                w = int(rect.right - rect.left)
                h = int(rect.bottom - rect.top)
                if w <= 2 or h <= 2:
                    continue
                cx = int((rect.left + rect.right) // 2)
                cy = int((rect.top + rect.bottom) // 2)
                if cx < -100 or cy < -100:
                    continue
                kind = _INTERACTIVE_CONTROL_TYPES[ct]
                sig = (name, kind, cx // 4, cy // 4)
                if sig in seen:
                    continue
                seen.add(sig)
                found.append(
                    {
                        "name": name,
                        "type": kind,
                        "x": cx,
                        "y": cy,
                        "width": w,
                        "height": h,
                    }
                )
                if len(found) >= limit:
                    break
            except Exception:
                continue
        return found
    finally:
        comtypes.CoUninitialize()


def _send_hotkey_sync(keys: str) -> None:
    from pynput.keyboard import Controller

    parsed = _parse_hotkey_tokens(keys)
    kb = Controller()
    modifiers = parsed[:-1]
    main_key = parsed[-1]
    try:
        for mod in modifiers:
            kb.press(mod)
        kb.press(main_key)
        time.sleep(0.03)
        kb.release(main_key)
    finally:
        for mod in reversed(modifiers):
            try:
                kb.release(mod)
            except Exception:
                pass


def _click_xy_sync(x: int, y: int, button: str = "left") -> None:
    from pynput.mouse import Button, Controller

    mouse = Controller()
    mouse.position = (int(x), int(y))
    time.sleep(0.03)
    btn_mode = (button or "left").strip().lower()
    if btn_mode == "right":
        mouse.click(Button.right, 1)
    elif btn_mode == "double":
        mouse.click(Button.left, 2)
    else:
        mouse.click(Button.left, 1)


def _scroll_xy_sync(
    x: int, y: int, *, dx: int = 0, dy: int = -3
) -> tuple[int, int]:
    from pynput.mouse import Controller

    mouse = Controller()
    if x != -99999 and y != -99999:
        mouse.position = (int(x), int(y))
        time.sleep(0.02)
    cur_x, cur_y = mouse.position
    mouse.scroll(int(dx), int(dy))
    return int(cur_x), int(cur_y)


def _drag_xy_sync(
    from_x: int,
    from_y: int,
    to_x: int,
    to_y: int,
    *,
    button: str = "left",
    duration_ms: int = 250,
    should_abort=None,
) -> tuple[int, int]:
    from pynput.mouse import Button, Controller

    mouse = Controller()
    btn = Button.right if (button or "left").strip().lower() == "right" else Button.left
    fx, fy, tx, ty = int(from_x), int(from_y), int(to_x), int(to_y)
    steps = max(4, min(40, int(duration_ms) // 15))
    mouse.position = (fx, fy)
    time.sleep(0.03)
    mouse.press(btn)
    try:
        for idx in range(1, steps + 1):
            if callable(should_abort) and should_abort():
                break
            frac = idx / steps
            nx = round(fx + (tx - fx) * frac)
            ny = round(fy + (ty - fy) * frac)
            mouse.position = (nx, ny)
            time.sleep(max(0.005, (duration_ms / 1000.0) / steps))
    finally:
        mouse.release(btn)
    cur_x, cur_y = mouse.position
    return int(cur_x), int(cur_y)


def _get_cursor_pos_sync() -> tuple[int, int] | None:
    try:
        from pynput.mouse import Controller

        pos = Controller().position
        return int(pos[0]), int(pos[1])
    except Exception:
        return None


class _TakeoverGuard:
    """DeskDive-style physical Esc double-tap & mouse takeover emergency abort."""

    _MOUSE_DEADBAND_PX = 60.0
    _TRACKING_WINDOW_SEC = 8.0
    _ESC_DOUBLE_TAP_SEC = 0.8

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._aborted = False
        self._reason = ""
        self._last_agent_pos: tuple[int, int] | None = None
        self._last_agent_at: float = 0.0
        self._last_esc_at: float = 0.0
        self._listener = None
        self._listener_started = False

    def ensure_esc_listener(self) -> None:
        with self._lock:
            if self._listener_started:
                return
            self._listener_started = True
        try:
            from pynput import keyboard

            def _on_press(key) -> None:
                if key == keyboard.Key.esc:
                    now = time.monotonic()
                    with self._lock:
                        if (now - self._last_esc_at) <= self._ESC_DOUBLE_TAP_SEC:
                            self._aborted = True
                            self._reason = "pengguna menekan Esc 2x"
                        self._last_esc_at = now

            listener = keyboard.Listener(on_press=_on_press)
            listener.daemon = True
            listener.start()
            with self._lock:
                self._listener = listener
        except Exception as exc:
            logger.debug("Takeover Esc listener unavailable: %s", exc)

    def check(self, cursor_pos: tuple[int, int] | None = None) -> tuple[bool, str]:
        """Return (allowed, reason_if_blocked)."""
        with self._lock:
            if self._aborted:
                return False, self._reason or "dihentikan oleh pengguna"
            if (
                self._last_agent_pos is not None
                and cursor_pos is not None
                and (time.monotonic() - self._last_agent_at) <= self._TRACKING_WINDOW_SEC
            ):
                dist = math.hypot(
                    cursor_pos[0] - self._last_agent_pos[0],
                    cursor_pos[1] - self._last_agent_pos[1],
                )
                if dist > self._MOUSE_DEADBAND_PX:
                    self._aborted = True
                    self._reason = "mouse fisik digerakkan pengguna"
                    return False, self._reason
        return True, ""

    def record_agent_pointer(self, pos: tuple[int, int] | None) -> None:
        if pos is None:
            return
        with self._lock:
            self._last_agent_pos = (int(pos[0]), int(pos[1]))
            self._last_agent_at = time.monotonic()

    def clear_pointer_tracking(self) -> None:
        with self._lock:
            self._last_agent_pos = None
            self._last_agent_at = 0.0

    def reset(self) -> None:
        with self._lock:
            self._aborted = False
            self._reason = ""
            self._last_agent_pos = None
            self._last_agent_at = 0.0
            self._last_esc_at = 0.0

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {"aborted": self._aborted, "reason": self._reason}


def _type_text_sync(
    text: str, *, press_enter: bool = False, clear_first: bool = False
) -> None:
    if clear_first:
        _send_hotkey_sync("ctrl+a")
        time.sleep(0.03)
        _send_hotkey_sync("backspace")
        time.sleep(0.03)

    if text:
        pasted = False
        try:
            import pyperclip

            prev = None
            try:
                prev = pyperclip.paste()
            except Exception:
                prev = None
            pyperclip.copy(text)
            time.sleep(0.03)
            _send_hotkey_sync("ctrl+v")
            time.sleep(0.06)
            if prev is not None:
                try:
                    pyperclip.copy(prev)
                except Exception:
                    pass
            pasted = True
        except Exception:
            pasted = False

        if not pasted:
            from pynput.keyboard import Controller

            Controller().type(text)

    if press_enter:
        time.sleep(0.03)
        _send_hotkey_sync("enter")


class DesktopControlService:
    """Controls any desktop application window via UIA, keyboard, mouse, and file launch."""

    def __init__(self, *, enable_esc_listener: bool = True) -> None:
        self._guard = _TakeoverGuard()
        self._enable_esc_listener = enable_esc_listener

    def _preflight_guard(self, *, check_mouse: bool = True) -> dict[str, Any] | None:
        if self._enable_esc_listener:
            self._guard.ensure_esc_listener()
        pos = _get_cursor_pos_sync() if check_mouse else None
        allowed, reason = self._guard.check(pos)
        if not allowed:
            return {
                "status": "aborted_by_user",
                "aborted_by_user": True,
                "reason": reason,
                "message": (
                    f"Kontrol desktop dihentikan otomatis ({reason}). "
                    "Panggil desktop.reset_safety jika pengguna meminta melanjutkan."
                ),
            }
        return None

    async def reset_safety(self) -> dict[str, Any]:
        self._guard.reset()
        return {
            "status": "success",
            "aborted": False,
            "message": "Guard keamanan desktop direset dan siap digunakan kembali.",
        }

    async def list_windows(self, filter_text: str = "") -> dict[str, Any]:
        if sys.platform != "win32":
            return {
                "status": "error",
                "message": "desktop.list_windows saat ini baru mendukung Windows.",
            }

        def _run() -> dict[str, Any]:
            needle = (filter_text or "").strip().lower()
            wins = _enum_windows_win32()
            if needle:
                wins = [
                    w
                    for w in wins
                    if needle in w["title"].lower()
                    or needle in w["process_name"].lower()
                ]
            return {
                "status": "success",
                "count": len(wins),
                "windows": wins[:30],
                "safety": self._guard.status(),
            }

        return await asyncio.to_thread(_run)

    async def wait_window(
        self, app_or_title: str, *, timeout_seconds: int = 10
    ) -> dict[str, Any]:
        if sys.platform != "win32":
            return {
                "status": "error",
                "message": "desktop.wait_window saat ini baru mendukung Windows.",
            }
        needle = (app_or_title or "").strip()
        if not needle:
            raise ValueError("Nama aplikasi atau judul jendela tidak boleh kosong.")
        deadline = time.monotonic() + max(1, min(int(timeout_seconds or 10), 30))
        while True:
            try:
                win = await asyncio.to_thread(_find_window_win32, needle)
                await asyncio.to_thread(_focus_hwnd_win32, win["hwnd"])
                return {
                    "status": "success",
                    "title": win["title"],
                    "process_name": win["process_name"],
                    "hwnd": win["hwnd"],
                }
            except ValueError:
                if time.monotonic() >= deadline:
                    return {
                        "status": "timeout",
                        "message": f"Jendela '{needle}' belum muncul dalam {timeout_seconds} detik.",
                    }
                await asyncio.sleep(0.35)

    async def focus_window(self, app_or_title: str) -> dict[str, Any]:
        if sys.platform != "win32":
            return {
                "status": "error",
                "message": "desktop.focus_window saat ini baru mendukung Windows.",
            }

        def _run() -> dict[str, Any]:
            win = _find_window_win32(app_or_title)
            _focus_hwnd_win32(win["hwnd"])
            return {
                "status": "success",
                "title": win["title"],
                "process_name": win["process_name"],
                "hwnd": win["hwnd"],
            }

        return await asyncio.to_thread(_run)

    async def inspect_ui(
        self, *, window: str = "", query: str = "", limit: int = 35
    ) -> dict[str, Any]:
        if sys.platform != "win32":
            return {
                "status": "error",
                "message": "desktop.inspect_ui saat ini baru mendukung Windows.",
            }

        max_items = max(1, min(int(limit or 35), 80))

        def _run() -> dict[str, Any]:
            import win32gui

            if window.strip():
                win = _find_window_win32(window)
                hwnd = win["hwnd"]
                title = win["title"]
            else:
                hwnd = win32gui.GetForegroundWindow()
                title = (win32gui.GetWindowText(hwnd) or "").strip()
            if not hwnd:
                raise ValueError("Tidak ada jendela aktif untuk diperiksa.")
            elements = _inspect_uia_win32(hwnd, query=query, limit=max_items)
            return {
                "status": "success",
                "window_title": title,
                "count": len(elements),
                "elements": elements,
            }

        return await asyncio.to_thread(_run)

    async def click(
        self,
        *,
        target: str = "",
        x: int = -99999,
        y: int = -99999,
        button: str = "left",
        window: str = "",
    ) -> dict[str, Any]:
        blocked = self._preflight_guard()
        if blocked is not None:
            return blocked

        def _run() -> dict[str, Any]:
            if sys.platform == "win32" and window.strip():
                win = _find_window_win32(window)
                _focus_hwnd_win32(win["hwnd"])
                time.sleep(0.08)
                target_hwnd = win["hwnd"]
            elif sys.platform == "win32" and target.strip():
                try:
                    import win32gui

                    target_hwnd = win32gui.GetForegroundWindow()
                except ImportError:
                    target_hwnd = 0
            else:
                target_hwnd = 0

            clicked_name = ""
            cx, cy = int(x), int(y)
            if target.strip():
                if sys.platform != "win32":
                    raise ValueError("Klik berdasarkan nama elemen hanya tersedia di Windows.")
                matches = _inspect_uia_win32(target_hwnd, query=target.strip(), limit=20)
                if not matches:
                    time.sleep(0.15)
                    matches = _inspect_uia_win32(target_hwnd, query=target.strip(), limit=20)
                if not matches:
                    from difflib import SequenceMatcher

                    visible = _inspect_uia_win32(target_hwnd, query="", limit=25)
                    needle_low = target.strip().lower()
                    ranked = sorted(
                        visible,
                        key=lambda el: SequenceMatcher(
                            None, needle_low, el.get("name", "").lower(), autojunk=False
                        ).ratio(),
                        reverse=True,
                    )[:8]
                    return {
                        "status": "error",
                        "message": f"Elemen UI '{target}' tidak ditemukan.",
                        "suggested_elements": [
                            {"name": e["name"], "type": e["type"], "x": e["x"], "y": e["y"]}
                            for e in ranked
                        ],
                    }
                exact = [
                    m for m in matches if m["name"].lower() == target.strip().lower()
                ]
                chosen = exact[0] if exact else matches[0]
                cx, cy = chosen["x"], chosen["y"]
                clicked_name = chosen["name"]

            if not target.strip() and (cx == -99999 or cy == -99999):
                raise ValueError(
                    "Berikan nama elemen 'target' atau koordinat (x, y) yang valid."
                )

            _click_xy_sync(cx, cy, button=button)
            self._guard.record_agent_pointer((cx, cy))
            return {
                "status": "success",
                "clicked": clicked_name or f"({cx}, {cy})",
                "x": cx,
                "y": cy,
                "button": button,
            }

        return await asyncio.to_thread(_run)

    async def scroll(
        self,
        *,
        dy: int = -3,
        dx: int = 0,
        x: int = -99999,
        y: int = -99999,
        window: str = "",
    ) -> dict[str, Any]:
        blocked = self._preflight_guard()
        if blocked is not None:
            return blocked

        if window.strip() and sys.platform == "win32":
            await self.focus_window(window)
            await asyncio.sleep(0.06)

        pos = await asyncio.to_thread(_scroll_xy_sync, x, y, dx=dx, dy=dy)
        self._guard.record_agent_pointer(pos)
        return {"status": "success", "dx": int(dx), "dy": int(dy), "x": pos[0], "y": pos[1]}

    async def drag(
        self,
        from_x: int,
        from_y: int,
        to_x: int,
        to_y: int,
        *,
        button: str = "left",
        duration_ms: int = 250,
        window: str = "",
    ) -> dict[str, Any]:
        blocked = self._preflight_guard()
        if blocked is not None:
            return blocked

        if window.strip() and sys.platform == "win32":
            await self.focus_window(window)
            await asyncio.sleep(0.06)

        pos = await asyncio.to_thread(
            _drag_xy_sync,
            from_x,
            from_y,
            to_x,
            to_y,
            button=button,
            duration_ms=duration_ms,
            should_abort=lambda: self._guard.status()["aborted"],
        )
        self._guard.record_agent_pointer(pos)
        if self._guard.status()["aborted"]:
            return self._preflight_guard(check_mouse=False) or {"status": "aborted_by_user"}
        return {
            "status": "success",
            "from": [int(from_x), int(from_y)],
            "to": [int(to_x), int(to_y)],
            "button": button,
        }

    async def type_text(
        self,
        text: str,
        *,
        target: str = "",
        window: str = "",
        press_enter: bool = False,
        clear_first: bool = False,
    ) -> dict[str, Any]:
        blocked = self._preflight_guard()
        if blocked is not None:
            return blocked

        if target.strip():
            click_res = await self.click(target=target, window=window)
            if click_res.get("status") != "success":
                return click_res
            await asyncio.sleep(0.05)
        elif window.strip() and sys.platform == "win32":
            await self.focus_window(window)
            await asyncio.sleep(0.06)

        await asyncio.to_thread(
            _type_text_sync, text, press_enter=press_enter, clear_first=clear_first
        )
        return {
            "status": "success",
            "typed_length": len(text),
            "press_enter": press_enter,
        }

    async def hotkey(self, keys: str, *, window: str = "") -> dict[str, Any]:
        blocked = self._preflight_guard()
        if blocked is not None:
            return blocked

        if window.strip() and sys.platform == "win32":
            await self.focus_window(window)
            await asyncio.sleep(0.06)
        await asyncio.to_thread(_send_hotkey_sync, keys)
        return {"status": "success", "keys": keys}

    async def open_file(self, path: str, *, app_name: str = "") -> dict[str, Any]:
        raw = (path or "").strip()
        if not raw:
            raise ValueError("Path file atau URL tidak boleh kosong.")

        def _run() -> dict[str, Any]:
            if raw.lower().startswith(("http://", "https://")):
                target = raw
            else:
                expanded = os.path.expandvars(os.path.expanduser(raw))
                resolved = Path(expanded)
                if not resolved.is_absolute():
                    desktop_cand = Path.home() / "Desktop" / resolved
                    docs_cand = Path.home() / "Documents" / resolved
                    if resolved.exists():
                        resolved = resolved.resolve()
                    elif desktop_cand.exists():
                        resolved = desktop_cand.resolve()
                    elif docs_cand.exists():
                        resolved = docs_cand.resolve()
                if not resolved.exists():
                    raise ValueError(f"File atau folder tidak ditemukan: {raw}")
                target = str(resolved)

            if sys.platform == "win32":
                if app_name.strip():
                    from src.mcp.tools.app.utils import find_best_matching_app

                    matched = find_best_matching_app(app_name.strip(), "Windows")
                    if matched and matched.get("path"):
                        subprocess.Popen(
                            [matched["path"], target],
                            creationflags=subprocess.DETACHED_PROCESS
                            | subprocess.CREATE_NEW_PROCESS_GROUP,
                        )
                        return {
                            "status": "success",
                            "opened": target,
                            "app": matched.get("display_name") or app_name,
                        }
                os.startfile(target)
                return {"status": "success", "opened": target}

            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, target])
            return {"status": "success", "opened": target}

        return await asyncio.to_thread(_run)

    async def clipboard(self, action: str = "get", *, text: str = "") -> dict[str, Any]:
        """Read or write desktop clipboard text."""
        act = (action or "get").strip().lower()
        if act not in ("get", "set"):
            raise ValueError("action must be 'get' or 'set'.")

        def _run() -> dict[str, Any]:
            if sys.platform == "win32":
                if act == "get":
                    proc = subprocess.run(
                        ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=10,
                    )
                    content = (proc.stdout or "").rstrip("\r\n")
                    return {"status": "success", "action": "get", "text": content, "length": len(content)}
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
                    input=text,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=10,
                )
                if proc.returncode != 0:
                    raise RuntimeError((proc.stderr or "Set-Clipboard failed").strip())
                return {"status": "success", "action": "set", "length": len(text)}

            if sys.platform == "darwin":
                if act == "get":
                    out = subprocess.check_output(["pbpaste"], text=True, timeout=10)
                    return {"status": "success", "action": "get", "text": out, "length": len(out)}
                subprocess.run(["pbcopy"], input=text, text=True, check=True, timeout=10)
                return {"status": "success", "action": "set", "length": len(text)}

            if act == "get":
                for cmd in (["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "--clipboard", "--output"]):
                    try:
                        out = subprocess.check_output(cmd, text=True, timeout=10)
                        return {"status": "success", "action": "get", "text": out, "length": len(out)}
                    except Exception:
                        continue
                raise RuntimeError("No clipboard utility found (install wl-clipboard, xclip, or xsel).")
            for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard", "-i"], ["xsel", "--clipboard", "--input"]):
                try:
                    subprocess.run(cmd, input=text, text=True, check=True, timeout=10)
                    return {"status": "success", "action": "set", "length": len(text)}
                except Exception:
                    continue
            raise RuntimeError("No clipboard utility found (install wl-clipboard, xclip, or xsel).")

        return await asyncio.to_thread(_run)

    async def system_info(self) -> dict[str, Any]:
        """Return OS, CPU, RAM, disk, and battery status."""
        import platform
        import shutil

        def _run() -> dict[str, Any]:
            info: dict[str, Any] = {
                "status": "success",
                "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
                "cpu_count": os.cpu_count() or 1,
            }
            disk = shutil.disk_usage(str(Path.home().anchor or "/"))
            info["disk_total_gb"] = round(disk.total / (1024**3), 1)
            info["disk_free_gb"] = round(disk.free / (1024**3), 1)
            info["disk_used_percent"] = round((disk.used / disk.total) * 100, 1) if disk.total else 0.0

            try:
                import psutil  # type: ignore

                info["cpu_percent"] = psutil.cpu_percent(interval=0.15)
                vm = psutil.virtual_memory()
                info["ram_total_gb"] = round(vm.total / (1024**3), 1)
                info["ram_used_gb"] = round(vm.used / (1024**3), 1)
                info["ram_percent"] = vm.percent
                batt = psutil.sensors_battery()
                if batt is not None:
                    info["battery_percent"] = round(batt.percent, 1)
                    info["ac_plugged"] = bool(batt.power_plugged)
            except Exception:
                if sys.platform == "win32":
                    import ctypes

                    class _PowerStatus(ctypes.Structure):
                        _fields_ = [
                            ("ACLineStatus", ctypes.c_byte),
                            ("BatteryFlag", ctypes.c_byte),
                            ("BatteryLifePercent", ctypes.c_byte),
                            ("SystemStatusFlag", ctypes.c_byte),
                            ("BatteryLifeTime", ctypes.c_ulong),
                            ("BatteryFullLifeTime", ctypes.c_ulong),
                        ]

                    ps = _PowerStatus()
                    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(ps)):
                        if ps.BatteryLifePercent <= 100:
                            info["battery_percent"] = int(ps.BatteryLifePercent)
                        info["ac_plugged"] = ps.ACLineStatus == 1
            return info

        return await asyncio.to_thread(_run)

    @staticmethod
    def _find_win32_hwnd(title_filter: str) -> tuple[int, str] | None:
        import ctypes

        needle = (title_filter or "").strip().lower()
        if not needle:
            return None
        user32 = ctypes.windll.user32
        matches: list[tuple[int, str]] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if needle in title.lower():
                matches.append((int(hwnd), title))
            return True

        user32.EnumWindows(_enum_cb, 0)
        return matches[0] if matches else None

    async def set_window_state(self, window: str, state: str) -> dict[str, Any]:
        """Change a window state: minimize, maximize, restore, snap_left, snap_right, or close."""
        target = (window or "").strip()
        st = (state or "").strip().lower()
        allowed = ("minimize", "maximize", "restore", "snap_left", "snap_right", "close")
        if st not in allowed:
            raise ValueError(f"state must be one of: {', '.join(allowed)}")
        if not target:
            raise ValueError("window title filter is required.")

        def _run() -> dict[str, Any]:
            if sys.platform != "win32":
                raise RuntimeError("set_window_state currently supports Windows desktop sessions.")
            import ctypes

            found = self._find_win32_hwnd(target)
            if not found:
                raise ValueError(f"Window not found matching: {target}")
            hwnd, title = found
            user32 = ctypes.windll.user32
            if st == "minimize":
                user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
            elif st == "maximize":
                user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
            elif st == "restore":
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            elif st == "close":
                user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
            elif st in ("snap_left", "snap_right"):
                class _Rect(ctypes.Structure):
                    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

                work = _Rect()
                user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0)  # SPI_GETWORKAREA
                w = (work.right - work.left) // 2
                h = work.bottom - work.top
                x = work.left if st == "snap_left" else work.left + w
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                user32.MoveWindow(hwnd, x, work.top, w, h, True)
            return {"status": "success", "window": title, "state": st}

        return await asyncio.to_thread(_run)

    async def resize_move_window(
        self,
        window: str,
        *,
        x: int = -99999,
        y: int = -99999,
        width: int = -99999,
        height: int = -99999,
    ) -> dict[str, Any]:
        """Move and/or resize a top-level window matching title filter."""
        target = (window or "").strip()
        if not target:
            raise ValueError("window title filter is required.")

        def _run() -> dict[str, Any]:
            if sys.platform != "win32":
                raise RuntimeError("resize_move_window currently supports Windows desktop sessions.")
            import ctypes

            found = self._find_win32_hwnd(target)
            if not found:
                raise ValueError(f"Window not found matching: {target}")
            hwnd, title = found
            user32 = ctypes.windll.user32

            class _Rect(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

            rect = _Rect()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            new_x = rect.left if x <= -99990 else int(x)
            new_y = rect.top if y <= -99990 else int(y)
            new_w = (rect.right - rect.left) if width <= 0 else int(width)
            new_h = (rect.bottom - rect.top) if height <= 0 else int(height)
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.MoveWindow(hwnd, new_x, new_y, new_w, new_h, True)
            return {"status": "success", "window": title, "x": new_x, "y": new_y, "width": new_w, "height": new_h}

        return await asyncio.to_thread(_run)

    async def lock_screen(self) -> dict[str, Any]:
        """Lock the desktop session immediately."""

        def _run() -> dict[str, Any]:
            if sys.platform == "win32":
                import ctypes

                ok = bool(ctypes.windll.user32.LockWorkStation())
                if not ok:
                    raise RuntimeError("LockWorkStation failed.")
                return {"status": "success", "action": "lock_screen"}
            if sys.platform == "darwin":
                subprocess.run(["pmset", "displaysleepnow"], check=True, timeout=10)
                return {"status": "success", "action": "lock_screen"}
            subprocess.run(["loginctl", "lock-session"], check=True, timeout=10)
            return {"status": "success", "action": "lock_screen"}

        return await asyncio.to_thread(_run)

    async def notify(self, title: str, message: str) -> dict[str, Any]:
        """Send a native desktop notification."""
        clean_title = (title or "XiaoVox").strip()
        clean_msg = (message or "").strip()
        if not clean_msg:
            raise ValueError("Notification message cannot be empty.")

        def _run() -> dict[str, Any]:
            if sys.platform == "win32":
                safe_t = clean_title.replace("'", "''")
                safe_m = clean_msg.replace("'", "''")
                ps = (
                    "Add-Type -AssemblyName System.Windows.Forms; "
                    "$n = New-Object System.Windows.Forms.NotifyIcon; "
                    "$n.Icon = [System.Drawing.SystemIcons]::Information; "
                    "$n.BalloonTipTitle = '" + safe_t + "'; "
                    "$n.BalloonTipText = '" + safe_m + "'; "
                    "$n.Visible = $true; $n.ShowBalloonTip(4000); "
                    "Start-Sleep -Milliseconds 300; $n.Dispose()"
                )
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps],
                    capture_output=True,
                    timeout=10,
                )
                return {"status": "success", "title": clean_title, "message": clean_msg}
            if sys.platform == "darwin":
                script = f'display notification {json.dumps(clean_msg)} with title {json.dumps(clean_title)}'
                subprocess.run(["osascript", "-e", script], check=True, timeout=10)
                return {"status": "success", "title": clean_title, "message": clean_msg}
            subprocess.run(["notify-send", clean_title, clean_msg], check=True, timeout=10)
            return {"status": "success", "title": clean_title, "message": clean_msg}

        return await asyncio.to_thread(_run)
