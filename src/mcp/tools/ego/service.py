"""Bridge between xiaovox MCP server and ego-browser (Ego Lite) Node runtime."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from src.logging import get_logger

logger = get_logger()

_SUBPROCESS_KW = (
    {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
)
_MARKER = "__XIAOVOX_EGO_RESULT__:"
_DEFAULT_SPACE = "xiaovox"
_MAX_OUTPUT_CHARS = 8000
_COMPACT_SNAPSHOT_CHARS = 3600
_INTERACTIVE_LINE_HINTS = (
    "@",
    "ref=",
    "button",
    "link",
    "textbox",
    "searchbox",
    "combobox",
    "checkbox",
    "radio",
    "menuitem",
    "heading",
    "tab ",
    "switch",
    "slider",
    "option",
)


def _compact_snapshot(snapshot: str, *, max_chars: int = _COMPACT_SNAPSHOT_CHARS) -> str:
    """Keep interactive @ref elements, headings, and text compact to prevent LLM context bloat."""
    text = (snapshot or "").strip()
    if not text:
        return ""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if len("\n".join(lines)) <= max_chars:
        return "\n".join(lines)

    kept: list[str] = []
    for idx, line in enumerate(lines):
        low = line.strip().lower()
        is_header = idx < 2 or low.startswith("[p")
        is_interactive = any(tok in low for tok in _INTERACTIVE_LINE_HINTS)
        has_quoted_text = '"' in line and len(low) <= 180
        is_container_only = low in (
            "root",
            "generic",
            "group",
            "none",
            "presentation",
            "region",
            "banner",
            "main",
            "navigation",
            "contentinfo",
            "list",
            "listitem",
        )
        if is_header or is_interactive or (has_quoted_text and not is_container_only):
            kept.append(line)

    result = "\n".join(kept if kept else lines)
    if len(result) > max_chars:
        return result[:max_chars] + "\n... [snapshot truncated for clarity; use ego.snapshot(scope='full_page') if needed]"
    return result


_SUPPORTED_ACTIONS = frozenset(
    {
        "click",
        "dblclick",
        "hover",
        "fill",
        "select",
        "press",
        "paste",
        "scroll",
        "eval",
        "back",
        "forward",
        "reload",
    }
)


def _build_action_js(
    action: str,
    *,
    target: str = "",
    value: str = "",
    wait_selector: str = "",
    wait_url: str = "",
) -> str:
    act = (action or "").strip().lower()
    if act not in _SUPPORTED_ACTIONS:
        raise ValueError(
            f"Aksi '{action}' tidak didukung. Pilih: {', '.join(sorted(_SUPPORTED_ACTIONS))}"
        )
    tgt = (target or "").strip()
    val = value or ""

    if act in ("click", "dblclick", "hover", "fill", "select") and not tgt:
        raise ValueError(
            f"Aksi '{act}' membutuhkan 'target' (@ref, text=..., css=..., atau loc=role:...)."
        )
    if act == "press" and not val.strip():
        raise ValueError("Aksi 'press' membutuhkan 'value' nama tombol (mis. Enter, Tab, Escape).")
    if act == "eval" and not val.strip():
        raise ValueError("Aksi 'eval' membutuhkan 'value' ekspresi/fungsi JS.")

    snippet = {
        "click": f"receipt = await page.click({json.dumps(tgt)});",
        "dblclick": f"receipt = await page.dblclick({json.dumps(tgt)});",
        "hover": f"receipt = await page.hover({json.dumps(tgt)});",
        "fill": f"receipt = await page.fill({json.dumps(tgt)}, {json.dumps(val)});",
        "select": f"receipt = await page.selectOption({json.dumps(tgt)}, {json.dumps(val)});",
        "press": (
            f"if ({json.dumps(tgt)}) {{ await page.focus({json.dumps(tgt)}); }}\n"
            f"await page.keyboard.press({json.dumps(val.strip())});"
        ),
        "paste": (
            f"if ({json.dumps(tgt)}) {{ await page.click({json.dumps(tgt)}); }}\n"
            f"await page.keyboard.paste({json.dumps(val)});"
        ),
        "scroll": (
            "{\n"
            f"  const parts = String({json.dumps(val or '0,500')}).split(',').map((n) => Number(n.trim()) || 0);\n"
            "  const dx = parts.length > 1 ? parts[0] : 0;\n"
            "  const dy = parts.length > 1 ? parts[1] : (parts[0] || 500);\n"
            "  await page.mouse.wheel(dx, dy, { label: 'scroll page' });\n"
            "}"
        ),
        "eval": f"evalResult = await page.evaluate((code) => eval(code), {json.dumps(val)});",
        "back": "await page.evaluate(() => history.back()); await page.waitForLoadState();",
        "forward": "await page.evaluate(() => history.forward()); await page.waitForLoadState();",
        "reload": "await page.reload();",
    }[act]

    waits = ""
    if wait_selector.strip():
        waits += f"\nawait page.waitForSelector({json.dumps(wait_selector.strip())}, {{ timeout: 10000 }});"
    if wait_url.strip():
        waits += f"\nawait page.waitForURL({json.dumps(wait_url.strip())}, {{ timeout: 10000 }});"
    return snippet + waits

_ENSURE_SPACE_JS = """
async function _ensureSpace(spaceName) {
  const spaces = await listTaskSpaces();
  const entry = spaces.find((s) => s.name === spaceName) || spaces.find((s) => String(s.id) === String(spaceName));
  if (!entry) {
    return await createTaskSpace(spaceName);
  }
  if (entry.ownership === "user") {
    return await claimTaskSpace(entry.name || entry.id);
  }
  if (entry.ownership === "agentDelegatedToUser") {
    return await takeOverTaskSpace(entry.name || entry.id);
  }
  return await useTaskSpace(entry.name || entry.id);
}
async function _pickPage(task, label) {
  const pages = await task.pages();
  const target = pages.find((p) => p.label === label);
  if (target) return target;
  if (pages.length > 0 && (!label || label === "p1")) return pages[0];
  return task.page(label || "p1");
}
"""


def _find_ego_binary() -> str:
    from src.utils.platform_support import get_ego_unsupported_reason, is_ego_lite_supported

    if not is_ego_lite_supported():
        raise RuntimeError(
            get_ego_unsupported_reason()
            or "Ego Lite browser automation is not supported on this platform."
        )
    exe = shutil.which("ego-browser")
    if exe:
        return exe
    if sys.platform == "win32":
        cand = Path.home() / ".local" / "share" / "ego" / "active_version_dir" / "ego-browser.exe"
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError(
        "Ego Lite (ego-browser) is not installed yet on this PC. "
        "Please install Ego Lite first so XiaoVox can act as your browser agent."
    )


def _run_subprocess_sync(cmd: list[str], *, timeout: int = 45) -> tuple[int, str, str]:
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


def _parse_ego_output(combined: str) -> tuple[Any | None, str, str]:
    """Extract structured JSON marker and trailing TaskSpace status line from ego-browser output."""
    lines = [line for line in combined.splitlines()]
    payload: Any | None = None
    space_status = ""
    kept_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith(_MARKER):
            raw_json = stripped[len(_MARKER) :].strip()
            try:
                payload = json.loads(raw_json)
            except json.JSONDecodeError:
                pass
            continue
        kept_lines.append(line)

    for line in reversed(kept_lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]") and (":" in s or "closed" in s):
            space_status = s
            break

    return payload, space_status, "\n".join(kept_lines).strip()


class EgoBrowserService:
    """Manage TaskSpaces, Page navigation/actions, snapshots, and JS scripts in Ego Lite."""

    def __init__(self, *, binary_path: str | None = None, memory_service=None) -> None:
        self._binary_override = binary_path
        self._cached_guide: str | None = None
        self._memory_service = memory_service
        self._cdp_bridge = None

    def _use_linux_cdp(self) -> bool:
        if self._binary_override:
            return False
        from src.utils.platform_support import get_browser_backend

        return get_browser_backend() == "cdp"

    def _get_cdp_bridge(self):
        if self._cdp_bridge is None:
            from .cdp_bridge import LinuxCdpBrowserBridge

            self._cdp_bridge = LinuxCdpBrowserBridge()
        return self._cdp_bridge

    def _get_memory(self):
        if self._memory_service is None:
            from src.mcp.tools.skills.service import SkillMemoryService

            self._memory_service = SkillMemoryService()
        return self._memory_service

    @staticmethod
    def _looks_like_explicit_url(raw: str) -> bool:
        text = (raw or "").strip()
        if not text or " " in text:
            return False
        if text.startswith(("http://", "https://", "file://", "about:")):
            return True
        if text.lower().startswith("localhost"):
            return True
        host_part = text.split("/", 1)[0].split(":", 1)[0]
        return "." in host_part and len(host_part.rsplit(".", 1)[-1]) >= 2

    def _binary(self) -> str:
        return self._binary_override or _find_ego_binary()

    async def _run_mjs(self, script_body: str, *, timeout: int = 45) -> dict[str, Any]:
        exe = self._binary()
        script_dir = Path(tempfile.gettempdir()) / "xiaovox_ego_scripts"
        script_dir.mkdir(parents=True, exist_ok=True)
        script_file = script_dir / f"ego_{uuid.uuid4().hex[:12]}.mjs"
        script_file.write_text(script_body, encoding="utf-8")
        file_uri = "file:///" + str(script_file.resolve()).replace("\\", "/")

        def _exec() -> tuple[int, str, str]:
            try:
                return _run_subprocess_sync(
                    [exe, "nodejs", "-e", f"await import('{file_uri}')"],
                    timeout=timeout,
                )
            finally:
                try:
                    script_file.unlink(missing_ok=True)
                except OSError:
                    pass

        rc, stdout, stderr = await asyncio.to_thread(_exec)
        # Note: on Windows ego-browser nodejs prints console output on stderr.
        combined = "\n".join(part for part in (stdout.strip(), stderr.strip()) if part)
        payload, space_status, raw_log = _parse_ego_output(combined)

        if rc != 0:
            return {
                "status": "error",
                "exit_code": rc,
                "space_status": space_status,
                "message": (raw_log or f"ego-browser exited with code {rc}")[-1500:],
            }
        if isinstance(payload, dict):
            if space_status and "space_status" not in payload:
                payload["space_status"] = space_status
            return payload
        return {
            "status": "success",
            "output": raw_log[:_MAX_OUTPUT_CHARS],
            "space_status": space_status,
        }

    async def guide(self, section: str = "") -> dict[str, Any]:
        if self._use_linux_cdp():
            return await self._get_cdp_bridge().guide()
        if self._cached_guide is None:
            exe = self._binary()
            rc, stdout, stderr = await asyncio.to_thread(
                _run_subprocess_sync, [exe, "skill"], timeout=15
            )
            text = (stdout or stderr).strip()
            if rc != 0 and not text:
                return {"status": "error", "message": "Gagal mengambil panduan ego-browser skill."}
            self._cached_guide = text

        guide_text = self._cached_guide
        needle = (section or "").strip().lower()
        if needle:
            chunks = guide_text.split("\n## ")
            matched = [c if i == 0 else "## " + c for i, c in enumerate(chunks) if needle in c.lower()]
            if matched:
                guide_text = "\n\n".join(matched)
        return {
            "status": "success",
            "section": section or "full",
            "guide": guide_text[:_MAX_OUTPUT_CHARS],
        }

    async def list_spaces(self) -> dict[str, Any]:
        if self._use_linux_cdp():
            return await self._get_cdp_bridge().list_spaces()
        script = (
            "const spaces = await listTaskSpaces();\n"
            f"console.log({json.dumps(_MARKER)} + JSON.stringify({{ status: 'success', spaces }}));\n"
        )
        res = await self._run_mjs(script, timeout=20)
        exe = self._binary()
        rc, out, err = await asyncio.to_thread(
            _run_subprocess_sync, [exe, "import", "list"], timeout=10
        )
        if rc == 0:
            res["importable_profiles"] = (out or err).strip()[:2000]
        return res

    async def import_profile(self, browser: str = "chrome", profile: str = "Default") -> dict[str, Any]:
        b = (browser or "").strip().lower()
        if b not in ("chrome", "edge", "brave"):
            raise ValueError("Browser harus salah satu dari: chrome, edge, brave.")
        prof = (profile or "Default").strip() or "Default"
        exe = self._binary()
        rc, out, err = await asyncio.to_thread(
            _run_subprocess_sync,
            [exe, "import", "--browser", b, "--profile", prof],
            timeout=60,
        )
        msg = (out or err).strip()
        return {
            "status": "success" if rc == 0 else "error",
            "browser": b,
            "profile": prof,
            "message": msg[:2000],
        }

    async def find_website(self, query: str, *, limit: int = 5) -> dict[str, Any]:
        mem = self._get_memory()
        return await asyncio.to_thread(mem.resolve_website_sync, query, limit=limit)

    async def open_url(
        self,
        url: str,
        *,
        space: str = _DEFAULT_SPACE,
        page_label: str = "p1",
        new_tab: bool = False,
        snapshot_scope: str = "only_within_viewport",
    ) -> dict[str, Any]:
        raw_url = (url or "").strip()
        if not raw_url:
            raise ValueError("URL atau nama website tidak boleh kosong.")

        resolved_match: dict[str, Any] | None = None
        alternatives: list[dict[str, Any]] = []
        original_query = ""
        if not self._looks_like_explicit_url(raw_url):
            original_query = raw_url
            mem = self._get_memory()
            lookup = await asyncio.to_thread(mem.resolve_website_sync, raw_url, limit=5)
            best = lookup.get("best")
            if best is None or float(best.get("score") or 0) < 0.60:
                return {
                    "status": "not_found",
                    "query": raw_url,
                    "matches": lookup.get("matches", []),
                    "message": (
                        f"Website '{raw_url}' tidak ditemukan di skill maupun riwayat Ego Lite. "
                        "Sebutkan URL lengkap atau simpan dulu dengan skills.save."
                    ),
                }
            resolved_match = best
            alternatives = (lookup.get("matches") or [])[1:4]
            raw_url = best["url"]
        elif not raw_url.startswith(("http://", "https://", "file://", "about:")):
            raw_url = "https://" + raw_url
        sp = (space or _DEFAULT_SPACE).strip() or _DEFAULT_SPACE
        lbl = (page_label or "p1").strip() or "p1"
        raw_scope = (snapshot_scope or "only_within_viewport").strip().lower()
        scope = "full_page" if raw_scope == "full_page" else "only_within_viewport"

        if self._use_linux_cdp():
            res = await self._get_cdp_bridge().open_url(
                raw_url, space=sp, page_label=lbl, new_tab=new_tab
            )
            if isinstance(res.get("snapshot"), str):
                max_len = 6000 if scope == "full_page" else _COMPACT_SNAPSHOT_CHARS
                res["snapshot"] = _compact_snapshot(res["snapshot"], max_chars=max_len)
            return res

        script = (
            f"{_ENSURE_SPACE_JS}\n"
            f"const task = await _ensureSpace({json.dumps(sp)});\n"
            f"const page = { 'await task.newPage()' if new_tab else f'await _pickPage(task, {json.dumps(lbl)})' };\n"
            f"await page.goto({json.dumps(raw_url)});\n"
            f"const snap = await page.snapshot({{ scope: {json.dumps(scope)} }});\n"
            "const result = {\n"
            "  status: 'success',\n"
            "  space: task.name,\n"
            "  page_label: page.label,\n"
            "  url: await page.url(),\n"
            "  title: await page.title(),\n"
            "  snapshot: snap,\n"
            "};\n"
            f"console.log({json.dumps(_MARKER)} + JSON.stringify(result));\n"
        )
        res = await self._run_mjs(script, timeout=45)
        if isinstance(res.get("snapshot"), str):
            max_len = 6000 if scope == "full_page" else _COMPACT_SNAPSHOT_CHARS
            res["snapshot"] = _compact_snapshot(res["snapshot"], max_chars=max_len)
        if resolved_match is not None:
            res["resolved_from"] = resolved_match.get("source")
            res["matched_title"] = resolved_match.get("title")
            res["confidence"] = resolved_match.get("score")
            if alternatives:
                res["alternatives"] = alternatives
        if res.get("status") == "success" and str(res.get("url") or "").startswith(("http://", "https://")):
            try:
                await asyncio.to_thread(
                    self._get_memory().record_success_sync,
                    kind="website",
                    target=str(res["url"]),
                    title=str(res.get("title") or ""),
                    aliases=original_query,
                )
            except Exception as exc:
                logger.debug("Record website success skipped: %s", exc)
        return res

    async def snapshot(
        self,
        *,
        space: str = _DEFAULT_SPACE,
        page_label: str = "p1",
        scope: str = "only_within_viewport",
        root: str = "",
    ) -> dict[str, Any]:
        sp = (space or _DEFAULT_SPACE).strip() or _DEFAULT_SPACE
        lbl = (page_label or "p1").strip() or "p1"
        raw_scope = (scope or "only_within_viewport").strip().lower()
        if raw_scope == "viewport":
            raw_scope = "only_within_viewport"
        sc = raw_scope if raw_scope in ("only_within_viewport", "full_page", "subtree") else "only_within_viewport"
        opts: dict[str, Any] = {"scope": sc}
        if sc == "subtree" and root.strip():
            opts["root"] = root.strip()

        if self._use_linux_cdp():
            res = await self._get_cdp_bridge().snapshot(space=sp, page_label=lbl)
            if isinstance(res.get("snapshot"), str):
                max_len = 6000 if sc == "full_page" else _COMPACT_SNAPSHOT_CHARS
                res["snapshot"] = _compact_snapshot(res["snapshot"], max_chars=max_len)
            return res

        script = (
            f"{_ENSURE_SPACE_JS}\n"
            f"const task = await _ensureSpace({json.dumps(sp)});\n"
            f"const page = await _pickPage(task, {json.dumps(lbl)});\n"
            f"const snap = await page.snapshot({json.dumps(opts)});\n"
            "const result = {\n"
            "  status: 'success',\n"
            "  space: task.name,\n"
            "  page_label: page.label,\n"
            "  url: await page.url(),\n"
            "  title: await page.title(),\n"
            "  snapshot: snap,\n"
            "};\n"
            f"console.log({json.dumps(_MARKER)} + JSON.stringify(result));\n"
        )
        res = await self._run_mjs(script, timeout=30)
        if isinstance(res.get("snapshot"), str):
            max_len = 6000 if sc == "full_page" else _COMPACT_SNAPSHOT_CHARS
            res["snapshot"] = _compact_snapshot(res["snapshot"], max_chars=max_len)
        return res

    async def act(
        self,
        action: str,
        *,
        target: str = "",
        value: str = "",
        space: str = _DEFAULT_SPACE,
        page_label: str = "p1",
        wait_selector: str = "",
        wait_url: str = "",
        snapshot_after: bool = True,
    ) -> dict[str, Any]:
        act = (action or "").strip().lower()
        sp = (space or _DEFAULT_SPACE).strip() or _DEFAULT_SPACE
        lbl = (page_label or "p1").strip() or "p1"
        if self._use_linux_cdp():
            res = await self._get_cdp_bridge().act(
                act,
                target=target,
                value=value,
                space=sp,
                page_label=lbl,
                snapshot_after=snapshot_after,
            )
            if isinstance(res.get("snapshot"), str):
                res["snapshot"] = _compact_snapshot(res["snapshot"])
            return res
        action_js = _build_action_js(
            act,
            target=target,
            value=value,
            wait_selector=wait_selector,
            wait_url=wait_url,
        )
        snap_line = "const snap = await page.snapshot();" if snapshot_after else "const snap = '';"

        script = (
            f"{_ENSURE_SPACE_JS}\n"
            f"const task = await _ensureSpace({json.dumps(sp)});\n"
            f"const page = await _pickPage(task, {json.dumps(lbl)});\n"
            "let receipt = null;\n"
            "let evalResult = undefined;\n"
            "try {\n"
            f"  {action_js}\n"
            f"  {snap_line}\n"
            "  const result = {\n"
            "    status: 'success',\n"
            "    space: task.name,\n"
            "    page_label: page.label,\n"
            f"    action: {json.dumps(act)},\n"
            "    url: await page.url(),\n"
            "    title: await page.title(),\n"
            "    popups: receipt && receipt.popups ? receipt.popups : [],\n"
            "    eval_result: evalResult === undefined ? null : evalResult,\n"
            "    snapshot: snap,\n"
            "  };\n"
            f"  console.log({json.dumps(_MARKER)} + JSON.stringify(result));\n"
            "} catch (err) {\n"
            "  let errSnap = '';\n"
            "  try { errSnap = await page.snapshot(); } catch (_) {}\n"
            "  const errResult = {\n"
            "    status: 'error',\n"
            "    space: task.name,\n"
            "    page_label: page.label,\n"
            f"    action: {json.dumps(act)},\n"
            "    message: String(err && err.message ? err.message : err),\n"
            "    url: await page.url().catch(() => ''),\n"
            "    title: await page.title().catch(() => ''),\n"
            "    snapshot: errSnap,\n"
            "    hint: 'Gunakan @ref terbaru di snapshot ini atau selector text=.../loc=role:..., jangan mengulang ref lama yang gagal.',\n"
            "  };\n"
            f"  console.log({json.dumps(_MARKER)} + JSON.stringify(errResult));\n"
            "}\n"
        )
        res = await self._run_mjs(script, timeout=45)
        if isinstance(res.get("snapshot"), str):
            res["snapshot"] = _compact_snapshot(res["snapshot"])
        return res

    async def batch(
        self,
        steps: str | list[dict[str, Any]],
        *,
        space: str = _DEFAULT_SPACE,
        page_label: str = "p1",
        snapshot_after: bool = True,
    ) -> dict[str, Any]:
        """Run multiple browser actions sequentially in one Ego Lite Node round."""
        if isinstance(steps, str):
            try:
                parsed_steps = json.loads(steps)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Format JSON steps tidak valid: {exc}") from exc
        else:
            parsed_steps = steps

        if not isinstance(parsed_steps, list) or not parsed_steps:
            raise ValueError("steps harus berupa array JSON berisi minimal 1 aksi.")
        if len(parsed_steps) > 15:
            raise ValueError("Maksimal 15 aksi dalam satu kali ego.batch.")

        sp = (space or _DEFAULT_SPACE).strip() or _DEFAULT_SPACE
        lbl = (page_label or "p1").strip() or "p1"

        step_blocks: list[str] = []
        for idx, item in enumerate(parsed_steps):
            if not isinstance(item, dict):
                raise ValueError(f"Langkah ke-{idx + 1} harus berupa objek JSON.")
            act_name = str(item.get("action") or "")
            code = _build_action_js(
                act_name,
                target=str(item.get("target") or ""),
                value=str(item.get("value") or ""),
                wait_selector=str(item.get("wait_selector") or ""),
                wait_url=str(item.get("wait_url") or ""),
            )
            step_blocks.append(
                f"  currentStep = {idx + 1}; currentAction = {json.dumps(act_name)};\n"
                "  receipt = null; evalResult = undefined;\n"
                f"  {code}\n"
                "  stepResults.push({ step: currentStep, action: currentAction, popups: receipt && receipt.popups ? receipt.popups : [], eval_result: evalResult === undefined ? null : evalResult });"
            )

        snap_line = "const snap = await page.snapshot();" if snapshot_after else "const snap = '';"
        joined_steps = "\n".join(step_blocks)
        script = (
            f"{_ENSURE_SPACE_JS}\n"
            f"const task = await _ensureSpace({json.dumps(sp)});\n"
            f"const page = await _pickPage(task, {json.dumps(lbl)});\n"
            "const stepResults = [];\n"
            "let receipt = null;\n"
            "let evalResult = undefined;\n"
            "let currentStep = 0;\n"
            "let currentAction = '';\n"
            "try {\n"
            f"{joined_steps}\n"
            f"  {snap_line}\n"
            f"  console.log({json.dumps(_MARKER)} + JSON.stringify({{ status: 'success', space: task.name, page_label: page.label, completed_steps: stepResults.length, steps: stepResults, url: await page.url(), title: await page.title(), snapshot: snap }}));\n"
            "} catch (err) {\n"
            "  let errSnap = '';\n"
            "  try { errSnap = await page.snapshot(); } catch (_) {}\n"
            f"  console.log({json.dumps(_MARKER)} + JSON.stringify({{ status: 'error', failed_step: currentStep, action: currentAction, completed_steps: stepResults.length, steps: stepResults, message: String(err && err.message ? err.message : err), url: await page.url().catch(() => ''), title: await page.title().catch(() => ''), snapshot: errSnap }}));\n"
            "}\n"
        )
        res = await self._run_mjs(script, timeout=60)
        if isinstance(res.get("snapshot"), str):
            res["snapshot"] = _compact_snapshot(res["snapshot"])
        return res

    async def finish_space(self, *, space: str = _DEFAULT_SPACE, keep_pages: str = "") -> dict[str, Any]:
        sp = (space or _DEFAULT_SPACE).strip() or _DEFAULT_SPACE
        keep_list = [p.strip() for p in (keep_pages or "").split(",") if p.strip()]
        script = (
            "const spaces = await listTaskSpaces();\n"
            f"const entry = spaces.find((s) => s.name === {json.dumps(sp)} || String(s.id) === {json.dumps(sp)});\n"
            "if (!entry) {\n"
            f"  console.log({json.dumps(_MARKER)} + JSON.stringify({{ status: 'info', message: 'TaskSpace tidak ditemukan atau sudah tertutup.' }}));\n"
            "} else {\n"
            "  const task = entry.ownership === 'user' ? await claimTaskSpace(entry.name || entry.id) : entry.ownership === 'agentDelegatedToUser' ? await takeOverTaskSpace(entry.name || entry.id) : await useTaskSpace(entry.name || entry.id);\n"
            f"  await task.finish({{ keep: {json.dumps(keep_list)} }});\n"
            f"  console.log({json.dumps(_MARKER)} + JSON.stringify({{ status: 'success', space: entry.name || sp, kept: {json.dumps(keep_list)} }}));\n"
            "}\n"
        )
        return await self._run_mjs(script, timeout=20)

    async def run_script(self, script: str, *, timeout_seconds: int = 45) -> dict[str, Any]:
        code = (script or "").strip()
        if not code:
            raise ValueError("Script ego-browser tidak boleh kosong.")
        timeout = max(5, min(int(timeout_seconds or 45), 300))
        if self._use_linux_cdp():
            return await self._get_cdp_bridge().run_script(code, timeout_seconds=timeout)
        return await self._run_mjs(code + "\n", timeout=timeout)
