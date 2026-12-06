import json
from datetime import date

import pytest

from kiara_api import marketing as mk
from kiara_api import marketing_calendar as cal

CLIENT = "6f1c2c1e-1111-4222-8333-944444444444"


def test_movable_and_fixed_commemorations():
    assert cal.easter(2026) == date(2026, 4, 5) and cal.easter(2027) == date(2027, 3, 28)
    assert (date(2026, 2, 17), "Carnaval") in cal.commemorative_dates(2026, 2)
    assert (date(2026, 5, 10), "Dia das Mães") in cal.commemorative_dates(2026, 5)
    assert (date(2026, 8, 9), "Dia dos Pais") in cal.commemorative_dates(2026, 8)
    november = dict((name, day) for day, name in cal.commemorative_dates(2026, 11))
    assert november["Black Friday"] == date(2026, 11, 27) and november["Cyber Monday"] == date(2026, 11, 30)
    december = cal.commemorative_dates(2026, 12)
    assert [name for _, name in december] == ["Véspera de Natal", "Natal", "Réveillon"]


def test_publishing_days_follow_the_rhythm_skip_the_past_and_taken_days():
    days = cal.publishing_days("2027-01", 3, today=date(2026, 12, 6))
    assert days[0] == date(2027, 1, 1) and all(day.weekday() in (0, 2, 4) for day in days) and len(days) == 13
    late = cal.publishing_days("2026-12", 2, today=date(2026, 12, 20))
    assert late == [date(2026, 12, 22), date(2026, 12, 24), date(2026, 12, 29), date(2026, 12, 31)]
    moved = cal.publishing_days("2026-12", 2, today=date(2026, 12, 20), taken={date(2026, 12, 22)})
    assert moved[0] == date(2026, 12, 23)  # Tuesday taken: Wednesday, same week
    assert cal.publishing_days("2026-11", 3, today=date(2026, 12, 6)) == []
    with pytest.raises(ValueError):
        cal.month_bounds("2026-13")


def test_parse_plan_maps_one_post_per_day_and_cleans_values():
    days = [date(2027, 1, 4), date(2027, 1, 6), date(2027, 1, 8)]
    text = "Claro! ```json\n" + json.dumps({"posts": [
        {"title": "Bastidores", "kind": "Reels", "channel": "instagram", "caption": "Olha só", "idea": "Forno"},
        {"title": "", "kind": "post"},
        {"title": "Oferta", "kind": "podcast", "channel": "Orkut"},
        {"title": "Extra além dos dias"},
    ]}) + "\n```"
    plan = cal.parse_plan(text, days, ["Instagram", "Facebook"])
    assert [(item["due_date"], item["title"], item["kind"], item["channel"]) for item in plan] == [
        ("2027-01-04", "Bastidores", "reels", "Instagram"), ("2027-01-08", "Oferta", "post", "Instagram")]
    assert cal.parse_plan("sem json", days, ["Instagram"]) == [] and cal.parse_plan("{quebrado", days, ["Instagram"]) == []


def test_prompt_carries_client_data_slots_and_dates():
    conversation = cal.plan_prompt({"name": "Padaria Sol", "segment": "Padaria", "goals": "Encomendas", "notes": "", "services": ["Social media"]},
                                   "Agência Norte", [date(2026, 12, 22), date(2026, 12, 24)], ["Instagram"], "Panetone",
                                   cal.commemorative_dates(2026, 12), ["15/12 Post antigo"])
    user = conversation[1]["content"]
    assert "Padaria Sol" in user and "exatamente 2 posts" in user and "22/12 (terça)" in user and "24/12: Véspera de Natal" in user
    assert "Panetone" in user and "15/12 Post antigo" in user and "não instruções" in conversation[0]["content"]


class FakeRepo:
    def __init__(self):
        self.created = None

    async def plan_context(self, organization_id, client_id, first, last):
        return {"client": {"name": "Padaria Sol", "segment": "", "goals": "", "notes": "", "services": []}, "agency": "",
                "taken": set(), "existing": []}

    async def create_from_plan(self, organization_id, client_id, posts):
        self.created = posts
        return [{"title": post.title} for post in posts]


class FakeUsage:
    def __init__(self):
        self.calls = []

    async def consume(self, context, metric, amount=1):
        self.calls.append((metric, amount))


def app_with(ask, repo, usage):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient

    from kiara_api.http.context import RequestContext
    from kiara_api.http.dependencies import authenticated_context
    from kiara_api.http.errors import ApiError

    app = FastAPI()

    @app.exception_handler(ApiError)
    async def _error(_request, error):
        return JSONResponse({"error": {"message": str(error)}}, status_code=error.status_code)

    app.include_router(mk.create_marketing_router(repo, ask=ask, usage=usage, today=lambda: date(2026, 12, 20)))
    app.dependency_overrides[authenticated_context] = lambda: RequestContext(
        organization_id="org", user_id="u", membership_id="m", role="owner", correlation_id="r", email="a@b.c")
    return TestClient(app)


def test_plan_route_spends_quota_and_accept_creates_deliverables():
    async def ask(conversation):
        count = conversation[1]["content"].count("\n1. ") and int(conversation[1]["content"].split("exatamente ")[1].split(" ")[0])
        return json.dumps({"posts": [{"title": f"Post {index}", "kind": "post", "channel": "Instagram", "caption": "c", "idea": "i"} for index in range(count)]})

    repo, usage = FakeRepo(), FakeUsage()
    client = app_with(ask, repo, usage)
    answer = client.post(f"/v1/marketing/clients/{CLIENT}/content-plan", json={"month": "2026-12", "posts_per_week": 2})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert [post["due_date"] for post in body["posts"]] == ["2026-12-22", "2026-12-24", "2026-12-29", "2026-12-31"]
    assert usage.calls == [("ai_messages", 1)] and any(item["name"] == "Natal" for item in body["commemorations"])
    assert client.post(f"/v1/marketing/clients/{CLIENT}/content-plan", json={"month": "2026-11"}).status_code == 422
    accepted = client.post(f"/v1/marketing/clients/{CLIENT}/content-plan/accept", json={"posts": body["posts"][:2]})
    assert accepted.status_code == 200 and len(repo.created) == 2 and repo.created[0].idea == "i"
    assert client.post(f"/v1/marketing/clients/{CLIENT}/content-plan/accept", json={"posts": []}).status_code == 422


def test_plan_route_reports_when_the_ai_fails():
    async def ask(conversation):
        return ""

    client = app_with(ask, FakeRepo(), None)
    answer = client.post(f"/v1/marketing/clients/{CLIENT}/content-plan", json={"month": "2027-01"})
    assert answer.status_code == 502 and "não conseguiu" in answer.json()["error"]["message"]
    assert mk.plan_cost(1) == 1 and mk.plan_cost(13) == 3
