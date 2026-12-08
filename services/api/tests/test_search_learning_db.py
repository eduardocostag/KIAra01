"""The tool scoreboard and the search vocabulary against a real Postgres, as the restricted app role.

Runs only on the disposable test database (port 55432, never production); see test_attendance_db.py for the setup.
"""
import asyncio
import os
from uuid import uuid4

import psycopg
import pytest
from kiara_api import search_learning
from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.learning import LearningService

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")
pytestmark = pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")


def test_searches_teach_tools_and_words_across_workspaces(monkeypatch):
    niche = f"nicho teste {uuid4().hex[:8]}"
    search = {"query": f"{niche} em Campinas", "location": "Campinas", "sources": ["instagram"]}
    service = LearningService(PostgresRepository(URL))
    monkeypatch.setattr(search_learning, "EXPLORE_SHARE", 0.0)  # no exploration search in this test
    with psycopg.connect(OWNER_URL) as connection:  # general numbers left by earlier runs of this test
        connection.execute("DELETE FROM kiara_tool_stats WHERE niche='*' AND source='instagram'")
    useless = {"tools": [{"source": "instagram", "tool": "serpapi", "runs": 1, "candidates": 3, "kept": 2, "kept_only": 0},
                         {"source": "instagram", "tool": "index", "runs": 1, "candidates": 9, "kept": 5, "kept_only": 3}],
               "terms": {"instagram": {"decorados": 2, "encomendas": 1}}, "skipped": []}

    async def scenario():
        first = await service.search_hints(search)
        assert first == {"skip": frozenset(), "terms": {}}
        for index in range(search_learning.MIN_RUNS):
            await service.record_search(str(uuid4()) if index else "org-a", search, useless)
        hints = await service.search_hints(search)
        assert ("instagram", "serpapi") in hints["skip"]
        assert hints["terms"]["instagram"][0] == "decorados"
        await service.record_search("org-a", search, {"tools": [], "terms": {}, "skipped": ["instagram:serpapi"]})
        report = await service.tool_report()
        return report

    report = asyncio.run(scenario())
    general = {row["tool"]: row for row in report["tools"] if row["source"] == "instagram"}
    assert general["serpapi"]["skipped"] >= 1 and general["index"]["kept_only"] >= 3 * search_learning.MIN_RUNS
    with psycopg.connect(OWNER_URL) as connection:
        stored = connection.execute("SELECT profiles, cardinality(workspaces) FROM kiara_search_terms WHERE niche=%s AND term='decorados'",
                                    (niche,)).fetchone()
        assert stored == (2 * search_learning.MIN_RUNS, search_learning.MIN_RUNS)
        stray = connection.execute("SELECT count(*) FROM kiara_search_terms WHERE 'org-a' = ANY(workspaces)").fetchone()[0]
        assert stray == 0  # only hashes are stored
        connection.execute("DELETE FROM kiara_search_terms WHERE niche=%s", (niche,))
        connection.execute("DELETE FROM kiara_tool_stats WHERE niche=%s", (niche,))


def test_browser_roles_cannot_read_the_learning_tables():
    with psycopg.connect(OWNER_URL) as connection:
        for table in ("kiara_tool_stats", "kiara_search_terms"):
            for role in ("anon", "authenticated"):
                allowed = connection.execute("SELECT has_table_privilege(%s, %s, 'SELECT')", (role, table)).fetchone()[0]
                assert allowed is False
