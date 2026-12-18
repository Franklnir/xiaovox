"""Unit tests for self-learning skills, fuzzy Ego Lite history matching, and ego.open auto-resolve."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from src.mcp.mcp_server import McpServer
from src.mcp.tool_catalog import discover_builtin_catalog_rows
from src.mcp.tools.ego import service as ego_mod
from src.mcp.tools.ego.register import register_ego_tools
from src.mcp.tools.ego.service import EgoBrowserService
from src.mcp.tools.skills.register import register_skill_tools
from src.mcp.tools.skills.service import SkillMemoryService


def _text(reply: str) -> dict:
    return json.loads(json.loads(reply)["content"][0]["text"])


def _seed_ego_profile(ego_user_data: Path) -> None:
    prof = ego_user_data / "Profile 3"
    prof.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(prof / "History"))
    con.execute(
        "CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT, visit_count INTEGER, hidden INTEGER, last_visit_time INTEGER)"
    )
    con.executemany(
        "INSERT INTO urls (url, title, visit_count, hidden, last_visit_time) VALUES (?, ?, ?, 0, 100)",
        [
            ("https://simba.ftupb.com/workspace/sempro", "Sistem Bimbingan Akademik - SIMBA", 259),
            ("https://edlink.id/classes", "Edlink | Platform Pembelajaran", 36),
            ("https://megah.pelitabangsa.ac.id/siakad/home", "Beranda - Sistem Informasi Akademik", 42),
            ("https://sso.sevima.com/login", "SSO Login", 80),
        ],
    )
    con.commit()
    con.close()

    (prof / "Bookmarks").write_text(
        json.dumps(
            {
                "roots": {
                    "bookmark_bar": {
                        "children": [
                            {
                                "type": "url",
                                "name": "Portal Kampus SIAKAD",
                                "url": "https://megah.pelitabangsa.ac.id/siakad/home",
                            }
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_fuzzy_lookup_matches_simbar_to_simba_from_ego_history(tmp_path):
    ego_dir = tmp_path / "ego_user_data"
    _seed_ego_profile(ego_dir)
    mem = SkillMemoryService(
        store_path=tmp_path / "skills.json",
        ego_user_data_dir=ego_dir,
    )

    tools: dict[str, object] = {}
    register_skill_tools(lambda t: tools.__setitem__(t.name, t), service=mem)

    found = _text(await tools["skills.find"].call({"query": "Simbar"}))
    assert found["status"] == "success"
    best = found["best_website"]
    assert best is not None
    assert best["url"] == "https://simba.ftupb.com/workspace/sempro"
    assert best["score"] >= 0.70

    # Bookmarked SIAKAD also resolves cleanly
    siakad = _text(await tools["skills.find"].call({"query": "Siakad"}))
    assert "pelitabangsa.ac.id/siakad" in siakad["best_website"]["url"]


@pytest.mark.asyncio
async def test_ego_open_auto_resolves_nickname_and_learns_success(monkeypatch, tmp_path):
    ego_dir = tmp_path / "ego_user_data"
    _seed_ego_profile(ego_dir)
    mem = SkillMemoryService(
        store_path=tmp_path / "skills.json",
        ego_user_data_dir=ego_dir,
    )

    opened_urls: list[str] = []

    def fake_run(cmd, timeout=45):
        from urllib.parse import urlparse
        from urllib.request import url2pathname

        import_arg = cmd[3]
        parsed = urlparse(import_arg.split("'")[1])
        script = Path(url2pathname(parsed.path)).read_text(encoding="utf-8")
        # Extract target URL passed to page.goto(...)
        for line in script.splitlines():
            if "await page.goto(" in line:
                target = json.loads(line.split("await page.goto(", 1)[1].rsplit(");", 1)[0])
                opened_urls.append(target)
        return (
            0,
            "",
            '__XIAOVOX_EGO_RESULT__:{"status":"success","space":"xiaovox","page_label":"p1","url":"https://simba.ftupb.com/workspace/sempro","title":"Sistem Bimbingan Akademik - SIMBA","snapshot":"SIMBA"}\n[1 "xiaovox" ready: p1 "SIMBA"]',
        )

    monkeypatch.setattr(ego_mod, "_run_subprocess_sync", fake_run)

    tools: dict[str, object] = {}
    ego_svc = EgoBrowserService(binary_path="ego-browser.exe", memory_service=mem)
    register_skill_tools(lambda t: tools.__setitem__(t.name, t), service=mem)
    register_ego_tools(lambda t: tools.__setitem__(t.name, t), service=ego_svc)

    res = _text(await tools["ego.open"].call({"url": "Simbar"}))
    assert res["status"] == "success"
    assert opened_urls == ["https://simba.ftupb.com/workspace/sempro"]
    assert res["resolved_from"] == "ego_history"

    # Learned memory now has SIMBA + alias "Simbar" saved persistently
    listed = _text(await tools["skills.list"].call({}))
    assert listed["learned_history_count"] == 1
    assert "Simbar" in listed["top_learned_history"][0]["aliases"]


@pytest.mark.asyncio
async def test_skill_save_get_list_delete_roundtrip(tmp_path):
    mem = SkillMemoryService(
        store_path=tmp_path / "skills.json",
        ego_user_data_dir=tmp_path / "empty_ego",
    )
    tools: dict[str, object] = {}
    register_skill_tools(lambda t: tools.__setitem__(t.name, t), service=mem)

    saved = _text(
        await tools["skills.save"].call(
            {
                "name": "Portal SIMBA",
                "aliases": "simbar, sempro, bimbingan",
                "target_or_url": "https://simba.ftupb.com/workspace/sempro",
                "description": "Portal bimbingan akademik mahasiswa",
                "steps": "1. ego.open('Portal SIMBA')\n2. ego.snapshot()",
            }
        )
    )
    assert saved["status"] == "success"

    got = _text(await tools["skills.get"].call({"name": "simbar"}))
    assert got["status"] == "success"
    assert got["skill"]["target_or_url"] == "https://simba.ftupb.com/workspace/sempro"

    deleted = _text(await tools["skills.delete"].call({"name": "Portal SIMBA"}))
    assert deleted["status"] == "success"


def test_skills_and_ego_find_registered_on_mcp_server():
    discover_builtin_catalog_rows.cache_clear()
    rows = {r["name"] for r in discover_builtin_catalog_rows()}
    assert {
        "skills.find",
        "skills.save",
        "skills.get",
        "skills.list",
        "skills.delete",
        "ego.find",
    } <= rows

    server = McpServer()
    server.register_builtin_tools()
    names = {t.name for t in server.tools}
    assert {
        "skills.find",
        "skills.save",
        "skills.get",
        "skills.list",
        "skills.delete",
        "ego.find",
    } <= names
