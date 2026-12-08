"""KIARA Marketing that learns and WhatsApp ads, against a real Postgres as the restricted app role (Meta is faked).

Runs only on the disposable test database (port 55432, never production); see test_attendance_db.py for the setup.
"""
import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.http.context import RequestContext
from kiara_api.marketing_insights import InsightsService
from kiara_api.marketing_meta_ads import ApproveInput, MetaAdsService, SettingsInput
from kiara_api.unified_inbox import ingest_message

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")
pytestmark = pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


def run(coroutine):
    return asyncio.run(coroutine)


class FakeMeta:
    """Graph API stand-in: records every call; numbers per media id."""

    def __init__(self):
        self.calls = []
        self.ad_spend = "0"
        self.conversations = 0
        self.ad_status = "ACTIVE"

    def __call__(self, method, path, *, version, token=None, params=None, body=None, timeout=20):
        self.calls.append((method, path, params or {}, body or {}))
        params = params or {}
        if method == "GET" and params.get("fields") == "access_token":
            return {"access_token": "page-token"}
        if path.endswith("/insights") and path.startswith("1790"):
            reach = {"17901": 900, "17902": 300, "17903": 1500, "17904": 200, "17905": 700}[path.split("/")[0]]
            return {"data": [{"name": "reach", "values": [{"value": reach}]}, {"name": "likes", "values": [{"value": reach // 10}]},
                             {"name": "comments", "values": [{"value": 4}]}, {"name": "saved", "values": [{"value": reach // 100}]},
                             {"name": "shares", "values": [{"value": 2}]}]}
        if path == "17841" and "followers_count" in params.get("fields", ""):
            return {"followers_count": 1250}
        if path == "me/permissions":
            return {"data": [{"permission": name, "status": "granted"} for name in
                             ("ads_management", "ads_read", "pages_manage_ads", "leads_retrieval")]}
        if path == "me/adaccounts":
            return {"data": [{"account_id": "555", "name": "Conta da Padaria", "currency": "BRL", "account_status": 1}]}
        if path == "act_555" and method == "GET":
            return {"name": "Conta da Padaria", "currency": "BRL"}
        if method == "POST" and path.startswith("act_555/"):
            return {"id": {"campaigns": "9001", "adsets": "9002", "adcreatives": "9003", "ads": "9004"}[path.split("/")[1]]}
        if method == "POST":
            return {"success": True}
        if path == "9004":
            return {"effective_status": self.ad_status}
        if path == "9004/insights":
            actions = [{"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": str(self.conversations)}]
            return {"data": [{"spend": self.ad_spend, "impressions": "5000", "reach": "3100", "clicks": "80", "actions": actions}]}
        if path == "777/leadgen_forms":
            return {"data": [{"id": "900", "name": "Orçamento", "status": "ACTIVE"}]}
        if path == "900/leads":
            return {"data": [{"id": "7001", "created_time": "2026-12-07T12:00:00+0000", "ad_id": "9004", "field_data": [
                {"name": "full_name", "values": ["Maria Souza"]}, {"name": "phone_number", "values": ["(41) 99876-5432"]},
                {"name": "email", "values": ["maria@exemplo.com"]}, {"name": "qual_bolo", "values": ["Aniversário"]}]}]}
        return {}


@pytest.fixture()
def world():
    import psycopg
    from cryptography.fernet import Fernet

    from kiara_api.adapters import postgres as adapter
    from kiara_api.integrations import IntegrationRepository

    org = uuid4()
    client_id = uuid4()
    posts = []
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,'Teste')", (org, f"mkt-{org}"))
        db.execute("""INSERT INTO marketing_clients(organization_id,id,name,fb_page_id,ig_user_id) VALUES (%s,%s,'Padaria','777','17841')""",
                   (org, client_id))
        kinds = ["post", "reels", "reels", "post", "campaign"]
        for index, kind in enumerate(kinds, start=1):
            post_id = uuid4()
            posts.append(post_id)
            db.execute(
                """INSERT INTO marketing_deliverables(organization_id,id,client_id,title,kind,status,publish_status,published_at,publish_result)
                   VALUES (%s,%s,%s,%s,%s,'published','published',%s,%s::jsonb)""",
                (org, post_id, client_id, f"Post {index}", kind, NOW - timedelta(days=index * 3, hours=index),
                 f'{{"instagram": {{"state": "done", "id": "1790{index}"}}}}'))
    adapter._ENSURED_ORGANIZATIONS.add(org)
    postgres = PostgresRepository(URL)
    vault = IntegrationRepository(postgres, Fernet.generate_key().decode())
    run(vault.save(str(org), "meta_publishing", {"access_token": "user-token"}))
    meta = FakeMeta()
    insights = InsightsService(postgres, vault, graph=meta, now=lambda: NOW)
    told = []

    class Push:
        async def notify(self, _org, title, body, url, tag=""):
            told.append((title, body))
            return 1

    ads = MetaAdsService(postgres, vault, insights, graph=meta, push=Push(), geocode=lambda _address: (-25.43, -49.27), now=lambda: NOW)
    context = RequestContext(user_id=str(uuid4()), organization_id=str(org), membership_id="m", role="owner", correlation_id="c")
    return {"org": str(org), "client": client_id, "posts": posts, "meta": meta, "insights": insights, "ads": ads, "told": told,
            "context": context, "postgres": postgres}


def test_metrics_learning_report_and_whatsapp_ads(world):
    org, client = world["org"], world["client"]
    outcome = run(world["insights"].sync_client(org, client))
    assert outcome == {"measured": 5, "connected": True, "followers": 1250}
    overview = run(world["insights"].overview(org, client))
    assert overview["followers"] == 1250 and overview["reach_60d"] == 900 + 300 + 1500 + 200 + 700
    assert [post["title"] for post in overview["posts"]][:2] == ["Post 1", "Post 2"]
    assert overview["lessons"] and "Post 3" in " ".join(overview["lessons"])  # the best post is named
    learned = run(world["insights"].learned(org, str(client)))
    assert learned.startswith("- ") and "Formato que mais engajou" in learned

    first = (NOW - timedelta(days=30)).date()
    month = run(world["insights"].month_results(org, client, first, NOW.date()))
    assert month["posts_measured"] == 5 and month["best"][0]["title"] == "Post 3" and month["followers"] == 1250

    ads = world["ads"]
    status = run(ads.save_settings(org, client, SettingsInput(ad_account_id="act_555", address="Rua X, 10, Curitiba", radius_km=4,
                                                               daily_budget_cents=2500, days=5, max_cost_per_conversation_cents=1500)))
    assert status["ad_account"] == {"id": "555", "name": "Conta da Padaria"} and status["missing_permissions"] == []
    assert status["settings"]["latitude"] == -25.43
    created = run(ads.suggest(org, client))
    assert len(created) == 3 and world["told"][-1][0] == "A Kiara sugere um anúncio"
    assert run(ads.suggest(org, client)) == []  # three already waiting
    suggestions = [ad for ad in run(ads.list_ads(org, client)) if ad["status"] == "suggested"]
    best = suggestions[0]
    assert best["daily_budget_cents"] == 2500 and "pessoas" in best["reason"]

    result = run(ads.approve(world["context"], UUID(best["id"]), ApproveInput(daily_budget_cents=3000, days=5, radius_km=4)))
    approved = next(ad for ad in result["ads"] if ad["id"] == best["id"])
    assert approved["status"] == "review"
    posts = [(path, body) for method, path, _params, body in world["meta"].calls if method == "POST" and path.startswith("act_555/")]
    assert [path for path, _ in posts] == ["act_555/campaigns", "act_555/adsets", "act_555/adcreatives", "act_555/ads"]
    adset = posts[1][1]
    assert adset["daily_budget"] == 3000 and adset["destination_type"] == "WHATSAPP" and adset["optimization_goal"] == "CONVERSATIONS"
    assert adset["targeting"]["geo_locations"]["custom_locations"][0]["radius"] == 4
    assert posts[2][1]["source_instagram_media_id"] and posts[2][1]["call_to_action"]["type"] == "WHATSAPP_MESSAGE"
    with pytest.raises(Exception):
        run(ads.approve(world["context"], UUID(best["id"]), ApproveInput(daily_budget_cents=3000, days=5, radius_km=4)))

    # A person writes from the ad: the WhatsApp contact is credited to it.
    async def write_from_ad():
        async with world["postgres"]._transaction(org) as connection:
            await ingest_message(connection, org, channel="whatsapp", identity="5541911112222", external_id="wamid.1",
                                 text="Oi, vi o anúncio", occurred_at=NOW, direction="inbound", name="João",
                                 metadata={"ad": {"source_id": "9004", "headline": "Bolos", "kind": "click_to_whatsapp"}})
    run(write_from_ad())

    # Hourly check: spent R$ 40 with no conversation, over twice the R$ 15 limit -> Kiara pauses and tells the owner.
    world["meta"].ad_spend = "40.00"
    outcome = run(ads.sync_client(org, client))
    assert outcome["paused"] == 1 and outcome["leads"] == 1
    assert any(method == "POST" and path == "9004" and body == {"status": "PAUSED"} for method, path, _p, body in world["meta"].calls)
    panel = run(ads.status(org, client))
    ad = next(item for item in panel["ads"] if item["id"] == best["id"])
    assert ad["status"] == "paused" and ad["paused_reason"].startswith("A Kiara pausou") and ad["spend_cents"] == 4000
    assert ad["leads"] == 2  # the WhatsApp conversation and the lead form answer, both from this ad
    titles = [title for title, _ in world["told"]]
    assert "Anúncio pausado pela Kiara" in titles and "Novo lead do formulário" in titles

    # The same lead form answer is never imported twice.
    assert run(ads.sync_client(org, client))["leads"] == 0
    social = run(ads.month_results(org, client, first, NOW.date()))
    assert social["spend_cents"] == 4000 and social["leads"] == 2


def test_cheap_ad_keeps_running(world):
    org, client = world["org"], world["client"]
    run(world["insights"].sync_client(org, client))
    ads = world["ads"]
    run(ads.save_settings(org, client, SettingsInput(ad_account_id="555", address="Rua X, 10, Curitiba")))
    created = run(ads.suggest(org, client))
    run(ads.approve(world["context"], UUID(created[0]), ApproveInput(daily_budget_cents=2000, days=7, radius_km=5)))
    world["meta"].ad_spend, world["meta"].conversations = "60.00", 10  # R$ 6 per conversation, under the R$ 15 limit
    assert run(ads.sync_client(org, client))["paused"] == 0
    ad = next(item for item in run(ads.list_ads(org, client)) if item["id"] == created[0])
    assert ad["status"] == "active" and ad["cost_per_conversation_cents"] == 600
