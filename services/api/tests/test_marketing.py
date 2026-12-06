from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from kiara_api import marketing as mk

TODAY = date(2026, 12, 5)
CLIENT = "6f1c2c1e-1111-4222-8333-944444444444"


def client(status="active", fee=300000, renewal=None, cid=CLIENT):
    return {"id": cid, "status": status, "monthly_fee_cents": fee, "renewal_date": renewal}


def item(status="todo", due=None, cid=CLIENT):
    return {"client_id": cid, "status": status, "due_date": due}


def test_summary_counts_only_billed_clients_and_open_work():
    clients = [client(fee=300000, renewal="2026-12-20"), client(status="at_risk", fee=100000, renewal="2027-03-01", cid="b"),
               client(status="paused", fee=999999, renewal="2026-12-10", cid="c"), client(status="churned", fee=5, cid="d")]
    items = [item(due="2026-12-01"), item(due="2026-12-04", cid="b"), item(status="published", due="2026-11-01"),
             item(due="2026-12-09"), item(status="review", due="2026-12-05"), item()]
    s = mk.summarize(clients, items, TODAY)
    assert s["active_clients"] == 2 and s["monthly_revenue_cents"] == 400000 and s["average_fee_cents"] == 200000
    assert s["at_risk_clients"] == 1
    assert s["renewals_next_30_days"] == 1  # the paused client renewing does not count
    assert s["open_deliverables"] == 5 and s["late_deliverables"] == 2 and s["due_this_week"] == 2
    assert s["waiting_approval"] == 1 and s["late_by_client"] == {CLIENT: 1, "b": 1}


def test_empty_portfolio():
    s = mk.summarize([], [], TODAY)
    assert s["active_clients"] == 0 and s["average_fee_cents"] == 0 and s["late_by_client"] == {}


def test_inputs_are_cleaned_and_validated():
    data = mk.ClientInput.model_validate({"name": "  Padaria Sol ", "services": ["Social media", " social media ", "", "Tráfego pago"],
                                         "renewal_date": "2027-01-10", "unknown": 1})
    assert data.name == "Padaria Sol" and data.services == ["Social media", "Tráfego pago"] and data.renewal_date == date(2027, 1, 10)
    for bad in ({"name": "   "}, {"name": "X", "status": "lost"}, {"name": "X", "monthly_fee_cents": -1}):
        with pytest.raises(ValidationError):
            mk.ClientInput.model_validate(bad)
    with pytest.raises(ValidationError):
        mk.DeliverableInput.model_validate({"client_id": "not-a-uuid", "title": "Post"})
    with pytest.raises(ValidationError):
        mk.DeliverableInput.model_validate({"client_id": CLIENT, "title": "Post", "kind": "podcast"})
    assert mk.DeliverableInput.model_validate({"client_id": CLIENT, "title": " Carrossel Natal "}).title == "Carrossel Natal"


def test_migration_matches_the_allowed_values():
    sql = (Path(__file__).parents[1] / "migrations" / "0041_marketing_agency.sql").read_text(encoding="utf-8")
    assert sql.lstrip().startswith("BEGIN;") and sql.rstrip().endswith("COMMIT;")
    assert "FORCE ROW LEVEL SECURITY" in sql and "kiara.current_organization_id()" in sql
    for values in (mk.ClientStatus, mk.DeliverableKind, mk.DeliverableStatus):
        for value in values.__args__:
            assert f"'{value}'" in sql


def test_preview_link_and_client_text():
    data = mk.DeliverableInput.model_validate({"client_id": CLIENT, "title": "Post", "preview_url": " https://canva.com/d/abc ", "caption": " Oi "})
    assert data.preview_url == "https://canva.com/d/abc" and data.caption == "Oi"
    for bad in ("javascript:alert(1)", "canva.com/x", "https://a b"):
        with pytest.raises(ValidationError):
            mk.DeliverableInput.model_validate({"client_id": CLIENT, "title": "Post", "preview_url": bad})


class FakeRepository:
    def __init__(self):
        self.calls = []

    async def public_view(self, token):
        self.calls.append(("view", token))
        return {"agency": "Agência X", "client": "Padaria", "pending": [], "answered": []}

    async def public_decide(self, token, deliverable_id, decision, comment, author):
        self.calls.append(("decide", token, deliverable_id, decision, comment, author))
        return {"ok": True, "decision": decision}


def public_client(repository):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from kiara_api.http.errors import ApiError

    app = FastAPI()

    @app.exception_handler(ApiError)
    async def _error(_request, error):  # same shape the real app answers
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": {"message": str(error)}}, status_code=getattr(error, "status_code", 400))

    app.include_router(mk.create_marketing_public_router(repository))
    return TestClient(app)


def test_public_approval_needs_no_login_and_changes_need_a_comment():
    repository = FakeRepository()
    client = public_client(repository)
    token = "a" * 43
    assert client.get(f"/v1/public/marketing/approvals/{token}").json()["client"] == "Padaria"
    path = f"/v1/public/marketing/approvals/{token}/deliverables/{CLIENT}"
    assert client.post(path, json={"decision": "changes", "comment": "  "}).status_code == 422
    assert client.post(path, json={"decision": "maybe"}).status_code == 422
    answer = client.post(path, json={"decision": "changes", "comment": " Trocar a foto ", "author": "Ana"})
    assert answer.status_code == 200 and repository.calls[-1] == ("decide", token, CLIENT, "changes", "Trocar a foto", "Ana")
    assert client.post(path, json={"decision": "approved"}).json()["decision"] == "approved"


def test_link_secret_is_stored_only_as_a_hash_in_the_shared_index():
    assert mk.token_hash("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert mk.TOKEN_PATTERN.match("x" * 43) and not mk.TOKEN_PATTERN.match("x" * 10) and not mk.TOKEN_PATTERN.match("../" * 15)
    sql = (Path(__file__).parents[1] / "migrations" / "0042_marketing_approvals.sql").read_text(encoding="utf-8")
    assert sql.lstrip().startswith("BEGIN;") and sql.rstrip().endswith("COMMIT;")
    assert "token_hash text PRIMARY KEY" in sql and "FOR SELECT TO %I USING (true)" in sql
    assert "'approved', 'changes'" in sql
