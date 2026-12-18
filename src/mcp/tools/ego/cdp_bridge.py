"""Linux Chrome DevTools Protocol (CDP) browser bridge for XiaoVox ego.* tools.

Allows Linux users to control an existing Chrome/Chromium/Brave/Edge session
(preserving cookies, logins, and DevTools inspection) without requiring Ego Lite.
Uses only aiohttp + websockets, which are already core XiaoVox dependencies.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import aiohttp
import websockets

from src.logging import get_logger

logger = get_logger()

DEFAULT_CDP_PORT = 9222
LINUX_BROWSER_CANDIDATES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "brave-browser",
    "microsoft-edge",
    "microsoft-edge-stable",
)

_SNAPSHOT_JS = r"""(() => {
  const INTERACTIVE = 'a,button,input,textarea,select,[role="button"],[role="link"],[role="textbox"],[role="tab"],[role="menuitem"],[contenteditable="true"]';
  const nodes = Array.from(document.querySelectorAll(INTERACTIVE));
  const lines = [`[p1] ${document.title || '(untitled)'} — ${location.href}`];
  let idx = 1;
  for (const el of nodes) {
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    const style = window.getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    const ref = `e${idx++}`;
    el.setAttribute('data-xiaovox-ref', ref);
    const role = el.getAttribute('role') || el.tagName.toLowerCase();
    const label = (
      el.getAttribute('aria-label') ||
      el.innerText ||
      el.getAttribute('placeholder') ||
      el.getAttribute('title') ||
      el.value ||
      ''
    ).replace(/\s+/g, ' ').trim().slice(0, 90);
    lines.push(`@${ref} ${role} "${label}"`);
    if (idx > 140) break;
  }
  const headings = Array.from(document.querySelectorAll('h1,h2,h3'))
    .map((h) => (h.innerText || '').replace(/\s+/g, ' ').trim())
    .filter(Boolean)
    .slice(0, 12);
  if (headings.length) {
    lines.push('--- Headings ---');
    for (const h of headings) lines.push(`heading "${h.slice(0, 120)}"`);
  }
  const bodyText = (document.body?.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 1200);
  if (bodyText) {
    lines.push('--- Visible Text ---');
    lines.push(bodyText);
  }
  return lines.join('\n');
})()"""


def get_cdp_base_url() -> str:
    raw = (os.environ.get("XIAOVOX_CDP_URL") or "").strip().rstrip("/")
    if raw:
        return raw
    port = os.environ.get("XIAOVOX_CDP_PORT") or str(DEFAULT_CDP_PORT)
    return f"http://127.0.0.1:{port}"


def find_linux_browser_binary() -> str | None:
    """Return path to the first installed Chromium-based browser on Linux."""
    for candidate in LINUX_BROWSER_CANDIDATES:
        found = shutil.which(candidate)
        if found:
            return found
    return None


def is_cdp_reachable_sync(base_url: str | None = None, timeout: float = 0.8) -> bool:
    """Quick synchronous probe to check whether a CDP endpoint is listening."""
    import urllib.request

    url = (base_url or get_cdp_base_url()).rstrip("/") + "/json/version"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


class LinuxCdpBrowserBridge:
    """Control an existing Chromium/Chrome/Brave/Edge session on Linux via CDP."""

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = (base_url or get_cdp_base_url()).rstrip("/")
        self._msg_id = 0

    def _next_id(self) -> int:
        self._msg_id += 1
        return self._msg_id

    async def _fetch_json(self, path: str, *, method: str = "GET") -> Any:
        url = f"{self._base_url}{path}"
        timeout = aiohttp.ClientTimeout(total=8)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.request(method, url) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def _ensure_cdp_ready(self) -> list[dict[str, Any]]:
        try:
            targets = await self._fetch_json("/json/list")
            if isinstance(targets, list):
                return [t for t in targets if t.get("type") == "page"]
        except Exception:
            pass

        browser_bin = find_linux_browser_binary()
        if not browser_bin:
            raise RuntimeError(
                "No Chromium-based browser (Chrome, Chromium, Brave, Edge) found on Linux. "
                "Install Chromium/Chrome or start your browser with --remote-debugging-port=9222."
            )

        port = self._base_url.rsplit(":", 1)[-1]
        profile_dir = Path.home() / ".local" / "share" / "xiaovox" / "chrome-cdp-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        logger.info(
            "[LinuxCDP] No active CDP endpoint on %s; launching %s with remote debugging",
            self._base_url,
            browser_bin,
        )
        subprocess.Popen(
            [
                browser_bin,
                f"--remote-debugging-port={port}",
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for _ in range(20):
            await asyncio.sleep(0.35)
            try:
                targets = await self._fetch_json("/json/list")
                if isinstance(targets, list):
                    return [t for t in targets if t.get("type") == "page"]
            except Exception:
                continue

        raise RuntimeError(
            f"Could not connect to Chrome DevTools Protocol at {self._base_url}. "
            f"Start your existing browser with: {browser_bin} --remote-debugging-port={port}"
        )

    async def _pick_target(self, page_label: str = "p1", *, new_tab: bool = False) -> dict[str, Any]:
        pages = await self._ensure_cdp_ready()
        if new_tab or not pages:
            created = await self._fetch_json("/json/new?about:blank", method="PUT")
            return created
        idx = 0
        if page_label and page_label.startswith("p") and page_label[1:].isdigit():
            idx = max(0, int(page_label[1:]) - 1)
        return pages[idx] if idx < len(pages) else pages[0]

    async def _cdp_call(
        self,
        ws_url: str,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float = 20.0,
    ) -> dict[str, Any]:
        req_id = self._next_id()
        payload = {"id": req_id, "method": method, "params": params or {}}
        async with websockets.connect(ws_url, max_size=8 * 1024 * 1024) as ws:
            await ws.send(json.dumps(payload))
            deadline = asyncio.get_running_loop().time() + timeout
            while True:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise TimeoutError(f"CDP call '{method}' timed out after {timeout}s")
                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                msg = json.loads(raw)
                if msg.get("id") == req_id:
                    if "error" in msg:
                        raise RuntimeError(f"CDP error ({method}): {msg['error']}")
                    return msg.get("result", {})

    async def _eval_js(self, ws_url: str, expression: str, *, timeout: float = 20.0) -> Any:
        result = await self._cdp_call(
            ws_url,
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
            },
            timeout=timeout,
        )
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            desc = (
                details.get("exception", {}).get("description")
                or details.get("text")
                or "JavaScript evaluation error"
            )
            raise RuntimeError(desc)
        return result.get("result", {}).get("value")

    async def list_spaces(self) -> dict[str, Any]:
        pages = await self._ensure_cdp_ready()
        return {
            "status": "success",
            "backend": "linux_cdp",
            "cdp_url": self._base_url,
            "spaces": [
                {
                    "name": "linux-cdp",
                    "pages": [
                        {
                            "label": f"p{i + 1}",
                            "title": p.get("title", ""),
                            "url": p.get("url", ""),
                        }
                        for i, p in enumerate(pages)
                    ],
                }
            ],
        }

    async def open_url(
        self,
        url: str,
        *,
        space: str = "xiaovox",
        page_label: str = "p1",
        new_tab: bool = False,
    ) -> dict[str, Any]:
        target = await self._pick_target(page_label, new_tab=new_tab)
        ws_url = target["webSocketDebuggerUrl"]
        await self._cdp_call(ws_url, "Page.enable")
        await self._cdp_call(ws_url, "Page.navigate", {"url": url})
        await asyncio.sleep(1.2)
        info = await self._eval_js(
            ws_url,
            "({ url: location.href, title: document.title })",
        ) or {}
        snap = await self._eval_js(ws_url, _SNAPSHOT_JS) or ""
        return {
            "status": "success",
            "backend": "linux_cdp",
            "space": space,
            "page_label": page_label,
            "url": info.get("url") or url,
            "title": info.get("title") or "",
            "snapshot": str(snap),
        }

    async def snapshot(
        self,
        *,
        space: str = "xiaovox",
        page_label: str = "p1",
    ) -> dict[str, Any]:
        target = await self._pick_target(page_label)
        ws_url = target["webSocketDebuggerUrl"]
        info = await self._eval_js(
            ws_url,
            "({ url: location.href, title: document.title })",
        ) or {}
        snap = await self._eval_js(ws_url, _SNAPSHOT_JS) or ""
        return {
            "status": "success",
            "backend": "linux_cdp",
            "space": space,
            "page_label": page_label,
            "url": info.get("url") or target.get("url", ""),
            "title": info.get("title") or target.get("title", ""),
            "snapshot": str(snap),
        }

    async def act(
        self,
        action: str,
        *,
        target: str = "",
        value: str = "",
        space: str = "xiaovox",
        page_label: str = "p1",
        snapshot_after: bool = True,
    ) -> dict[str, Any]:
        act_name = (action or "").strip().lower()
        page_target = await self._pick_target(page_label)
        ws_url = page_target["webSocketDebuggerUrl"]
        eval_result = None

        selector_js = (
            "function _findEl(raw) {\n"
            "  if (!raw) return null;\n"
            "  if (raw.startsWith('@')) {\n"
            "    return document.querySelector(`[data-xiaovox-ref=\"${raw.slice(1)}\"]`);\n"
            "  }\n"
            "  if (raw.startsWith('css=')) return document.querySelector(raw.slice(4));\n"
            "  if (raw.startsWith('text=')) {\n"
            "    const needle = raw.slice(5).toLowerCase();\n"
            "    return Array.from(document.querySelectorAll('a,button,input,[role=\"button\"],span,div'))\n"
            "      .find((el) => (el.innerText || el.value || '').toLowerCase().includes(needle)) || null;\n"
            "  }\n"
            "  return document.querySelector(raw);\n"
            "}\n"
        )

        if act_name == "click":
            await self._eval_js(
                ws_url,
                f"(() => {{ {selector_js} const el = _findEl({json.dumps(target)}); "
                "if (!el) throw new Error('Element not found: ' + "
                f"{json.dumps(target)}); el.scrollIntoView({{block:'center'}}); el.click(); return true; }})()",
            )
        elif act_name == "fill":
            await self._eval_js(
                ws_url,
                f"(() => {{ {selector_js} const el = _findEl({json.dumps(target)}); "
                "if (!el) throw new Error('Element not found: ' + "
                f"{json.dumps(target)}); el.focus(); el.value = {json.dumps(value)}; "
                "el.dispatchEvent(new Event('input', {bubbles:true})); "
                "el.dispatchEvent(new Event('change', {bubbles:true})); return true; }})()",
            )
        elif act_name == "press":
            key = (value or "Enter").strip()
            await self._cdp_call(ws_url, "Input.dispatchKeyEvent", {"type": "keyDown", "key": key})
            await self._cdp_call(ws_url, "Input.dispatchKeyEvent", {"type": "keyUp", "key": key})
        elif act_name == "scroll":
            parts = [int(float(p.strip())) for p in (value or "0,500").split(",") if p.strip()]
            dx = parts[0] if len(parts) > 1 else 0
            dy = parts[1] if len(parts) > 1 else (parts[0] if parts else 500)
            await self._eval_js(ws_url, f"window.scrollBy({dx}, {dy}); true;")
        elif act_name == "eval":
            eval_result = await self._eval_js(ws_url, value)
        elif act_name == "back":
            await self._eval_js(ws_url, "history.back(); true;")
        elif act_name == "forward":
            await self._eval_js(ws_url, "history.forward(); true;")
        elif act_name == "reload":
            await self._cdp_call(ws_url, "Page.reload")
        else:
            raise ValueError(f"Action '{act_name}' is not supported by Linux CDP bridge yet.")

        await asyncio.sleep(0.35)
        info = await self._eval_js(
            ws_url, "({ url: location.href, title: document.title })"
        ) or {}
        snap = await self._eval_js(ws_url, _SNAPSHOT_JS) if snapshot_after else ""
        return {
            "status": "success",
            "backend": "linux_cdp",
            "space": space,
            "page_label": page_label,
            "action": act_name,
            "url": info.get("url") or "",
            "title": info.get("title") or "",
            "eval_result": eval_result,
            "snapshot": str(snap or ""),
        }

    async def run_script(self, script: str, *, timeout_seconds: int = 45) -> dict[str, Any]:
        target = await self._pick_target("p1")
        ws_url = target["webSocketDebuggerUrl"]
        val = await self._eval_js(
            ws_url,
            f"(async () => {{\n{script}\n}})()",
            timeout=float(max(5, min(timeout_seconds, 300))),
        )
        return {
            "status": "success",
            "backend": "linux_cdp",
            "output": val,
        }

    async def guide(self) -> dict[str, Any]:
        return {
            "status": "success",
            "backend": "linux_cdp",
            "section": "linux_cdp",
            "guide": (
                "Linux CDP Browser Bridge is active.\n"
                f"- Endpoint: {self._base_url} (override with XIAOVOX_CDP_URL or XIAOVOX_CDP_PORT)\n"
                "- To reuse your existing Chrome/Chromium/Brave/Edge session & cookies, start it with:\n"
                "    google-chrome --remote-debugging-port=9222\n"
                "- Supports ego.open, ego.snapshot, ego.act (click/fill/press/scroll/eval/back/forward/reload), "
                "ego.spaces, and ego.run_script (full DevTools Runtime.evaluate)."
            ),
        }
