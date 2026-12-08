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
        assert first["skip"] == frozenset() and first["terms"] == {}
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


def test_tick_trains_the_lead_model_from_real_outcomes_and_searches_receive_it(monkeypatch):
    from kiara_api.learning import model_note
    from psycopg.types.json import Jsonb

    orgs = []
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        for name in ("Modelo A", "Modelo B"):
            org, user = uuid4(), uuid4()
            db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,%s)", (org, f"m-{org}", name))
            db.execute("INSERT INTO users(id,identity_provider,external_subject) VALUES(%s,'test',%s)", (user, str(user)))
            search = db.execute("""INSERT INTO hunter_searches(organization_id,requested_by,query,market,sources,result_limit,status)
                                   VALUES(%s,%s,'Padarias','b2b',ARRAY['google_maps'],20,'completed') RETURNING id""", (org, user)).fetchone()[0]
            for i in range(60):
                consumer = db.execute("INSERT INTO consumers(organization_id,display_name) VALUES(%s,%s) RETURNING id",
                                      (org, f"Padaria {i}")).fetchone()[0]
                entry = db.execute("INSERT INTO pipeline_entries(organization_id,consumer_id,stage) VALUES(%s,%s,'contacted') RETURNING id",
                                   (org, consumer)).fetchone()[0]
                whatsapp = i % 2 == 0
                data = {"whatsapp_url": "https://wa.me/1" if whatsapp else "", "lead_tier": "confirmed",
                        "rule_score": (i * 37) % 100, "lead_score": (i * 37) % 100, "pipeline_entry_id": str(entry)}
                db.execute("""INSERT INTO hunter_results(organization_id,search_id,source,title,url,public_data,created_at)
                              VALUES(%s,%s,'google_maps',%s,%s,%s,now() - interval '30 days')""",
                           (org, search, f"Padaria {i}", f"https://maps.example/{org}/{i}", Jsonb(data)))
                db.execute("""INSERT INTO outreach_activities(organization_id,pipeline_entry_id,actor_user_id,channel,status,created_at)
                              VALUES(%s,%s,%s,'whatsapp','sent',now() - interval '20 days')""", (org, entry, user))
                if (whatsapp and i % 8 != 0) or (not whatsapp and i % 10 == 1):
                    db.execute("""INSERT INTO outreach_activities(organization_id,pipeline_entry_id,actor_user_id,channel,status,created_at)
                                  VALUES(%s,%s,%s,'whatsapp','replied',now() - interval '19 days')""", (org, entry, user))
            orgs.append(str(org))

    service = LearningService(PostgresRepository(URL))
    for org in orgs:
        asyncio.run(service.touch(org))
    summary = asyncio.run(service.tick())
    model = summary["lead_model"]
    assert model["samples"] >= 120 and model["positives"] >= 40 and model["workspaces"] >= 2
    assert model["status"] in {"shadow", "active"} and model["metrics"]["model_auc"] is not None
    stored = asyncio.run(service.lead_model())
    assert stored["weights"]["whatsapp"] > 0
    hints = asyncio.run(service.search_hints({"query": "padarias", "sources": ["google_maps"]}))
    assert (hints["lead_model"] is not None) == (stored["status"] == "active")
    note = model_note(stored)
    assert "Padaria" not in note and orgs[0] not in note
