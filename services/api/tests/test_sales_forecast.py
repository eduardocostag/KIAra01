"""Kiara Closer stage 3: chance of closing, month forecast and the win/loss report (rules + real Postgres)."""
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.http.context import RequestContext
from kiara_api.sales_forecast import SalesForecast, chance, proposal_cents

from test_attendance_db import OWNER_URL, URL, workspace


def test_chance_follows_real_signals():
    assert chance("won") == (100, ["Venda fechada"]) and chance("lost")[0] == 0
    base, _ = chance("opportunity")
    opened, reasons = chance("opportunity", proposal={"views": 3, "sent_at": datetime.now(UTC)}, temperature="hot")
    assert opened > base and "Abriu a proposta 3×" in reasons and "Lead quente" in reasons
    stalled, reasons = chance("opportunity", sheet={"missing": ["Prazo", "Quem decide"], "objections": ["caro"]}, idle_days=20)
    assert stalled < base and "20 dias sem contato" in reasons and "Falta saber: prazo, quem decide" in reasons
    assert 2 <= chance("new", temperature="cold", idle_days=30)[0] <= 95


def test_proposal_total_only_with_plain_prices():
    assert proposal_cents({"items": [{"price": "R$ 1.500,00"}, {"price": "R$ 250"}]}) == 175000
    assert proposal_cents({"items": [{"price": "sob consulta"}]}) is None


pg = pytest.mark.skipif(not URL or "55432" not in URL, reason="needs the disposable test database")


@pg
def test_report_counts_wins_losses_and_forecast():
    import psycopg
    org = workspace()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO sales_profiles(organization_id,average_deal_cents) VALUES(%s,50000) ON CONFLICT (organization_id) DO UPDATE SET average_deal_cents=50000", (org,))
        ids = {}
        for name, stage in (("Ana", "opportunity"), ("Bia", "qualified"), ("Caio", "contacted"), ("Duda", "contacted"), ("Eva", "new")):
            consumer = db.execute("INSERT INTO consumers(organization_id,display_name) VALUES(%s,%s) RETURNING id", (org, name)).fetchone()[0]
            ids[name] = db.execute("INSERT INTO pipeline_entries(organization_id,consumer_id,stage) VALUES(%s,%s,%s) RETURNING id",
                                   (org, consumer, stage)).fetchone()[0]
        db.execute("INSERT INTO proposals(organization_id,pipeline_entry_id,token,content,views,sent_at) VALUES(%s,%s,%s,%s,2,now())",
                   (org, ids["Ana"], "t" * 32, json.dumps({"items": [{"name": "Clareamento", "price": "R$ 900,00"}]})))
        # the trigger records every change: Caio is won, Duda lost because of the price
        db.execute("UPDATE pipeline_entries SET stage='won',deal_value_cents=120000 WHERE id=%s", (ids["Caio"],))
        db.execute("UPDATE pipeline_entries SET stage='lost' WHERE id=%s", (ids["Duda"],))
        db.execute("INSERT INTO deal_sheets(organization_id,pipeline_entry_id,sheet) VALUES(%s,%s,%s)",
                   (org, ids["Duda"], json.dumps({"loss": {"reason": "preco", "label": "Preço"}})))
        events = db.execute("SELECT count(*) FROM pipeline_stage_events WHERE organization_id=%s", (org,)).fetchone()[0]
    assert events == 7  # 5 created + 2 changes

    context = RequestContext(user_id=str(uuid4()), organization_id=org, membership_id="m", role="owner", correlation_id="t")
    report = __import__("asyncio").run(SalesForecast(PostgresRepository(URL)).report(context, 30))
    assert report["won"] == 1 and report["lost"] == 1 and report["win_rate"] == 50
    assert report["month_won_cents"] == 120000
    assert report["loss_reasons"] == [{"reason": "preco", "label": "Preço", "total": 1}]
    ana = next(deal for deal in report["deals"] if deal["name"] == "Ana")
    assert ana["value_cents"] == 90000 and ana["value_source"] == "proposal" and ana["chance"] > 45
    assert {deal["name"] for deal in report["deals"]} == {"Ana", "Bia"}  # new leads are not counted in the forecast
    assert report["forecast_cents"] == sum(deal["expected_cents"] for deal in report["deals"])
    assert report["estimated"] is True  # Bia uses the average deal
