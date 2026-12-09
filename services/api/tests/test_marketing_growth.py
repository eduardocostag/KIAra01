"""Rules of the learning marketing and the WhatsApp ads (no database, Meta faked)."""
from datetime import UTC, date, datetime

import pytest

from kiara_api.marketing_calendar import plan_prompt
from kiara_api.marketing_insights import instagram_numbers, lessons
from kiara_api.marketing_meta_ads import AdsError, boost, conversations_from, lead_contact, should_pause, site_link
from kiara_api.marketing_publishing import MetaClient
from kiara_api.marketing_reports import Results, merge_social
from kiara_api.whatsapp_cloud import GraphError, ad_referral, cloud_messages


def test_pause_only_after_enough_spend():
    assert should_pause(2000, 0, 1500) == ""                    # R$ 20 spent: too early to judge
    assert "sem nenhuma conversa" in should_pause(3000, 0, 1500)
    assert "acima do seu limite" in should_pause(4000, 2, 1500)  # R$ 20 per conversation
    assert should_pause(6000, 10, 1500) == ""                    # R$ 6 per conversation


def test_conversations_and_lead_contact():
    actions = [{"action_type": "link_click", "value": "30"},
               {"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "7"}]
    assert conversations_from(actions) == 7 and conversations_from(None) == 0
    contact = lead_contact([{"name": "full_name", "values": ["Ana Lima"]}, {"name": "phone_number", "values": ["(41) 99876-5432"]},
                            {"name": "email", "values": ["Ana@Ex.com"]}, {"name": "qual_servico", "values": ["Corte"]}])
    assert contact == {"name": "Ana Lima", "phone": "5541998765432", "email": "ana@ex.com", "answers": "qual_servico: Corte"}
    assert lead_contact([{"name": "telefone_whatsapp", "values": ["+55 11 98888-7777"]}])["phone"] == "5511988887777"


def test_whatsapp_message_from_an_ad_carries_the_ad():
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "123"}, "contacts": [{"wa_id": "5541900000000", "profile": {"name": "João"}}],
        "messages": [{"from": "5541900000000", "id": "wamid.1", "type": "text", "timestamp": "1765000000", "text": {"body": "Oi"},
                      "referral": {"source_type": "ad", "source_id": "120200", "headline": "Bolos", "ctwa_clid": "x"}}]}}]}]}
    message = cloud_messages(payload, "123")[0]
    assert message["metadata"]["ad"]["source_id"] == "120200" and message["metadata"]["ad"]["headline"] == "Bolos"
    assert ad_referral({"source_type": "post", "source_id": "1"}) is None and ad_referral({"source_type": "ad", "source_id": "x"}) is None


def test_report_is_filled_with_real_numbers_without_overwriting_typed_ones():
    social = {"reach": 12400, "interactions": 830, "followers": 1250, "followers_gained": 48,
              "best": [{"title": "Bolo de pote", "reach": 5000, "interactions": 400}],
              "meta_ads": {"spend_cents": 15000, "conversations": 23, "sales": 3}}
    merged = merge_social(Results(engagement="3,2%"), social)
    assert merged.reach == "12.400 pessoas" and merged.followers == "+48 (total 1.250)" and merged.engagement == "3,2%"
    assert merged.ad_spend == "R$ 150,00" and merged.leads.startswith("23 conversas") and merged.sales.startswith("3 vendas")
    assert "Bolo de pote" in merged.other
    assert merge_social(Results(), None) == Results()


def test_lessons_need_data_and_name_what_worked():
    def post(title, kind, reach, interactions, saves=0, day=1, hour=10):
        return {"title": title, "kind": kind, "reach": reach, "interactions": interactions, "saves": saves,
                "published_at": datetime(2026, 12, day, hour + 3, tzinfo=UTC)}
    assert lessons([post("A", "post", 100, 5)]) == ""
    text = lessons([post("Bastidores da fornada", "reels", 3000, 400, saves=40, day=1), post("Promoção", "post", 500, 10, day=2, hour=19),
                    post("Receita", "reels", 2000, 250, day=3), post("Equipe", "post", 400, 8, day=4, hour=15),
                    post("Cliente feliz", "campaign", 900, 60, day=5)])
    assert "Formato que mais engajou: Reels" in text and "Bastidores da fornada" in text and "mais salvo" in text
    prompt = plan_prompt({"name": "Padaria"}, "", [date(2027, 1, 4)], ["instagram"], "", [], [], text)[1]["content"]
    assert "O que funcionou nas redes da empresa" in prompt and "Bastidores da fornada" in prompt
    assert "O que funcionou" not in plan_prompt({"name": "Padaria"}, "", [date(2027, 1, 4)], ["instagram"], "", [], [])[1]["content"]


def test_instagram_numbers_fall_back_to_basic_metrics_and_counters():
    asked = []

    def graph(method, path, **kwargs):
        metric = (kwargs.get("params") or {}).get("metric", "")
        asked.append(metric or (kwargs.get("params") or {}).get("fields"))
        if "views" in metric:
            raise GraphError(400, 100, "metric views is not supported")
        if metric:
            raise GraphError(400, 100, "no insights for album")
        return {"like_count": 12, "comments_count": 3}

    numbers = instagram_numbers(MetaClient("t", graph=graph), "1790")
    assert numbers["likes"] == 12 and numbers["interactions"] == 15 and len(asked) == 3


def test_failed_ad_creation_removes_what_was_created():
    calls = []

    def graph(method, path, **kwargs):
        calls.append((method, path, kwargs.get("body")))
        if path.endswith("/campaigns"):
            return {"id": "1"}
        if path.endswith("/adsets"):
            return {"id": "2"}
        if path.endswith("/adcreatives"):
            raise GraphError(400, 100, "Página sem WhatsApp")
        return {"success": True}

    with pytest.raises(AdsError):
        boost(MetaClient("t", graph=graph), ad_account="555", page_id="777", ig_user_id="17841", ig_media_id="1790", title="Bolo",
              daily_budget_cents=2000, days=7, latitude=-25.4, longitude=-49.2, radius_km=5, now=datetime(2026, 12, 7, tzinfo=UTC))
    assert calls[-1] == ("POST", "1", {"status": "DELETED"})
    assert calls[0][2]["status"] == "PAUSED" and calls[1][2]["status"] == "PAUSED"  # nothing ever spent while half-built


def test_connection_check_says_what_each_permission_unlocks():
    from kiara_api.marketing_publishing import capabilities, token_scopes
    assert capabilities(set()) is None  # Meta did not tell: nothing is claimed missing
    found = capabilities({"pages_manage_posts", "instagram_content_publish", "instagram_manage_insights", "pages_read_engagement", "ads_read"})
    assert found["publish"]["ok"] and found["insights"]["ok"]
    assert not found["ads"]["ok"] and found["ads"]["missing"] == ["ads_management", "pages_manage_ads"]
    assert found["leads"]["missing"] == ["leads_retrieval"]

    def graph(method, path, **kwargs):
        return {"data": {"expires_at": 0, "scopes": ["ads_read"]}}
    assert token_scopes(MetaClient("t", graph=graph), "t") == (0, {"ads_read"})

    def broken(method, path, **kwargs):
        raise GraphError(400, 190, "invalid")
    assert token_scopes(MetaClient("t", graph=broken), "t") == (0, set())


def _created(goal, website=""):
    calls = []

    def graph(method, path, **kwargs):
        calls.append((path, kwargs.get("body")))
        return {"id": str(len(calls))} if path.startswith("act_") else {"success": True}

    boost(MetaClient("t", graph=graph), ad_account="555", page_id="777", ig_user_id="17841", ig_media_id="1790", title="Bolo",
          daily_budget_cents=2000, days=7, latitude=-25.4, longitude=-49.2, radius_km=5, now=datetime(2026, 12, 7, tzinfo=UTC),
          goal=goal, website=website)
    return {path.rsplit("/", 1)[-1]: body for path, body in calls if path.startswith("act_")}


def test_ads_go_where_the_owner_wants_not_only_whatsapp():
    whatsapp = _created("whatsapp")
    assert whatsapp["adsets"]["destination_type"] == "WHATSAPP" and whatsapp["adcreatives"]["call_to_action"]["type"] == "WHATSAPP_MESSAGE"
    direct = _created("instagram_direct")
    assert direct["adsets"]["destination_type"] == "INSTAGRAM_DIRECT" and direct["adsets"]["optimization_goal"] == "CONVERSATIONS"
    assert direct["adcreatives"]["call_to_action"]["value"] == {"app_destination": "INSTAGRAM_DIRECT"}
    site = _created("website", "https://bolos.com.br")
    assert site["campaigns"]["objective"] == "OUTCOME_TRAFFIC" and site["adsets"]["destination_type"] == "WEBSITE"
    assert site["adcreatives"]["call_to_action"] == {"type": "LEARN_MORE", "value": {"link": "https://bolos.com.br"}}
    assert "promoted_object" not in site["adsets"]
    reach = _created("reach")
    assert reach["campaigns"]["objective"] == "OUTCOME_AWARENESS" and reach["adsets"]["optimization_goal"] == "REACH"
    assert "destination_type" not in reach["adsets"] and "call_to_action" not in reach["adcreatives"]
    with pytest.raises(AdsError):
        _created("website", "")


def test_pause_rule_follows_the_goal():
    assert "sem nenhuma visita ao site" in should_pause(3000, 0, 1500, "website")
    assert "Cada visita ao site" in should_pause(4000, 2, 1500, "website")
    assert should_pause(90000, 0, 1500, "reach") == ""  # reach has no cost per result: it runs its days
    assert "Direct" in should_pause(3000, 0, 1500, "instagram_direct")


def test_site_link_accepts_plain_addresses_only():
    assert site_link("www.bolos.com.br") == "https://www.bolos.com.br"
    assert site_link("http://Bolos.com.br/cardapio") == "https://bolos.com.br/cardapio"
    assert site_link("localhost") == "" and site_link("https://user:pw@x.com") == "" and site_link("") == ""


def _ad(title, *, status="active", goal="whatsapp", spend=0, results=0, impressions=0, clicks=0, frequency=0.0, kind="image",
        leads=0, sales_value=0, daily=2000, ends_at=None, month_spend=0, month_key="2026-12"):
    return {"title": title, "status": status, "goal": goal, "spend_cents": spend, "results": results, "conversations": results,
            "impressions": impressions, "clicks": clicks, "frequency": frequency, "preview_kind": kind, "leads": leads,
            "sales_value_cents": sales_value, "daily_budget_cents": daily, "ends_at": ends_at, "month_spend_cents": month_spend,
            "month_key": month_key}


def test_kiara_reads_the_ads_like_a_traffic_manager():
    from kiara_api.ads_playbook import learnings
    ads = [_ad("Promo", spend=8000, results=40, impressions=9000, clicks=200, kind="video", leads=4, sales_value=40000),
           _ad("Botox", spend=6000, results=10, impressions=8000, clicks=30, frequency=3.4, leads=1)]
    found = {item["title"] for item in learnings(ads)}
    assert "“Promo” se pagou 5,0×" in found
    assert "“Botox” está cansando" in found
    assert "Pouca gente clica em “Botox”" in found
    assert "Vídeo curto vence foto" in found
    assert "Os anúncios trazem conversa, mas poucas viram lead" in found
    assert learnings([_ad("Novo", spend=300, results=1, impressions=200)])[0]["title"] == "A Meta ainda está aprendendo"
    assert learnings([]) == []


def test_new_ad_must_fit_in_the_month_budget():
    from kiara_api.marketing_meta_ads import over_budget
    now = datetime(2026, 12, 20, 12, tzinfo=UTC)
    running = [_ad("Promo", daily=2000, ends_at="2026-12-25T12:00:00+00:00", month_spend=30000)]
    assert over_budget(running, 0, 5000, 7, now) == ""  # no budget set: nothing to enforce
    assert over_budget(running, 60000, 2000, 7, now) == ""  # 300 spent + 100 committed + 140 new <= 600
    message = over_budget(running, 50000, 2000, 7, now)
    assert "sobram R$ 100,00" in message and "R$ 500,00" in message


def test_month_pacing_and_next_steps():
    from kiara_api.ads_playbook import pacing, plan
    month = pacing(60000, 10000, 0, date(2026, 12, 20))
    assert month["pace"] == "abaixo do ritmo" and month["left_cents"] == 50000 and month["days_left"] == 12
    assert pacing(60000, 50000, 0, date(2026, 12, 10))["pace"] == "acima do ritmo"
    steps = [step["title"] for step in plan([], {"radius_km": 30}, pacing(0, 0, 0, date(2026, 12, 1)), has_site=False)]
    assert steps[:2] == ["Defina a verba do mês", "Comece pelo post que mais engajou"]
    assert "Reduza o raio" in steps


def test_pilot_moves_money_only_inside_the_approved_budget():
    from kiara_api.ads_playbook import pilot_moves
    now = datetime(2026, 12, 10, 12, tzinfo=UTC)
    old = "2026-12-01T12:00:00+00:00"

    def live(id_, spend, results, daily=2000, **extra):
        return {**_ad(id_, spend=spend, results=results, daily=daily, impressions=5000, clicks=150), "id": id_, "starts_at": old,
                "pilot_changed_at": None, **extra}

    month = {"budget_cents": 60000, "left_cents": 20000}
    cheap, pricey = live("cheap", 6000, 30), live("pricey", 6000, 6)
    moves = pilot_moves([cheap, pricey], 1500, month, now)
    assert moves == [{"kind": "shift", "from": "pricey", "to": "cheap", "cents": 600, "reason": moves[0]["reason"]}]
    assert "passei R$ 6,00/dia para o mais barato" in moves[0]["reason"]
    # no monthly budget: the pilot does nothing
    assert pilot_moves([cheap, pricey], 1500, {"budget_cents": 0}, now) == []
    # touched in the last 2 days: left alone (only the cheap one can still grow)
    assert [move["kind"] for move in pilot_moves([cheap, {**pricey, "pilot_changed_at": "2026-12-09T12:00:00+00:00"}], 1500, month, now)] == ["raise"]
    # alone and cheap: raise 20%, but only if the month still has room for it
    assert pilot_moves([cheap], 1500, month, now)[0]["kind"] == "raise"
    assert pilot_moves([cheap], 1500, {"budget_cents": 60000, "left_cents": 1000}, now) == []
    # tired creative is swapped, keeping its budget
    tired = live("tired", 6000, 30, frequency=3.5)
    assert pilot_moves([tired], 1500, month, now)[0] == {"kind": "replace", "ad": "tired", "daily_cents": 2000,
                                                          "reason": "As mesmas pessoas já viram 3,5 vezes: troquei por um post novo com a mesma verba."}
    # too new to judge
    assert pilot_moves([{**cheap, "starts_at": "2026-12-09T12:00:00+00:00"}], 1500, month, now) == []
