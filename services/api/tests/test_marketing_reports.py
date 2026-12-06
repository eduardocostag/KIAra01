import json
from datetime import date
from uuid import UUID

from kiara_api import marketing_reports as rp

CLIENT = "6f1c2c1e-1111-4222-8333-944444444444"
NOV = (date(2026, 11, 1), date(2026, 11, 30))


def item(title, due, status, kind="post", channel="Instagram"):
    return {"title": title, "due_date": due, "status": status, "kind": kind, "channel": channel}


def test_metrics_count_the_month_late_work_answers_and_next_month():
    deliverables = [item("A", "2026-11-03", "published"), item("B", "2026-11-10", "approved", "reels"), item("C", "2026-11-20", "todo"),
                    item("D", "2026-11-28", "review", channel=""), item("Out", "2026-10-30", "published"), item("Dez", "2026-12-02", "todo")]
    feedback = [{"deliverable_id": "b", "decision": "approved", "created_at": "2026-11-11T10:00:00Z"},
                {"deliverable_id": "c", "decision": "changes", "created_at": "2026-11-15T10:00:00Z"},
                {"deliverable_id": "c", "decision": "approved", "created_at": "2026-11-18T10:00:00Z"},
                {"deliverable_id": "z", "decision": "approved", "created_at": "2026-10-05T10:00:00Z"}]
    m = rp.compute_metrics(deliverables, feedback, *NOV, today=date(2026, 12, 6))
    assert (m["planned"], m["done"], m["published"], m["pending"], m["late"], m["completion_rate"]) == (4, 2, 1, 2, 2, 50)
    assert m["by_kind"] == {"post": 1, "reels": 1} and m["by_channel"] == {"Instagram": 2}
    assert m["approvals"] == 2 and m["changes_requested"] == 1 and m["first_time_approval_rate"] == 50
    assert [entry["title"] for entry in m["delivered"]] == ["A", "B"] and m["next_month"]["count"] == 1
    current = rp.compute_metrics(deliverables, [], *NOV, today=date(2026, 11, 21))
    assert current["late"] == 1  # mid-month: only what is due before today counts as late
    empty = rp.compute_metrics([], [], *NOV, today=date(2026, 12, 6))
    assert empty["completion_rate"] is None and empty["first_time_approval_rate"] is None


def test_prompt_uses_only_given_numbers_and_parse_cleans_lists():
    metrics = rp.compute_metrics([item("Carrossel de Natal", "2026-11-03", "published")], [], *NOV, today=date(2026, 12, 6))
    convo = rp.report_prompt({"name": "Padaria Sol", "segment": "Padaria", "goals": "Encomendas"}, "Agência Norte", "novembro de 2026",
                             metrics, rp.Results(reach="12.400", other="Campanha de Natal começou"))
    user = convo[1]["content"]
    assert "Padaria Sol (Padaria)" in user and "Alcance: 12.400" in user and "Carrossel de Natal" in user and "Campanha de Natal" in user
    assert "não cite números" not in user
    assert "não cite números" in rp.report_prompt({"name": "X"}, "", "novembro de 2026", metrics, rp.Results())[1]["content"]
    parsed = rp.parse_report('ok {"summary": " Mês forte ", "highlights": ["- 12 posts", "", "• Natal"], "next_steps": "Reels\\nAnúncios"}')
    assert parsed == {"summary": "Mês forte", "highlights": "12 posts\nNatal", "next_steps": "Reels\nAnúncios"}
    assert rp.parse_report("nada") is None and rp.parse_report('{"summary": ""}') is None
    assert rp.month_label(date(2026, 11, 1)) == "novembro de 2026"


class FakeRepo:
    def __init__(self):
        self.saved = None

    async def month_data(self, organization_id, client_id):
        return {"client": {"name": "Padaria"}, "agency": "", "feedback": [],
                "deliverables": [item("A", "2026-11-03", "published")]}

    async def stored_results(self, organization_id, client_id, first):
        return rp.Results(reach="9.000")

    async def save_generated(self, organization_id, client_id, first, metrics, results, text):
        self.saved = (client_id, first, metrics, results, text)
        return {"id": "r1"}

    async def get(self, organization_id, report_id):
        return {"id": report_id, "summary": self.saved[4]["summary"]}


class FakeUsage:
    def __init__(self):
        self.calls = []

    async def consume(self, context, metric, amount=1):
        self.calls.append(metric)


def client_for(ask, repo, usage=None):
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

    app.include_router(rp.create_marketing_reports_router(repo, ask=ask, usage=usage, today=lambda: date(2026, 12, 6)))
    app.dependency_overrides[authenticated_context] = lambda: RequestContext(
        organization_id="org", user_id="u", membership_id="m", role="owner", correlation_id="r", email="a@b.c")
    return TestClient(app)


def test_generate_builds_metrics_asks_once_and_keeps_typed_results():
    prompts = []

    async def ask(conversation):
        prompts.append(conversation[1]["content"])
        return json.dumps({"summary": "Resumo", "highlights": ["x"], "next_steps": ["y"]})

    repo, usage = FakeRepo(), FakeUsage()
    client = client_for(ask, repo, usage)
    answer = client.post("/v1/marketing/reports", json={"client_id": CLIENT, "month": "2026-11"})
    assert answer.status_code == 200 and answer.json()["report"]["summary"] == "Resumo"
    client_id, first, metrics, results, _text = repo.saved
    assert client_id == UUID(CLIENT) and first == date(2026, 11, 1) and metrics["done"] == 1 and results is None
    assert "Alcance: 9.000" in prompts[0] and usage.calls == ["ai_messages"]  # results typed before reach the AI
    assert client.post("/v1/marketing/reports", json={"client_id": CLIENT, "month": "2027-01"}).status_code == 422
    assert client.post("/v1/marketing/reports", json={"client_id": CLIENT, "month": "nov"}).status_code == 422


def test_generate_reports_ai_failure():
    async def ask(conversation):
        return "desculpe"

    answer = client_for(ask, FakeRepo()).post("/v1/marketing/reports", json={"client_id": CLIENT, "month": "2026-11"})
    assert answer.status_code == 502


def test_migration_shape():
    from pathlib import Path
    sql = (Path(__file__).parents[1] / "migrations" / "0043_marketing_reports.sql").read_text(encoding="utf-8")
    assert sql.lstrip().startswith("BEGIN;") and sql.rstrip().endswith("COMMIT;") and "FORCE ROW LEVEL SECURITY" in sql
    assert "UNIQUE (organization_id, client_id, month)" in sql and "'draft', 'published'" in sql
