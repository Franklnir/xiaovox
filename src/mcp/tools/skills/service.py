"""Self-learning skills, success memory, and Ego Lite history/bookmarks fuzzy lookup."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from src.logging import get_logger
from src.utils.common_utils import atomic_write_bytes
from src.utils.resource_finder import get_user_data_dir

logger = get_logger()

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SKIP_HOST_HINTS = ("accounts.google.", "sso.", "auth.", "oauth")
_MAX_MEMORY_ENTRIES = 300


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def _normalize_url_key(url: str) -> str:
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "/").rstrip("/") or "/"
    return f"{host}{path}"


def _host_stem(url: str) -> str:
    host = (urlparse((url or "").strip()).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host.split(".")[0] if host else ""


def _fuzzy_score(
    query: str,
    *,
    title: str = "",
    target: str = "",
    aliases: str = "",
    description: str = "",
    visit_count: int = 1,
    source_boost: float = 0.0,
) -> float:
    q = (query or "").strip().lower()
    if not q:
        return 0.0

    q_tokens = _tokenize(q)
    if not q_tokens:
        return 0.0

    host = (urlparse(target).hostname or "").lower()
    stem = _host_stem(target)
    fields = [
        ("stem", stem, 1.0),
        ("aliases", aliases.lower(), 0.98),
        ("title", title.lower(), 0.95),
        ("host", host, 0.90),
        ("target", target.lower(), 0.78),
        ("desc", description.lower(), 0.72),
    ]

    best = 0.0
    for _fname, text, weight in fields:
        if not text:
            continue
        if q == text:
            best = max(best, 1.0 * weight)
            continue
        words = _tokenize(text)
        if q in words:
            best = max(best, 0.97 * weight)
        elif q in text:
            best = max(best, 0.90 * weight)

        # Token-by-token fuzzy & prefix comparison (handles STT drift e.g. "simbar" -> "simba")
        for qt in q_tokens:
            if len(qt) < 2:
                continue
            for wt in words:
                if len(wt) < 2:
                    continue
                if qt == wt:
                    best = max(best, 0.96 * weight)
                elif wt.startswith(qt) or qt.startswith(wt):
                    ratio = min(len(qt), len(wt)) / max(len(qt), len(wt))
                    if ratio >= 0.65:
                        best = max(best, (0.78 + 0.17 * ratio) * weight)
                else:
                    sim = SequenceMatcher(None, qt, wt, autojunk=False).ratio()
                    if sim >= 0.72:
                        best = max(best, sim * weight)

        full_sim = SequenceMatcher(None, q, text[:120], autojunk=False).ratio()
        if full_sim >= 0.65:
            best = max(best, full_sim * weight * 0.9)

    if len(q_tokens) > 1:
        combined_words = set(_tokenize(f"{stem} {aliases} {title} {host}"))
        overlap = sum(1 for qt in q_tokens if qt in combined_words) / len(q_tokens)
        best = max(best, overlap * 0.93)

    if best <= 0.0:
        return 0.0

    # Popularity boost for frequently opened websites/skills, penalty for SSO hops
    freq_bonus = min(0.14, 0.028 * math.log1p(max(0, visit_count)))
    sso_penalty = -0.10 if any(h in host for h in _SKIP_HOST_HINTS) else 0.0
    return round(min(1.25, best + freq_bonus + source_boost + sso_penalty), 4)


def default_ego_user_data_dir() -> Path | None:
    if sys_appdata := os.environ.get("LOCALAPPDATA"):
        cand = Path(sys_appdata) / "Citro Labs" / "ego lite" / "User Data"
        if cand.is_dir():
            return cand
    cand = Path.home() / "AppData" / "Local" / "Citro Labs" / "ego lite" / "User Data"
    return cand if cand.is_dir() else None


def _collect_bookmark_nodes(node: Any, out: list[dict[str, Any]]) -> None:
    if not isinstance(node, dict):
        return
    if node.get("type") == "url" and node.get("url"):
        out.append(
            {
                "url": str(node["url"]),
                "title": str(node.get("name") or ""),
                "visit_count": 20,
                "source": "ego_bookmark",
            }
        )
    for child in node.get("children") or []:
        _collect_bookmark_nodes(child, out)


def _read_ego_browser_entries(user_data_dir: Path | None) -> list[dict[str, Any]]:
    if user_data_dir is None or not user_data_dir.is_dir():
        return []
    entries: list[dict[str, Any]] = []

    profile_dirs = [p for p in sorted(user_data_dir.iterdir()) if p.is_dir()]
    for prof in profile_dirs:
        bm_file = prof / "Bookmarks"
        if bm_file.is_file():
            try:
                data = json.loads(bm_file.read_text(encoding="utf-8", errors="replace"))
                for root_val in (data.get("roots") or {}).values():
                    _collect_bookmark_nodes(root_val, entries)
            except Exception as exc:
                logger.debug("Read Ego Bookmarks failed (%s): %s", prof.name, exc)

        hist_file = prof / "History"
        if hist_file.is_file():
            tmp = Path(tempfile.gettempdir()) / f"xz_ego_hist_{uuid.uuid4().hex[:10]}.db"
            try:
                shutil.copy2(hist_file, tmp)
                con = sqlite3.connect(str(tmp))
                try:
                    rows = con.execute(
                        "SELECT url, title, visit_count, last_visit_time "
                        "FROM urls WHERE hidden = 0 AND visit_count > 0 "
                        "ORDER BY visit_count DESC, last_visit_time DESC LIMIT 1200"
                    ).fetchall()
                    for url, title, visits, _last in rows:
                        u = str(url or "").strip()
                        if not u.startswith(("http://", "https://")):
                            continue
                        entries.append(
                            {
                                "url": u,
                                "title": str(title or ""),
                                "visit_count": int(visits or 1),
                                "source": "ego_history",
                                "profile": prof.name,
                            }
                        )
                finally:
                    con.close()
            except Exception as exc:
                logger.debug("Read Ego History failed (%s): %s", prof.name, exc)
            finally:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass

    return entries


class SkillMemoryService:
    """Stores learned skills/SOPs, records successful actions, and resolves fuzzy queries."""

    def __init__(
        self,
        *,
        store_path: Path | None = None,
        ego_user_data_dir: Path | None = None,
    ) -> None:
        self._store_path = (
            store_path
            if store_path is not None
            else (get_user_data_dir() / "xiaovox_skills.json")
        )
        self._ego_dir = ego_user_data_dir
        self._lock = threading.RLock()
        self._ego_cache: tuple[float, list[dict[str, Any]]] | None = None

    def _resolve_ego_dir(self) -> Path | None:
        return self._ego_dir if self._ego_dir is not None else default_ego_user_data_dir()

    def _load_store(self) -> dict[str, Any]:
        with self._lock:
            if not self._store_path.is_file():
                return {"skills": {}, "memory": []}
            try:
                data = json.loads(self._store_path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    return {"skills": {}, "memory": []}
                skills = data.get("skills")
                memory = data.get("memory")
                return {
                    "skills": dict(skills) if isinstance(skills, dict) else {},
                    "memory": list(memory) if isinstance(memory, list) else [],
                }
            except Exception as exc:
                logger.warning("Gagal membaca store skill/memory: %s", exc)
                return {"skills": {}, "memory": []}

    def _save_store(self, data: dict[str, Any]) -> None:
        with self._lock:
            self._store_path.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            atomic_write_bytes(self._store_path, raw, suffix=".tmp", replace=os.replace)

    def _get_ego_entries(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        if self._ego_cache is not None and (now - self._ego_cache[0]) <= 20.0:
            return self._ego_cache[1]
        entries = _read_ego_browser_entries(self._resolve_ego_dir())
        self._ego_cache = (now, entries)
        return entries

    def record_success_sync(
        self,
        *,
        kind: str,
        target: str,
        title: str = "",
        aliases: str = "",
        note: str = "",
    ) -> None:
        tgt = (target or "").strip()
        if not tgt:
            return
        now = time.time()
        norm_key = _normalize_url_key(tgt) if tgt.startswith(("http://", "https://")) else tgt.lower()
        with self._lock:
            data = self._load_store()
            memory: list[dict[str, Any]] = data["memory"]
            existing = next(
                (m for m in memory if m.get("key") == norm_key and m.get("kind") == kind),
                None,
            )
            if existing is not None:
                existing["target"] = tgt
                if title.strip():
                    existing["title"] = title.strip()
                if aliases.strip():
                    prev = {a.strip() for a in str(existing.get("aliases") or "").split(",") if a.strip()}
                    prev.update(a.strip() for a in aliases.split(",") if a.strip())
                    existing["aliases"] = ", ".join(sorted(prev))
                if note.strip():
                    existing["note"] = note.strip()
                existing["success_count"] = int(existing.get("success_count") or 0) + 1
                existing["last_used"] = now
            else:
                memory.append(
                    {
                        "key": norm_key,
                        "kind": kind,
                        "target": tgt,
                        "title": title.strip() or _host_stem(tgt) or tgt,
                        "aliases": aliases.strip(),
                        "note": note.strip(),
                        "success_count": 1,
                        "last_used": now,
                    }
                )
            if len(memory) > _MAX_MEMORY_ENTRIES:
                memory.sort(
                    key=lambda m: (int(m.get("success_count") or 0), float(m.get("last_used") or 0)),
                    reverse=True,
                )
                data["memory"] = memory[:_MAX_MEMORY_ENTRIES]
            self._save_store(data)

    async def save_skill(
        self,
        name: str,
        description: str,
        *,
        target_or_url: str = "",
        aliases: str = "",
        steps: str = "",
        tool_hint: str = "",
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Nama skill tidak boleh kosong.")
        desc = (description or "").strip()
        if not desc and not target_or_url.strip() and not steps.strip():
            raise ValueError("Berikan deskripsi, URL/target, atau langkah skill.")

        def _save() -> dict[str, Any]:
            with self._lock:
                data = self._load_store()
                key = clean_name.lower()
                prev = data["skills"].get(key) or {}
                entry = {
                    "name": clean_name,
                    "description": desc or prev.get("description", ""),
                    "target_or_url": target_or_url.strip() or prev.get("target_or_url", ""),
                    "aliases": aliases.strip() or prev.get("aliases", ""),
                    "steps": steps.strip() or prev.get("steps", ""),
                    "tool_hint": tool_hint.strip() or prev.get("tool_hint", ""),
                    "use_count": int(prev.get("use_count") or 0),
                    "updated_at": time.time(),
                }
                data["skills"][key] = entry
                self._save_store(data)
                return entry

        saved = await asyncio.to_thread(_save)
        return {
            "status": "success",
            "message": f"Skill '{saved['name']}' tersimpan dan akan dipakai sebagai referensi di sesi berikutnya.",
            "skill": saved,
        }

    async def get_skill(self, name: str) -> dict[str, Any]:
        key = (name or "").strip().lower()
        if not key:
            raise ValueError("Nama skill tidak boleh kosong.")

        def _read() -> dict[str, Any]:
            data = self._load_store()
            if key in data["skills"]:
                return {"status": "success", "skill": data["skills"][key]}
            # Fuzzy fallback across saved skills
            best_skill = None
            best_score = 0.0
            for skill in data["skills"].values():
                sc = _fuzzy_score(
                    key,
                    title=skill.get("name", ""),
                    target=skill.get("target_or_url", ""),
                    aliases=skill.get("aliases", ""),
                    description=skill.get("description", ""),
                    visit_count=int(skill.get("use_count") or 1),
                )
                if sc > best_score:
                    best_score = sc
                    best_skill = skill
            if best_skill is not None and best_score >= 0.65:
                return {"status": "success", "matched_score": best_score, "skill": best_skill}
            return {"status": "error", "message": f"Skill '{name}' tidak ditemukan."}

        return await asyncio.to_thread(_read)

    async def delete_skill(self, name: str) -> dict[str, Any]:
        key = (name or "").strip().lower()
        if not key:
            raise ValueError("Nama skill tidak boleh kosong.")

        def _del() -> dict[str, Any]:
            with self._lock:
                data = self._load_store()
                removed = data["skills"].pop(key, None)
                if removed is None:
                    return {"status": "error", "message": f"Skill '{name}' tidak ditemukan."}
                self._save_store(data)
                return {"status": "success", "deleted": removed.get("name", name)}

        return await asyncio.to_thread(_del)

    async def list_skills(self, query: str = "", *, limit: int = 15) -> dict[str, Any]:
        q = (query or "").strip()
        if q:
            return await self.find_references(q, limit=limit)

        max_rows = max(1, min(int(limit or 15), 50))

        def _list() -> dict[str, Any]:
            data = self._load_store()
            skills = sorted(
                data["skills"].values(),
                key=lambda s: (int(s.get("use_count") or 0), float(s.get("updated_at") or 0)),
                reverse=True,
            )[:max_rows]
            recent_memory = sorted(
                data["memory"],
                key=lambda m: (int(m.get("success_count") or 0), float(m.get("last_used") or 0)),
                reverse=True,
            )[:10]
            return {
                "status": "success",
                "skill_count": len(data["skills"]),
                "skills": skills,
                "learned_history_count": len(data["memory"]),
                "top_learned_history": recent_memory,
            }

        return await asyncio.to_thread(_list)

    def resolve_website_sync(self, query: str, *, limit: int = 5) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            return {"status": "error", "message": "Kata kunci website tidak boleh kosong."}

        data = self._load_store()
        candidates: list[dict[str, Any]] = []

        # 1. Explicit skills with URLs
        for skill in data["skills"].values():
            url = str(skill.get("target_or_url") or "").strip()
            if not url.startswith(("http://", "https://")):
                continue
            sc = _fuzzy_score(
                q,
                title=skill.get("name", ""),
                target=url,
                aliases=skill.get("aliases", ""),
                description=skill.get("description", ""),
                visit_count=max(5, int(skill.get("use_count") or 1)),
                source_boost=0.06,
            )
            if sc >= 0.55:
                candidates.append(
                    {
                        "url": url,
                        "title": skill.get("name", ""),
                        "source": "skill",
                        "score": sc,
                        "visit_count": int(skill.get("use_count") or 1),
                    }
                )

        # 2. Learned success memory
        for mem in data["memory"]:
            if mem.get("kind") != "website":
                continue
            url = str(mem.get("target") or "").strip()
            if not url.startswith(("http://", "https://")):
                continue
            sc = _fuzzy_score(
                q,
                title=mem.get("title", ""),
                target=url,
                aliases=mem.get("aliases", ""),
                description=mem.get("note", ""),
                visit_count=int(mem.get("success_count") or 1),
                source_boost=0.04,
            )
            if sc >= 0.55:
                candidates.append(
                    {
                        "url": url,
                        "title": mem.get("title", ""),
                        "source": "learned_memory",
                        "score": sc,
                        "visit_count": int(mem.get("success_count") or 1),
                    }
                )

        # 3. Real Ego Lite history & bookmarks
        for entry in self._get_ego_entries():
            url = entry["url"]
            sc = _fuzzy_score(
                q,
                title=entry.get("title", ""),
                target=url,
                visit_count=int(entry.get("visit_count") or 1),
            )
            if sc >= 0.58:
                candidates.append(
                    {
                        "url": url,
                        "title": entry.get("title", ""),
                        "source": entry.get("source", "ego_history"),
                        "score": sc,
                        "visit_count": int(entry.get("visit_count") or 1),
                    }
                )

        # Deduplicate by normalized URL / host, keeping highest score
        deduped: dict[str, dict[str, Any]] = {}
        for item in candidates:
            key = _normalize_url_key(item["url"])
            prev = deduped.get(key)
            if prev is None or item["score"] > prev["score"]:
                deduped[key] = item

        ranked = sorted(
            deduped.values(),
            key=lambda c: (c["score"], c["visit_count"]),
            reverse=True,
        )[: max(1, min(limit, 15))]

        best = ranked[0] if ranked else None
        return {
            "status": "success" if best else "not_found",
            "query": q,
            "best": best,
            "matches": ranked,
        }

    async def find_references(self, query: str, *, limit: int = 8) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            raise ValueError("Kata kunci pencarian tidak boleh kosong.")
        max_rows = max(1, min(int(limit or 8), 25))

        def _search() -> dict[str, Any]:
            data = self._load_store()
            skill_hits: list[dict[str, Any]] = []
            for skill in data["skills"].values():
                sc = _fuzzy_score(
                    q,
                    title=skill.get("name", ""),
                    target=skill.get("target_or_url", ""),
                    aliases=skill.get("aliases", ""),
                    description=skill.get("description", ""),
                    visit_count=max(2, int(skill.get("use_count") or 1)),
                    source_boost=0.05,
                )
                if sc >= 0.50:
                    skill_hits.append({**skill, "score": sc})
            skill_hits.sort(key=lambda x: x["score"], reverse=True)

            web_res = self.resolve_website_sync(q, limit=max_rows)
            return {
                "status": "success",
                "query": q,
                "skills": skill_hits[:max_rows],
                "websites": web_res.get("matches", []),
                "best_website": web_res.get("best"),
            }

        return await asyncio.to_thread(_search)
