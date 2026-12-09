import asyncio
import io
import json
import urllib.parse
from datetime import date

import pytest

from kiara_api import marketing_ads as ads
from kiara_api import marketing_ai as ai
from kiara_api import marketing_autopilot as ap
from kiara_api.marketing_reports import Results, merge_ads


class FakeGoogle:
    def __init__(self, fail_token=None):
        self.calls, self.fail_token = [], fail_token

    def __call__(self, method, url, headers, data):
        body = data.decode() if data else ""
        self.calls.append((method, url, dict(headers), body))
        if url == ads.TOKEN_URL:
            if self.fail_token:
                return 400, {"error": self.fail_token}
            form = dict(urllib.parse.parse_qsl(body))
            if form["grant_type"] == "authorization_code":
                return 200, {"access_token": "at", "refresh_token": "rt", "expires_in": 3600}
            return 200, {"access_token": "at", "expires_in": 3600}
        if url.endswith("customers:listAccessibleCustomers"):
            return 200, {"resourceNames": ["customers/1112223333", "customers/9998887777"]}
        if url.endswith(":search"):
            query = json.loads(body)["query"]
            if "customer_client" in query:
                return 200, {"results": [
                    {"customerClient": {"id": "1112223333", "descriptiveName": "Padaria Sol", "manager": False, "currencyCode": "BRL"}},
                    {"customerClient": {"id": "5556667777", "descriptiveName": "MCC", "manager": True}}]}
            if "FROM customer" in query:
                cid = url.split("/customers/")[1].split("/")[0]
                return 200, {"results": [{"customer": {"id": cid, "descriptiveName": f"Conta {cid}", "manager": cid == "9998887777"}}]}
            if "metrics.cost_micros" in query:
                return 200, {"results": [
                    {"campaign": {"id": "11"}, "metrics": {"costMicros": "150000000", "impressions": "1000", "clicks": "50", "conversions": 4.0}}]}
            return 200, {"results": [
                {"campaign": {"id": "11", "name": "Pães", "status": "ENABLED", "advertisingChannelType": "SEARCH"},
                 "campaignBudget": {"id": "77", "amountMicros": "20000000"}},
                {"campaign": {"id": "12", "name": "Bolo", "status": "PAUSED", "advertisingChannelType": "DISPLAY"},
                 "campaignBudget": {"id": "78", "amountMicros": "10000000"}}]}
        if url.endswith(":mutate"):
            return 200, {"results": [{}]}
        return 404, {}


def creds(**extra):
    return {"client_id": "x.apps.googleusercontent.com", "client_secret": "s", "refresh_token": "r", **extra}


def test_google_ads_accounts_through_manager_and_direct():
    fake = FakeGoogle()
    client = ads.GoogleAdsClient(creds(login_customer_id="5556667777", developer_token="dev"), http=fake)
    assert client.accounts() == [{"customer_id": "1112223333", "name": "Padaria Sol", "currency": "BRL"}]
    search = [call for call in fake.calls if call[1].endswith(":search")][0]
    assert search[2]["login-customer-id"] == "5556667777" and search[2]["developer-token"] == "dev"
    assert "/v26/" in search[1] or ads.api_version() in search[1]
    fake = FakeGoogle()
    direct = ads.GoogleAdsClient(creds(), http=fake).accounts()
    assert [item["customer_id"] for item in direct] == ["1112223333"]  # the manager account is left out
    assert all("developer-token" not in call[2] for call in fake.calls if call[1] != ads.TOKEN_URL)
    assert len([call for call in fake.calls if call[1] == ads.TOKEN_URL]) == 1  # access token reused


def test_google_ads_campaigns_merge_budget_and_month_numbers():
    rows = ads.GoogleAdsClient(creds(), http=FakeGoogle()).campaigns("111-222-3333", date(2026, 12, 1), date(2026, 12, 6))
    first = rows[0]
    assert first["campaign_id"] == "11" and first["cost_micros"] == 150_000_000 and first["clicks"] == 50
    assert first["daily_budget_micros"] == 20_000_000 and first["budget_id"] == "77"
    assert rows[1]["cost_micros"] == 0 and rows[1]["status"] == "PAUSED"


def test_google_ads_mutations_shape():
    fake = FakeGoogle()
    client = ads.GoogleAdsClient(creds(), http=fake)
    client.set_status("1112223333", "11", "PAUSED")
    client.set_budget("1112223333", "77", 35_000_000)
    status, budget = [json.loads(call[3]) for call in fake.calls if call[1].endswith(":mutate")]
    assert status["operations"][0] == {"update": {"resourceName": "customers/1112223333/campaigns/11", "status": "PAUSED"},
                                       "updateMask": "status"}
    assert budget["operations"][0]["update"]["amountMicros"] == "35000000"


def test_google_ads_errors_are_explained():
    with pytest.raises(ads.AdsError, match="expirou"):
        ads.GoogleAdsClient(creds(), http=FakeGoogle(fail_token="invalid_grant")).access_token()
    assert "modo de teste" in ads.friendly_ads_error(403, {"error": {"details": [{"errors": [{"errorCode": {"authorizationError": "DEVELOPER_TOKEN_NOT_APPROVED"}}]}]}})
    assert "ativada" in ads.friendly_ads_error(403, {"error": {"message": "Google Ads API has not been used in project 1 before"}})
    assert ads.money(1_234_560_000) == "R$ 1.234,56"


def test_setup_input_accepts_only_kiara_callback():
    ok = ads.SetupInput(client_id="a.apps.googleusercontent.com", client_secret="s", redirect_uri="https://kiaraleads.com.br/app/marketing/integracoes/google",
                        login_customer_id="555-666-7777")
    assert ok.login_customer_id == "5556667777"
    for bad in ("https://evil.com/steal", "http://kiaraleads.com.br/app/marketing/integracoes/google",
                "https://kiaraleads.com.br/app/marketing/integracoes/google?x=1"):
        with pytest.raises(ValueError):
            ads.SetupInput(redirect_uri=bad)


class FakeVault:
    def __init__(self):
        self.data = {}

    async def credentials_for(self, organization_id, provider):
        return self.data.get((organization_id, provider))

    async def save(self, organization_id, provider, credentials):
        self.data[(organization_id, provider)] = dict(credentials)

    async def disconnect(self, organization_id, provider):
        self.data.pop((organization_id, provider), None)


def test_google_oauth_round_trip_checks_state():
    vault, fake = FakeVault(), FakeGoogle()
    service = ads.AdsService(None, vault, http=fake)
    url = asyncio.run(service.setup("org", ads.SetupInput(client_id="a.apps.googleusercontent.com", client_secret="s",
                                                          redirect_uri="https://k.com.br/app/marketing/integracoes/google")))["auth_url"]
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
    assert query["scope"] == ads.SCOPE and query["access_type"] == "offline"
    from kiara_api.http.errors import ApiError
    with pytest.raises(ApiError):
        asyncio.run(service.callback("org", ads.CallbackInput(code="abcde", state="wrong-state-123")))
    status = asyncio.run(service.callback("org", ads.CallbackInput(code="abcde", state=query["state"])))
    saved = vault.data[("org", "google_ads")]
    assert saved["refresh_token"] == "rt" and "oauth_state" not in saved and status["connected"]


def test_muse_is_used_and_kiara_takes_over_when_it_fails():
    calls = []

    def post(path, key, body, timeout):
        calls.append((path, key, body))
        if key.startswith("broken"):
            raise ai.MuseError("x")
        return {"choices": [{"message": {"content": "texto da Muse"}}]}

    async def fallback(conversation):
        return "texto da Kiara"

    vault = FakeVault()
    brain = ai.MarketingBrain(vault, fallback=fallback, post=post)
    convo = [{"role": "user", "content": "oi"}]
    assert asyncio.run(brain.for_org("org")(convo)) == "texto da Kiara"
    asyncio.run(brain.connect("org", ai.MuseInput(api_key="good-key-123")))
    assert calls[-1][2]["model"] == ai.DEFAULT_MODEL
    assert asyncio.run(brain.for_org("org")(convo)) == "texto da Muse"
    vault.data[("org", "meta_ai")]["api_key"] = "broken-key-1"
    assert asyncio.run(brain.for_org("org")(convo)) == "texto da Kiara"
    from kiara_api.http.errors import ApiError
    with pytest.raises(ApiError):
        asyncio.run(brain.connect("org2", ai.MuseInput(api_key="broken-key-2")))


def test_merge_ads_fills_only_blanks():
    numbers = {"cost_micros": 150_000_000, "spend": "R$ 150,00", "clicks": 50, "impressions": 1000, "conversions": 4.0}
    merged = merge_ads(Results(), numbers)
    assert merged.ad_spend == "R$ 150,00" and "50 cliques" in merged.other
    typed = merge_ads(Results(ad_spend="R$ 999"), numbers)
    assert typed.ad_spend == "R$ 999"
    assert merge_ads(Results(), {"cost_micros": 0, "clicks": 0}) == Results()


def test_plan_and_caption_parsing():
    text = 'Aqui: {"summary": "Plano", "pillars": [{"name": "Bastidores", "description": "Forno"}, "x"], "goals": ["Vender"], ' \
           '"channels": [{"name": "Instagram", "role": "vitrine"}], "next_90_days": ["Mês 1"]}'
    plan = ap.parse_marketing_plan(text)
    assert plan.summary == "Plano" and plan.pillars[0].name == "Bastidores" and plan.goals == ["Vender"]
    assert "Bastidores" in ap.plan_summary(plan.model_dump())
    assert ap.parse_marketing_plan("nada") is None
    assert ap.parse_caption('{"caption": "Oi gente"}') == "Oi gente"


def test_art_is_padded_to_instagram_ratios():
    from PIL import Image

    def jpeg(size):
        out = io.BytesIO()
        Image.new("RGB", size, (200, 10, 10)).save(out, "JPEG")
        return out.getvalue()

    tall = Image.open(io.BytesIO(ap.fit_for_instagram(jpeg((500, 1000)), "post")))
    assert abs(tall.width / tall.height - 0.8) < 0.01
    story = Image.open(io.BytesIO(ap.fit_for_instagram(jpeg((1000, 1000)), "stories")))
    assert abs(story.width / story.height - 0.5625) < 0.01
    square = Image.open(io.BytesIO(ap.fit_for_instagram(jpeg((800, 800)), "post")))
    assert square.size == (800, 800)


def test_autopilot_settings_validate():
    config = ap.AutopilotInput(enabled=True, channels=[" Instagram ", "Instagram", "Facebook"], publish_time="09:30")
    assert config.channels == ["Instagram", "Facebook"]
    with pytest.raises(ValueError):
        ap.AutopilotInput(publish_time="25:00")
    assert ap.next_month(date(2026, 12, 31)) == date(2027, 1, 1) and ap.previous_month(date(2027, 1, 5)) == date(2026, 12, 1)


def test_google_one_click_uses_kiara_app_without_copying_its_keys(monkeypatch):
    monkeypatch.setenv("GOOGLE_ADS_CLIENT_ID", "kiara.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_ADS_CLIENT_SECRET", "kiara-secret")
    monkeypatch.setenv("GOOGLE_ADS_DEVELOPER_TOKEN", "devtoken")
    vault, fake = FakeVault(), FakeGoogle()
    service = ads.AdsService(None, vault, http=fake)
    assert asyncio.run(service.status("org"))["one_click"] is True
    url = asyncio.run(service.setup("org", ads.SetupInput(redirect_uri="https://k.com.br/app/marketing/integracoes/google")))["auth_url"]
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
    assert query["client_id"] == "kiara.apps.googleusercontent.com"
    stored = vault.data[("org", "google_ads")]
    assert stored["platform"] == "1" and "client_secret" not in stored and "developer_token" not in stored
    asyncio.run(service.callback("org", ads.CallbackInput(code="abcde", state=query["state"])))
    saved = vault.data[("org", "google_ads")]
    assert saved["refresh_token"] == "rt" and "client_secret" not in saved
    token_call = [call for call in fake.calls if call[1] == ads.TOKEN_URL][0]
    assert "client_secret=kiara-secret" in token_call[3]
