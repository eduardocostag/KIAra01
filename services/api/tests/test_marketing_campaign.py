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
        if "Legendas e textos" in prompt:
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
    assert state["traffic"] is None and "Sem verba" in state["log"][3]["text"]  # no ad money: posts only
    assert len(uploads) == 3 and all(piece["media"] for piece in state["pieces"])
    assert state["pieces"][0]["caption"] == "Legenda 1 revisada" and state["review"] == ["promessa proibida"]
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


class FakeMetaAds:
    """Just what the campaign asks of Anúncios: the company's ad settings, the month's money and the Meta connection."""

    def __init__(self, client_id, budget=0):
        self.client = {"id": client_id, "meta_ad_account_id": "111", "fb_page_id": "222", "ig_user_id": "333",
                       "settings": {"latitude": -25.4, "longitude": -49.3, "radius_km": 6, "goal": "whatsapp",
                                    "website": "sorriso.com.br", "monthly_budget_cents": budget}}

    async def _client(self, _org, _client_id):
        return self.client

    async def _meta(self, _org):
        return object()

    async def google_month(self, _org, _client_id):
        return {"spent_cents": 0, "committed_cents": 0, "launches": []}

    async def list_ads(self, _org, _client_id):
        return []


class FakeGoogle:
    def __init__(self):
        self.launched = []

    async def ready(self, _org, _client_id):
        return True

    async def launch_search(self, _org, _client_id, **kwargs):
        self.launched.append(kwargs)
        return {"id": "x", "google_campaign_id": "777", "error": ""}


@pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
def test_campaign_with_ad_money_plans_meta_and_google_and_one_approval_launches_them():
    import psycopg

    from kiara_api.adapters import postgres as adapter
    from kiara_api.marketing_meta_ads import MetaAdsService

    org, client_id = uuid4(), uuid4()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,'Teste')", (org, f"camp-{org}"))
        db.execute("""INSERT INTO marketing_clients(organization_id,id,name,autopilot) VALUES (%s,%s,'Clínica Sorriso',%s::jsonb)""",
                   (org, client_id, json.dumps({"publish_targets": ["instagram"], "publish_time": "10:00"})))
    adapter._ENSURED_ORGANIZATIONS.add(org)

    async def ask(messages):
        prompt = messages[-1]["content"]
        if "Monte a campanha:" in prompt:
            return json.dumps({"name": "Sorriso de Natal", "angle": "a", "audience": "adultos", "message": "m", "offer": "",
                               "pieces": [{"day": 1, "kind": "post", "title": "Abertura", "idea": "i"},
                                          {"day": 4, "kind": "reels", "title": "Antes e depois", "idea": "roteiro"},
                                          {"day": 10, "kind": "post", "title": "Último dia", "idea": "i"}]})
        if "Uma legenda por peça" in prompt:
            return json.dumps({"captions": ["L1", "L2", "L3"]})
        if "Posts que podem virar anúncio" in prompt:
            return json.dumps({"promote": [{"n": 2, "why": "antes e depois convence"}], "audience": "25-55", "rule": "pausar caro"})
        if "campanha de pesquisa" in prompt:
            return json.dumps({"keywords": ["dentista perto de mim", "clareamento dental", "implante dentário"],
                               "negatives": ["grátis"], "headlines": ["Dentista de confiança", "Agende hoje!", "Clareamento"],
                               "descriptions": ["Atendimento com hora marcada.", "Fale pelo WhatsApp."]})
        if "Legendas e textos" in prompt:
            assert "Título Google: Agende hoje" in prompt  # the reviewer also reads the Google ad
            return json.dumps({"fixes": [{"n": 4, "caption": "Título Google: Dentista em Curitiba", "why": "mais local"}]})
        return "{}"

    autopilot = AutopilotService(PostgresRepository(URL), None, ask=ask, now=lambda: NOW, enforce_quota=False)
    google = FakeGoogle()
    service = CampaignService(autopilot, meta_ads=FakeMetaAds(client_id, budget=20000), google=google)
    state = run(service.create(str(org), client_id, CampaignInput(brief="Natal", days=10, pieces=3, art=False,
                                                                  ads_budget_cents=50000, start=date(2026, 12, 12))))
    for _ in range(10):
        state = run(service.advance(str(org), state["id"]))
        if state["status"] != "working":
            break
    assert state["status"] == "ready"
    assert [entry["role"] for entry in state["log"]] == ["Estrategista", "Redatora", "Gestor de tráfego", "Planejadora de mídia",
                                                         "Especialista Google Ads", "Revisora"]
    traffic = state["traffic"]
    assert traffic["google"]["daily_cents"] == 2000 and traffic["google"]["final_url"] == "https://sorriso.com.br"
    assert traffic["google"]["headlines"][0] == "Dentista em Curitiba"  # the reviewer's fix
    assert [ad["title"] for ad in traffic["meta"]["ads"]] == ["Antes e depois"] and traffic["meta"]["ads"][0]["why"]
    assert traffic["total_cents"] <= 50000

    with pytest.raises(ApiError) as error:  # R$ 500 does not fit in a R$ 200 month
        run(service.approve(str(org), state["id"]))
    assert error.value.code == "over_monthly_budget" and google.launched == []

    service._meta_ads.client["settings"]["monthly_budget_cents"] = 100000
    approved = run(service.approve(str(org), state["id"]))
    assert approved["status"] == "approved" and approved["traffic"]["launch"]["meta"] == 1
    assert google.launched[0]["daily_cents"] == 2000 and google.launched[0]["start"] == date(2026, 12, 12)
    assert google.launched[0]["end"] == date(2026, 12, 21)
    run(service.approve(str(org), state["id"]))  # approving again never launches twice
    assert len(google.launched) == 1

    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        ad = db.execute("""SELECT id,status,auto_launch,daily_budget_cents,days,deliverable_id FROM marketing_meta_ads
                           WHERE organization_id=%s""", (org,)).fetchall()
        assert len(ad) == 1 and ad[0][1:5] == ("suggested", True, 4285, 7)  # R$ 300 / 7 days until the end of the campaign
        kinds = sorted(row[0] for row in db.execute("SELECT kind FROM marketing_ads_events WHERE organization_id=%s", (org,)).fetchall())
        assert kinds == ["created", "suggested"]  # "O que a Kiara fez" shows both launches
        db.execute("""UPDATE marketing_deliverables SET publish_result='{"instagram": {"id": "998877"}}'::jsonb WHERE id=%s""",
                   (ad[0][5],))

    meta = MetaAdsService(PostgresRepository(URL), None, None, now=lambda: datetime(2026, 12, 15, 15, 0, tzinfo=UTC))
    launched = []

    async def launch(_org, ad_id, body, **kwargs):
        launched.append((ad_id, body.daily_budget_cents, body.days, kwargs["note"]))
        return client_id

    meta.launch = launch
    assert run(meta.launch_campaign_ads(str(org), client_id)) == 1  # the post is on Instagram: the ad goes live alone
    assert launched[0][1:3] == (4285, 7) and "Sorriso de Natal" in launched[0][3]
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        assert db.execute("SELECT ig_media_id FROM marketing_meta_ads WHERE id=%s", (ad[0][0],)).fetchone()[0] == "998877"
