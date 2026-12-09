"""Site demonstração: written from the lead's public data, opened by secret link, the first view tells the seller."""
import asyncio
import json

import psycopg
import pytest
from psycopg.types.json import Jsonb

from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.demo_site import CreateDemo, DemoSites, lead_contact, shape_content, theme_for
from kiara_api.http.context import RequestContext
from kiara_api.http.errors import ApiError

from test_attendance_db import OWNER_URL, URL, workspace

LEAD = {"hunter": {"whatsapp_url": "https://wa.me/5551988887777", "rating": 4.8, "user_rating_count": 120,
                   "location": "Porto Alegre - RS", "research_query": "dentistas", "address": "Rua A, 10"}}


def test_contact_and_theme_come_from_the_record_never_from_the_model():
    contact = lead_contact("Clínica Sorriso", LEAD)
    assert contact["whatsapp"] == "5551988887777" and contact["rating"] == 4.8 and contact["reviews"] == 120
    assert contact["theme"] == "saude" and theme_for("Pizzaria do Zé") == "comida" and theme_for("Loja X") == "geral"
    content = shape_content({"headline": "x" * 200, "services": [{"name": "Limpeza", "description": "d"}] * 9,
                             "whatsapp": "5511000000000", "rating": 5}, contact, "Agência Boa")
    assert len(content["headline"]) == 70 and len(content["services"]) == 6
    assert content["whatsapp"] == "5551988887777" and content["rating"] == 4.8 and content["seller"] == "Agência Boa"


pytestmark_db = pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")


@pytestmark_db
def test_create_reuse_open_and_first_view_notice():
    org = workspace()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        consumer = db.execute("INSERT INTO consumers(organization_id,display_name,attributes) VALUES(%s,'Clínica Sorriso',%s) RETURNING id",
                              (org, Jsonb(LEAD))).fetchone()[0]
        entry = str(db.execute("INSERT INTO pipeline_entries(organization_id,consumer_id,stage) VALUES(%s,%s,'new') RETURNING id",
                               (org, consumer)).fetchone()[0])
    calls = []

    async def ask(conversation):
        calls.append(conversation)
        return json.dumps({"headline": "Seu sorriso em boas mãos", "about": "Clínica em Porto Alegre.",
                           "services": [{"name": "Limpeza", "description": "Cuidado completo."}], "cta": "Agendar"})

    sites = DemoSites(PostgresRepository(URL), ask=ask)
    context = RequestContext(user_id="u", organization_id=org, membership_id="m", role="owner", correlation_id="c")

    async def scenario():
        made = await sites.create(context, CreateDemo(pipeline_entry_id=entry))
        again = await sites.create(context, CreateDemo(pipeline_entry_id=entry))
        assert again["token"] == made["token"] and len(calls) == 1  # reused, no second AI call
        redone = await sites.create(context, CreateDemo(pipeline_entry_id=entry, note="mais curto"))
        assert redone["token"] == made["token"] and len(calls) == 2 and "mais curto" in calls[1][1]["content"]
        page = await sites.public_view(made["token"])
        assert page["headline"] == "Seu sorriso em boas mãos" and page["whatsapp"] == "5551988887777"
        await sites.public_seen(made["token"])
        await sites.public_seen(made["token"])
        with pytest.raises(ApiError):
            await sites.public_view("x" * 40)
        with pytest.raises(ApiError):
            await sites.create(RequestContext(user_id="u", organization_id=org, membership_id="m", role="viewer", correlation_id="c"),
                               CreateDemo(pipeline_entry_id=entry))

    asyncio.run(scenario())
    with psycopg.connect(OWNER_URL) as db:
        views = db.execute("SELECT views FROM demo_sites WHERE organization_id=%s", (org,)).fetchone()[0]
        notices = db.execute("SELECT title FROM action_requests WHERE organization_id=%s AND node_id LIKE 'demo:%%'", (org,)).fetchall()
    assert views == 2 and notices == [("Clínica Sorriso abriu o site demonstração",)]
