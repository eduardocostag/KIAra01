"""WhatsApp → Campanhas against the disposable test database, as the restricted app role, with Meta replaced."""
import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.http.context import RequestContext
from kiara_api.http.errors import ApiError
from kiara_api.unified_inbox import ingest_message
from kiara_api.whatsapp_broadcast import (
    Audience,
    BroadcastCreate,
    BroadcastService,
    apply_status_updates,
    status_updates,
)

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")
TEMPLATE = {"name": "kiara_promo", "language": "pt_BR", "category": "marketing", "body": "Oi {{1}}! Temos novidade.", "params": 1}


def run(coroutine):
    return asyncio.run(coroutine)


def test_status_updates_read_only_the_clients_number():
    payload = {"entry": [{"changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": "123"}, "statuses": [
        {"id": "wamid.1", "status": "delivered"}, {"id": "wamid.2", "status": "read"}, {"id": "wamid.3", "status": "sent"},
        {"id": "wamid.4", "status": "failed", "errors": [{"title": "Número sem WhatsApp"}]}]}}]}]}
    assert status_updates(payload, "123") == [
        {"message_id": "wamid.1", "status": "delivered", "error": ""}, {"message_id": "wamid.2", "status": "read", "error": ""},
        {"message_id": "wamid.4", "status": "failed", "error": "Número sem WhatsApp"}]
    assert status_updates(payload, "999") == []


class Vault:
    def __init__(self, connected=True):
        self.connected = connected

    async def credentials_for(self, organization_id, provider):
        return {"access_token": "t", "phone_number_id": "123", "waba_id": "9"} if self.connected else None


@pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
def test_campaign_audience_sending_report_and_pause():
    import psycopg
    from kiara_api.adapters import postgres as adapter

    org = uuid4()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,'Teste')", (org, f"bc-{org}"))
    adapter._ENSURED_ORGANIZATIONS.add(org)
    org = str(org)
    postgres = PostgresRepository(URL)

    async def say(phone, name, text="oi", direction="inbound", when=None):
        async with postgres._transaction(org) as connection:
            result = await ingest_message(connection, org, channel="whatsapp", identity=phone, external_id=str(uuid4()), text=text,
                                          occurred_at=when or datetime.now(UTC) - timedelta(hours=2), direction=direction, name=name)
        return result["thread_id"]

    ana = run(say("5511900000001", "Ana Lima"))
    run(say("5511900000002", "Bia Souza"))
    run(say("5511900000003", "Caio Reis"))
    run(say("5511900000004", "Duda Melo", direction="outbound"))  # never wrote to the business: not in any campaign
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("UPDATE consumers SET consent_status='opted_out' WHERE organization_id=%s AND display_name='Caio Reis'", (org,))

    sent = []

    def send(credentials, phone, template, name):
        sent.append((phone, name))
        return f"wamid.{phone}"

    async def templates(context):
        return [TEMPLATE]

    owner = RequestContext(user_id=str(uuid4()), organization_id=org, membership_id="m", role="owner", correlation_id="c")
    member = RequestContext(user_id=str(uuid4()), organization_id=org, membership_id="m", role="member", correlation_id="c")
    service = BroadcastService(postgres, Vault(), templates=templates, send=send)

    preview = run(service.preview(owner, Audience(stages=["new", "contacted"])))
    assert preview["count"] == 2 and sorted(preview["sample"]) == ["Ana", "Bia"]
    body = BroadcastCreate(name="Promo", template={"name": "kiara_promo", "language": "pt_BR"}, audience={"stages": ["new", "contacted"]})
    with pytest.raises(ApiError) as denied:
        run(service.create(member, body))
    assert denied.value.status_code == 403
    with pytest.raises(ApiError) as wrong:
        run(service.create(owner, body.model_copy(update={"template": body.template.model_copy(update={"name": "outro"})})))
    assert wrong.value.code == "template_not_approved"

    result = run(service.create(owner, body))
    assert result["status"] == "done" and result["total"] == 2 and result["sent"] == 2
    assert sorted(phone for phone, _ in sent) == ["5511900000001", "5511900000002"]
    # the message shows in the conversation; a reply and Meta's statuses fill the report
    run(say("5511900000001", "Ana Lima", text="quero saber mais", when=datetime.now(UTC) + timedelta(seconds=5)))

    async def statuses():
        async with postgres._transaction(org) as connection:
            await apply_status_updates(connection, adapter._uuid("organization", org), [
                {"message_id": "wamid.5511900000001", "status": "read", "error": ""},
                {"message_id": "wamid.5511900000002", "status": "delivered", "error": ""},
                {"message_id": "wamid.5511900000001", "status": "delivered", "error": ""}])  # late: never goes back
    run(statuses())
    report = run(service.get(org, result["id"]))
    assert (report["delivered"], report["read"], report["replied"]) == (2, 1, 1)
    assert {person["name"]: person["status"] for person in report["recipients"]} == {"Ana Lima": "read", "Bia Souza": "delivered"}

    async def outbound(thread):
        async with postgres._transaction(org) as connection:
            rows = await (await connection.execute(
                "SELECT body FROM messages WHERE thread_id=%s AND direction='outbound'", (thread,))).fetchall()
        return [row["body"] for row in rows]
    assert run(outbound(ana)) == ["Oi Ana! Temos novidade."]

    # 7-day rule: the same people are not in a new campaign
    with pytest.raises(ApiError) as empty:
        run(service.create(owner, body))
    assert empty.value.code == "broadcast_empty"

    # three failures in a row pause the campaign with Meta's reason; a disconnected number pauses too
    for index in range(5, 9):
        run(say(f"55119000000{index:02d}", f"Pessoa {index}"))
    failing = BroadcastService(postgres, Vault(), templates=templates, send=lambda *a: (_ for _ in ()).throw(RuntimeError("limite de spam")))
    paused = run(failing.create(owner, body.model_copy(update={"name": "Segunda"})))
    assert paused["status"] == "paused" and "limite de spam" in paused["reason"] and paused["failed"] == 3 and paused["pending"] == 1
    resumed = run(service.set_status(owner, paused["id"], "resume"))
    assert resumed["status"] == "sending"
    offline = BroadcastService(postgres, Vault(connected=False), templates=templates, send=send)
    run(offline.process_organization(org, budget=10))
    assert run(service.get(org, paused["id"]))["status"] == "paused"
    cancelled = run(service.set_status(owner, paused["id"], "cancel"))
    assert cancelled["status"] == "cancelled" and cancelled["pending"] == 0
    listing = run(service.list(org))
    assert [item["name"] for item in listing["items"]] == ["Segunda", "Promo"]
