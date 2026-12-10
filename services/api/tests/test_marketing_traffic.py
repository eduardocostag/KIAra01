"""Paid traffic inside Campanha completa: the media plan, Google's limits and the one-request Google campaign."""
from datetime import date

from kiara_api import marketing_traffic as traffic

PIECES = [{"day": 1, "kind": "post", "title": "Abertura"}, {"day": 3, "kind": "stories", "title": "Bastidores"},
          {"day": 5, "kind": "reels", "title": "Antes e depois"}, {"day": 9, "kind": "post", "title": "Último dia"}]


def test_money_is_split_between_meta_and_google_and_never_passes_the_budget():
    plan = traffic.media_plan(60000, PIECES, 10, [2], meta_ready=True, google_ready=True)
    assert plan["google"] == {"daily_cents": 2400, "days": 10, "total_cents": 24000}  # 40% to people already searching
    assert [(ad["n"], ad["days"]) for ad in plan["meta"]["ads"]] == [(2, 6)]  # the traffic manager's pick, until the end
    assert plan["total_cents"] <= 60000 and plan["meta"]["total_cents"] <= 36000


def test_without_a_pick_the_first_and_middle_strong_posts_are_promoted():
    plan = traffic.media_plan(30000, PIECES, 10, [], meta_ready=True, google_ready=False)
    assert plan["google"] is None and [ad["n"] for ad in plan["meta"]["ads"]] == [0, 2]  # stories and the last day are left out
    assert "Google ficou de fora" in " ".join(plan["notes"])


def test_small_budget_goes_where_it_still_works():
    plan = traffic.media_plan(9000, PIECES, 10, [], meta_ready=True, google_ready=True)
    assert plan["google"] is None and "pequena para o Google" in plan["notes"][0]  # R$ 3.60/day is too little for search
    assert len(plan["meta"]["ads"]) == 1  # two ads would get less than R$ 6/day each
    assert traffic.media_plan(5000, PIECES, 10, [], meta_ready=False, google_ready=True)["google"] is None
    nothing = traffic.media_plan(50000, PIECES, 10, [], meta_ready=False, google_ready=False)
    assert nothing["meta"] is None and nothing["google"] is None and "conecte" in nothing["notes"][0]
    assert traffic.media_plan(0, PIECES, 10, [], meta_ready=True, google_ready=True)["notes"] == []


def test_google_limits_are_enforced_on_whatever_the_model_writes():
    shaped = traffic.shape_google({
        "keywords": ["Dentista perto de mim", "dentista perto de mim", "clareamento dental!", "implante", "a b c d e f g h i j k"],
        "negatives": ["grátis", "curso", "implante"],
        "headlines": ["Clareamento em Curitiba!", "AGENDE HOJE", "Um título longo demais para o Google aceitar", "Dentista de confiança"],
        "descriptions": ["Atendimento com hora marcada. Agende pelo WhatsApp.", "x" * 91, "Sorriso mais branco com segurança."]})
    assert shaped["keywords"] == ["dentista perto de mim", "clareamento dental", "implante"]
    assert shaped["negatives"] == ["grátis", "curso"]  # a negative never blocks one of our own keywords
    assert shaped["headlines"] == ["Clareamento em Curitiba", "Agende hoje", "Dentista de confiança"]
    assert len(shaped["descriptions"]) == 2
    assert traffic.shape_google({"keywords": ["a"], "headlines": [], "descriptions": []}) is None

    fixed = traffic.apply_google_fixes(shaped, {0: "Clareamento dental", 3: "Fale com a gente hoje mesmo.", 1: "x" * 40})
    assert fixed == 2 and shaped["headlines"][0] == "Clareamento dental" and shaped["descriptions"][0] == "Fale com a gente hoje mesmo."


def test_the_google_campaign_is_one_atomic_request_that_ends_by_itself():
    google = {"keywords": ["dentista"], "negatives": ["grátis"], "headlines": ["A", "B", "C"], "descriptions": ["D", "E"]}
    operations = traffic.google_search_operations("123-456-7890", google, name="Kiara · Natal", daily_cents=2500,
                                                  start=date(2026, 12, 12), end=date(2026, 12, 21), final_url="https://sorriso.com.br",
                                                  latitude=-25.43, longitude=-49.27, radius_km=8)
    budget = operations[0]["campaignBudgetOperation"]["create"]
    campaign = operations[1]["campaignOperation"]["create"]
    assert budget["amountMicros"] == "25000000" and budget["resourceName"] == "customers/1234567890/campaignBudgets/-1"
    assert campaign["advertisingChannelType"] == "SEARCH" and campaign["networkSettings"]["targetContentNetwork"] is False
    assert campaign["endDateTime"] == "2026-12-21 23:59:59"
    assert campaign["containsEuPoliticalAdvertising"] == "DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING"
    proximity = operations[3]["campaignCriterionOperation"]["create"]["proximity"]
    assert proximity["geoPoint"]["latitudeInMicroDegrees"] == -25430000 and proximity["radius"] == 8.0
    assert operations[4]["campaignCriterionOperation"]["create"]["negative"] is True
    ad = operations[-1]["adGroupAdOperation"]["create"]["ad"]
    assert ad["finalUrls"] == ["https://sorriso.com.br"] and len(ad["responsiveSearchAd"]["headlines"]) == 3
    answer = {"mutateOperationResponses": [{"campaignBudgetResult": {"resourceName": "customers/1/campaignBudgets/9"}},
                                           {"campaignResult": {"resourceName": "customers/1/campaigns/777"}}]}
    assert traffic.google_campaign_id(answer) == "777"


def test_google_money_still_to_spend_counts_only_this_month():
    launches = [{"status": "active", "daily_budget_cents": 1000, "starts_on": date(2026, 12, 20), "ends_on": date(2027, 1, 10)},
                {"status": "failed", "daily_budget_cents": 5000, "starts_on": date(2026, 12, 1), "ends_on": date(2026, 12, 31)},
                {"status": "active", "daily_budget_cents": 2000, "starts_on": date(2026, 12, 1), "ends_on": date(2026, 12, 5)}]
    assert traffic.committed_google_cents(launches, date(2026, 12, 9)) == 12 * 1000  # 20 to 31 Dec; the ended one adds nothing


def test_traffic_choice_keeps_only_posts_that_can_be_ads():
    shaped = traffic.shape_traffic({"promote": [{"n": 2, "why": "stories"}, {"n": 3, "why": "prova"}, {"n": 3}, {"n": 4}],
                                    "audience": "25-55", "rule": "pausar acima de R$ 15"}, PIECES, 10)
    assert shaped["picks"] == [2] and shaped["reasons"] == {2: "prova"}  # stories and the last day (1 day left) are not ads
