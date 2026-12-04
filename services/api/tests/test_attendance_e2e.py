"""End to end on a real Postgres (restricted app role, RLS on): both WhatsApp channels through their real entry points,
the SDR beside the flows, the worker ticks and the protections. Only the last hop to WhatsApp is replaced by a recorder,
so no real person ever receives anything.

Runs only with the disposable test database (port 55432); see test_attendance_db.py for the setup.
"""
import asyncio
import hashlib
import hmac
import json
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from kiara_api import whatsapp_cloud, whatsapp_server
from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.attendance import AttendanceService, FlowDefinition, FlowSave
from kiara_api.http.context import RequestContext
from kiara_api.integrations import IntegrationRepository
from kiara_api.unified_inbox import UnifiedInboxRepository, ingest_message

from test_attendance import edge, node, support_flow
from test_attendance_db import OWNER_URL, URL, rows, workspace

pytestmark = pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")


def run(coroutine):
    return asyncio.run(coroutine)


def owner(org):
    return RequestContext(user_id=str(uuid4()), organization_id=org, membership_id="m", role="owner", correlation_id="e2e")


def enable(service, org, definition, name="Fluxo"):
    return run(service.save_flow(owner(org), None, FlowSave(name=name, definition=FlowDefinition.model_validate(definition), enabled=True)))


# ---------------------------------------------------------------- official WhatsApp (Meta webhook)

@pytest.fixture()
def cloud(monkeypatch):
    sent: list[dict] = []

    def graph(method, path, *, version, token=None, params=None, body=None):
        sent.append(body)
        return {"messages": [{"id": f"wamid.{len(sent)}"}]}

    monkeypatch.setattr(whatsapp_cloud, "graph", graph)
    monkeypatch.setattr(whatsapp_cloud, "platform_settings", lambda: {"graph_version": "v21.0", "app_secret": "", "public_url": "", "app_id": "", "config_id": ""})
    postgres = PostgresRepository(URL)
    org = workspace()
    vault = IntegrationRepository(postgres, Fernet.generate_key().decode())
    import psycopg
    with psycopg.connect(OWNER_URL, autocommit=True) as db:  # the vault row as the server would have saved it
        db.execute("SELECT 1")
    run(vault.save(org, "whatsapp_cloud", {"access_token": "test-token", "waba_id": "999", "phone_number_id": "123",
                                           "app_secret": "segredo-teste", "verify_token": "v", "mode": "manual"}))
    service = AttendanceService(postgres, UnifiedInboxRepository(postgres, vault), ask=None)
    app = FastAPI()
    app.include_router(whatsapp_cloud.create_whatsapp_cloud_router(whatsapp_cloud.WhatsAppCloudService(vault, on_inbound=service.handle_threads)))
    return TestClient(app), service, org, sent, postgres


def deliver(client, org, messages):
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "123"}, "contacts": [{"wa_id": "5511988887777", "profile": {"name": "Joana Prado"}}],
        "messages": messages}}]}]}
    raw = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(b"segredo-teste", raw, hashlib.sha256).hexdigest()
    return client.post(f"/v1/channels/whatsapp-cloud/{org}/webhook", content=raw, headers={"x-hub-signature-256": signature, "content-type": "application/json"})


def text(identifier, body):
    return {"from": "5511988887777", "id": identifier, "timestamp": str(int(datetime.now(UTC).timestamp())), "type": "text", "text": {"body": body}}


def tap(identifier, title):
    return {"from": "5511988887777", "id": identifier, "timestamp": str(int(datetime.now(UTC).timestamp())), "type": "interactive",
            "interactive": {"type": "button_reply", "button_reply": {"id": "opt", "title": title}}}


def test_official_whatsapp_answers_from_the_webhook_with_real_buttons(cloud):
    client, service, org, sent, postgres = cloud
    enable(service, org, support_flow()["definition"], "Suporte")
    response = deliver(client, org, [text("wamid.in1", "Olá, bom dia")])
    assert response.status_code == 200 and response.json() == {"accepted": 1}
    menu = sent[-1]
    assert menu["type"] == "interactive" and menu["interactive"]["type"] == "button" and menu["to"] == "5511988887777"
    assert menu["interactive"]["body"]["text"].startswith("Olá, Joana! Protocolo")  # greeting + question in one message
    assert [b["reply"]["title"] for b in menu["interactive"]["action"]["buttons"]] == ["Suporte técnico", "Financeiro", "Falar com atendente"]

    deliver(client, org, [tap("wamid.in2", "Financeiro")])  # the tap comes back as the option's text
    assert sent[-1]["type"] == "text" and sent[-1]["text"]["body"] == "Um especialista do financeiro já vai falar com você."
    thread = rows(postgres, org, "SELECT id,handoff,metadata FROM conversation_threads WHERE provider_thread_id='5511988887777'")[0]
    assert thread["handoff"] is True and thread["metadata"]["queue"] == "Financeiro"
    history = rows(postgres, org, "SELECT direction,body FROM messages WHERE thread_id=%s ORDER BY created_at,sent_at,id", thread["id"])
    assert [item["direction"] for item in history] == ["inbound", "outbound", "inbound", "outbound"]  # the inbox has the whole talk

    before = len(sent)
    deliver(client, org, [text("wamid.in3", "Alô?")])
    assert len(sent) == before  # a person attends now
    assert deliver(client, org, [text("wamid.in3", "Alô?")]).json() == {"accepted": 0}  # Meta retries are ignored


def test_official_webhook_rejects_forged_events(cloud):
    client, _service, org, sent, _postgres = cloud
    from kiara_api.http.errors import ApiError
    raw = json.dumps({"object": "whatsapp_business_account", "entry": []}).encode()
    with pytest.raises(ApiError) as error:  # the real app turns this into HTTP 401
        client.post(f"/v1/channels/whatsapp-cloud/{org}/webhook", content=raw, headers={"x-hub-signature-256": "sha256=00"})
    assert error.value.status_code == 401 and sent == []


def test_long_menus_become_a_list_on_the_official_number(cloud):
    client, service, org, sent, _postgres = cloud
    options = [{"id": f"o{index}", "label": label} for index, label in enumerate(["Agendar consulta", "Remarcar", "Valores", "Convênios", "Endereço"])]
    flow = {"nodes": [node("s", "start"), node("m", "menu", text="Como posso ajudar?", options=options)], "edges": [edge("s", "m")]}
    enable(service, org, flow)
    deliver(client, org, [text("wamid.l1", "oi")])
    assert sent[-1]["interactive"]["type"] == "list" and len(sent[-1]["interactive"]["action"]["sections"][0]["rows"]) == 5


# ---------------------------------------------------------------- WhatsApp by QR Code (OpenWA sync in the SDR tick)

class FakeOpenWA:
    """The linked number: messages arrive through sync (like OpenWA), replies are recorded instead of sent."""

    def __init__(self, postgres):
        self.postgres, self.incoming, self.sent = postgres, [], []

    def say(self, phone, text, name="Cliente"):
        self.incoming.append({"phone": phone, "text": text, "name": name, "id": str(uuid4())})

    async def sync(self, organization_id):
        async with self.postgres._transaction(organization_id) as connection:
            for item in self.incoming:
                await ingest_message(connection, organization_id, channel="whatsapp", identity=item["phone"], external_id=item["id"],
                                     text=item["text"], occurred_at=datetime.now(UTC) + timedelta(seconds=1), direction="inbound", name=item["name"])
        count = len(self.incoming)
        self.incoming = []
        return {"messages": count}

    async def status(self):
        return {"connected": True}


@pytest.fixture()
def qr(monkeypatch):
    postgres = PostgresRepository(URL)
    org = workspace()
    phone_line = FakeOpenWA(postgres)

    async def send_reply(thread, text, outbox_id, wait):
        phone_line.sent.append({"to": thread["provider_thread_id"], "text": text, "wait": wait})
        return f"true_{outbox_id}"

    monkeypatch.setattr(whatsapp_server, "server_sending_available", lambda: True)
    monkeypatch.setattr(whatsapp_server, "send_reply", send_reply)
    monkeypatch.setattr(whatsapp_server, "SEND_GAP_SECONDS", (0.0, 0.0))
    inbox = UnifiedInboxRepository(postgres, None)
    service = AttendanceService(postgres, inbox, ask=None)

    from kiara_api.sdr import SdrService

    drafted: list[str] = []

    async def sdr_ask(conversation):
        drafted.append(conversation[-1]["content"][-200:])
        prompt = conversation[-1]["content"]
        if '"reply"' in prompt or "reply" in prompt and "handoff" in prompt:
            return json.dumps({"reply": "Oi! Posso te ajudar com orçamento.", "handoff": False})
        return json.dumps({"stage": "contacted", "temperature": "warm", "score": 50, "summary": "quer orçamento", "handoff": False})

    sdr = SdrService(postgres, inbox, phone_line, ask=sdr_ask, attendance=service)
    import psycopg
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO whatsapp_web_config(organization_id,config) VALUES(%s,%s) ON CONFLICT DO NOTHING",
                   (org, json.dumps({"sdr_mode": "auto", "sdr_since": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
                                     "contact_hours": {"start": "00:00", "end": "23:59"}, "daily_limit": 50, "enabled": True})))
    return sdr, service, org, phone_line, postgres, drafted


def test_qr_number_runs_the_flow_in_the_tick_with_numbered_menus(qr):
    sdr, service, org, line, postgres, drafted = qr
    enable(service, org, support_flow()["definition"])
    line.say("5551999990001", "boa tarde", "Rafael Lima")
    summary = run(sdr.tick(org))
    assert summary["mode"] == "attendance" and summary["attendance"]["handled"] == 1
    assert line.sent[-1]["text"].startswith("Olá, Rafael! Protocolo") and line.sent[-1]["text"].endswith("3. Falar com atendente")
    line.say("5551999990001", "3")
    run(sdr.tick(org))
    assert line.sent[-1]["text"] == "Já chamo um atendente."
    assert drafted == []  # with a flow that answers every message, the SDR never drafts on top


def test_menu_to_many_customers_is_not_treated_as_a_blast(qr):
    sdr, service, org, line, _postgres, _drafted = qr
    enable(service, org, {"nodes": [node("s", "start"), node("m", "menu", text="Escolha:", options=[{"id": "a", "label": "Vendas"}, {"id": "b", "label": "Suporte"}])],
                          "edges": [edge("s", "m")]})
    for index in range(6):
        line.say(f"55519999900{index + 10}", "oi")
    run(sdr.tick(org))
    assert len(line.sent) == 6 and len({item["to"] for item in line.sent}) == 6  # the same menu to 6 people who wrote first


def test_keyword_flow_leaves_the_other_conversations_to_the_sdr(qr):
    sdr, service, org, line, postgres, drafted = qr
    clinic = {"nodes": [node("s", "start", match="keywords", keywords="consulta, agendar"),
                        node("d", "collect", question="Para qual dia? (dd/mm)", kind="date", variable="dia")], "edges": [edge("s", "d")]}
    enable(service, org, clinic, "Agendamento")
    line.say("5551999990020", "quero agendar uma consulta", "Paciente")
    line.say("5551999990021", "quanto custa o plano empresarial?", "Empresa X")
    run(sdr.tick(org))
    assert [item["text"] for item in line.sent if item["to"] == "5551999990020"] == ["Para qual dia? (dd/mm)"]
    assert drafted, "the SDR must still answer the conversation that is not in a flow"
    patient = rows(postgres, org, "SELECT id FROM conversation_threads WHERE provider_thread_id='5551999990020'")[0]["id"]
    owns_all, flow_threads = run(service.sdr_scope(org))
    assert owns_all is False and str(patient) in flow_threads


def test_operator_takeover_silences_the_flow_and_giving_back_restarts_it(qr):
    sdr, service, org, line, postgres, _drafted = qr
    enable(service, org, support_flow()["definition"])
    line.say("5551999990030", "oi", "Bruna")
    run(sdr.tick(org))
    thread = str(rows(postgres, org, "SELECT id FROM conversation_threads WHERE provider_thread_id='5551999990030'")[0]["id"])
    from kiara_api.unified_inbox import InboxReply
    run(sdr.inbox.reply(org, thread, InboxReply(text="Oi Bruna, aqui é a Ana, posso ajudar?", idempotency_key=f"op-{uuid4()}")))  # a person answers
    sent_before = len(line.sent)
    line.say("5551999990030", "1")
    run(sdr.tick(org))
    assert len(line.sent) == sent_before  # the flow stays quiet while a person attends
    rows(postgres, org, "UPDATE conversation_threads SET handoff=false,automation_enabled=true WHERE id=%s RETURNING 1", thread)  # "Retomar IA"
    line.say("5551999990030", "voltei")
    run(sdr.tick(org))
    assert line.sent[-1]["text"].startswith("Olá, Bruna! Protocolo")  # starts fresh


def test_stop_request_blocks_the_contact_at_once(qr):
    sdr, service, org, line, postgres, _drafted = qr
    enable(service, org, support_flow()["definition"])
    line.say("5551999990040", "não quero mais receber mensagens, me tira da lista", "Carlos")
    run(sdr.tick(org))
    assert [item for item in line.sent if item["to"] == "5551999990040"] == []
    blocked = rows(postgres, org, "SELECT t.status,c.consent_status FROM conversation_threads t JOIN consumers c ON c.id=t.consumer_id WHERE t.provider_thread_id='5551999990040'")[0]
    assert blocked == {"status": "blocked", "consent_status": "opted_out"}


def test_worker_tick_handles_timeouts_for_every_workspace(qr):
    _sdr, service, org, line, postgres, _drafted = qr
    enable(service, org, support_flow()["definition"])
    other = workspace()
    enable(service, other, support_flow()["definition"])
    line.say("5551999990050", "oi", "Lia")
    run(_sdr.tick(org))
    rows(postgres, org, "UPDATE attendance_sessions SET timeout_at=now()-interval '1 minute' WHERE status='waiting' RETURNING 1")
    totals = run(service.tick())
    assert totals["organizations"] >= 2 and totals["timeouts"] >= 1
    assert line.sent[-1]["text"] == "Encerrei por falta de resposta. É só chamar de novo."
    assert rows(postgres, other, "SELECT count(*) AS total FROM attendance_sessions")[0]["total"] == 0  # nothing leaked across workspaces
