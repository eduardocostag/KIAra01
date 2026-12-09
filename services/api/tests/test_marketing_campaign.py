"""Campanha completa against a real Postgres as the restricted app role (the AI, images and storage are faked).

Runs only on the disposable test database (port 55432, never production); see test_attendance_db.py for the setup.
"""
import asyncio
import io
import json
import os
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.http.errors import ApiError
from kiara_api.marketing_autopilot import AutopilotService
from kiara_api.marketing_campaign import CampaignInput, CampaignService, shape_strategy

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")
NOW = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)


def run(coroutine):
    return asyncio.run(coroutine)


def test_strategy_is_cleaned_and_bounded():
    raw = {"name": "Natal", "angle": "a", "audience": "b", "message": "c", "offer": "",
           "pieces": [{"day": 40, "kind": "carrossel", "title": "Fim"}, {"day": "x", "kind": "reels", "title": "Começo"},
                      {"day": 3, "kind": "stories", "title": ""}, {"day": 2, "kind": "stories", "title": "Meio", "idea": "y"}]}
    plan = shape_strategy(raw, days=10, pieces=6)
    assert [(piece["day"], piece["kind"], piece["title"]) for piece in plan["pieces"]] == [
        (1, "reels", "Começo"), (2, "stories", "Meio"), (10, "post", "Fim")]
    assert shape_strategy({"pieces": [{"title": "só uma"}]}, days=10, pieces=6) is None
    assert shape_strategy(None, days=10, pieces=6) is None


def _jpeg() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (1024, 1024), (200, 30, 40)).save(buffer, "JPEG")
    return buffer.getvalue()


@pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
def test_one_sentence_becomes_a_reviewed_campaign_approved_once():
    import psycopg

    from kiara_api.adapters import postgres as adapter

    org, client_id = uuid4(), uuid4()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,'Teste')", (org, f"camp-{org}"))
        db.execute("""INSERT INTO marketing_clients(organization_id,id,name,autopilot) VALUES (%s,%s,'Clínica Sorriso',%s::jsonb)""",
                   (org, client_id, json.dumps({"publish_targets": ["instagram", "facebook"], "publish_time": "10:00"})))
        db.execute("""INSERT INTO sales_profiles(organization_id,service) VALUES(%s,%s::jsonb)""",
                   (org, json.dumps({"niche": "odontologia", "never_say": "garantia de resultado"})))
    adapter._ENSURED_ORGANIZATIONS.add(org)
    prompts = []

    async def ask(messages):
        prompt = messages[-1]["content"]
        prompts.append(prompt)
        if "Monte a campanha" in prompt:
            return json.dumps({"name": "Sorriso de Natal", "angle": "presente para você", "audience": "adultos", "message": "m",
                               "offer": "", "pieces": [{"day": 1, "kind": "post", "title": "Abertura", "idea": "i"},
                                                       {"day": 3, "kind": "stories", "title": "Bastidores", "idea": "i"},
                                                       {"day": 5, "kind": "reels", "title": "Antes e depois", "idea": "roteiro"}]})
        if "Uma legenda por peça" in prompt:
            return json.dumps({"captions": ["Legenda 1 com garantia de resultado", "Legenda 2", "Legenda 3"]})
        if "versões de anúncio" in prompt:
            return json.dumps({"variants": [{"headline": "Natal", "text": "Agende pelo WhatsApp"},
                                            {"headline": "Sorria", "text": "Fale com a gente"}], "audience": "25-55, Curitiba"})
        if "Legendas:" in prompt:
            return json.dumps({"fixes": [{"n": 1, "caption": "Legenda 1 revisada", "why": "promessa proibida"}]})
        return "{}"

    async def image(_prompt):
        return _jpeg(), "fake"

    uploads = []

    def upload(_org, _client, data, mime):
        uploads.append((len(data), mime))
        return {"url": f"https://cdn.test/{len(uploads)}.jpg"}

    autopilot = AutopilotService(PostgresRepository(URL), None, ask=ask, image=image, upload=upload,
                                 now=lambda: NOW, enforce_quota=False)
    service = CampaignService(autopilot)
    created = run(service.create(str(org), client_id, CampaignInput(brief="campanha de Natal", days=10, pieces=3,
                                                                    start=date(2026, 12, 12))))
    assert created["status"] == "working" and created["pieces"] == []

    with pytest.raises(ApiError):
        run(service.approve(str(org), created["id"]))  # nothing to approve while the team works

    with psycopg.connect(OWNER_URL, autocommit=True) as db:  # a step already running elsewhere is not done twice
        db.execute("UPDATE marketing_campaigns SET working_until=now()+interval '1 minute' WHERE id=%s", (created["id"],))
    assert run(service.advance(str(org), created["id"]))["busy"] is True and prompts == []
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("UPDATE marketing_campaigns SET working_until=NULL WHERE id=%s", (created["id"],))

    state = created
    for _ in range(10):
        state = run(service.advance(str(org), state["id"]))
        if state["status"] != "working":
            break
    assert state["status"] == "ready"
    assert [entry["role"] for entry in state["log"]] == ["Estrategista", "Redatora", "Designer", "Gestor de tráfego", "Revisora"]
    assert len(uploads) == 3 and all(piece["media"] for piece in state["pieces"])
    assert state["pieces"][0]["caption"] == "Legenda 1 revisada" and state["review"] == ["promessa proibida"]
    assert state["ads"]["audience"] == "25-55, Curitiba" and len(state["ads"]["variants"]) == 2
    assert {piece["status"] for piece in state["pieces"]} == {"review"}
    assert [piece["due_date"] for piece in state["pieces"]] == ["2026-12-12", "2026-12-14", "2026-12-16"]
    assert any("garantia de resultado" in prompt for prompt in prompts)  # the client's "never say" reached the team
    assert any("Regras do nicho" in prompt for prompt in prompts)

    approved = run(service.approve(str(org), state["id"]))
    assert approved["status"] == "approved" and approved["scheduled"] == 3
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        rows = db.execute("""SELECT kind,publish_targets,publish_status FROM marketing_deliverables
                             WHERE organization_id=%s ORDER BY due_date""", (org,)).fetchall()
    assert rows[1] == ("stories", ["instagram"], "scheduled")  # a Facebook Page has no stories here
    assert rows[0][1] == ["facebook", "instagram"]
    listed = run(service.list(str(org), client_id))
    assert listed[0]["name"] == "Sorriso de Natal"
