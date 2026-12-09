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

from kiara_api import attendance as attendance_module, whatsapp_cloud, whatsapp_media, whatsapp_server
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
    monkeypatch.setattr(attendance_module, "QUIET_SECONDS", 0)  # one message at a time here; bursts have their own test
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


def ai_flow():
    return {"nodes": [node("s", "start", match="any"), node("a", "ai_answer")], "edges": [edge("s", "a")]}


def test_customer_writing_in_a_row_gets_one_answer(cloud, monkeypatch):
    client, service, org, sent, postgres = cloud
    monkeypatch.setattr(attendance_module, "QUIET_SECONDS", 1.0)
    asked = []

    async def ask(messages):
        asked.append(messages[-1]["content"])
        return '{"reply": "O clareamento custa R$ 500.", "status": "continue"}'

    service.ask = ask
    enable(service, org, ai_flow())

    async def scenario():
        async def receive(identifier, body):
            async with service.postgres._transaction(org) as connection:
                return await ingest_message(connection, org, channel="whatsapp", identity="5511988887777", external_id=identifier,
                                            text=body, occurred_at=datetime.now(UTC), direction="inbound", name="Joana")
        first = await receive("wamid.b1", "oi")
        answering = asyncio.create_task(service.handle_threads(org, [first["thread_id"]]))
        await asyncio.sleep(0.3)  # the question arrives while Kiara waits for the customer to finish
        second = await receive("wamid.b2", "quanto custa o clareamento?")
        return await answering, await service.handle_threads(org, [second["thread_id"]])

    assert run(scenario()) == (0, 1)
    replies = [item for item in sent if item and item.get("type") == "text"]
    assert [item["text"]["body"] for item in replies] == ["O clareamento custa R$ 500."]  # one answer, not two
    assert len(asked) == 1 and "oi" in asked[0] and "quanto custa o clareamento?" in asked[0]


def test_voice_note_on_the_official_number_is_read_as_what_was_said(cloud, monkeypatch):
    client, service, org, sent, postgres = cloud
    asked = []

    async def ask(messages):
        asked.append(messages[-1]["content"])
        return '{"reply": "Temos horário amanhã às 10h.", "status": "continue"}'

    async def understand(credentials, reference, **_):
        assert reference["id"] == "4455667788" and credentials["access_token"] == "test-token"
        return "[áudio] queria agendar uma limpeza amanhã"

    monkeypatch.setattr(whatsapp_media, "understand", understand)
    service.ask = ask
    enable(service, org, ai_flow())
    voice = {"from": "5511988887777", "id": "wamid.v1", "timestamp": str(int(datetime.now(UTC).timestamp())), "type": "audio",
             "audio": {"id": "4455667788", "mime_type": "audio/ogg; codecs=opus", "voice": True}}
    assert deliver(client, org, [voice]).json() == {"accepted": 1}
    stored = rows(postgres, org, "SELECT body FROM messages WHERE direction='inbound'")
    assert [item["body"] for item in stored] == ["[áudio] queria agendar uma limpeza amanhã"]
    assert sent[-1]["text"]["body"] == "Temos horário amanhã às 10h." and "queria agendar uma limpeza" in asked[0]


def test_booking_is_registered_with_protocol_only_when_the_client_allows_it(cloud):
    from kiara_api.service_setup import ServiceSetup, ServiceSetupRepository
    client, service, org, sent, postgres = cloud
    seen = []

    async def ask(messages):
        seen.append(messages[0]["content"])
        return ('{"reply": "Pronto, registrei! A equipe confirma o horário com você.", "status": "continue", '
                '"request": {"kind": "schedule", "service": "Limpeza", "when": "quinta 15h", "name": "Joana Prado"}}')

    service.ask = ask
    enable(service, org, ai_flow())
    setups = ServiceSetupRepository(postgres)
    run(setups.save(org, ServiceSetup(niche="odontologia")))  # not chosen yet: the niche turns scheduling on
    deliver(client, org, [text("wamid.r1", "quero marcar uma limpeza quinta 15h, pode registrar")])
    reply = sent[-1]["text"]["body"]
    assert reply.startswith("Pronto, registrei!") and "\nProtocolo: A-" in reply
    protocol = reply.split("Protocolo: ")[1]
    saved = rows(postgres, org, "SELECT protocol,kind,status,customer_name,data FROM service_requests")
    assert saved == [{"protocol": protocol, "kind": "schedule", "status": "open", "customer_name": "Joana Prado",
                      "data": {"service": "Limpeza", "when": "quinta 15h", "name": "Joana Prado"}}]
    notice = rows(postgres, org, "SELECT title,payload FROM action_requests WHERE node_id=%s", f"req:{protocol}")
    assert notice[0]["title"] == f"Novo pedido de agendamento de Joana Prado ({protocol})" and notice[0]["payload"]["text"] == "Limpeza · quinta 15h"
    assert "schedule (pedido de agendamento)" in seen[0] and "order (pedido)" not in seen[0]

    deliver(client, org, [text("wamid.r2", "confirmo de novo")])  # the AI asks twice: registered once
    assert len(rows(postgres, org, "SELECT 1 FROM service_requests")) == 1 and "Protocolo" not in sent[-1]["text"]["body"]

    run(setups.save(org, ServiceSetup(niche="odontologia", actions=[])))  # the client turned it off
    deliver(client, org, [text("wamid.r3", "e outra para sexta")])
    assert len(rows(postgres, org, "SELECT 1 FROM service_requests")) == 1 and "schedule" not in seen[-1]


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


def official_line(monkeypatch, postgres, org):
    """The official number: Meta's Graph API is replaced by a recorder (text, buttons, list or template)."""
    sent: list[dict] = []

    def graph(method, path, *, version, token=None, params=None, body=None, **_):
        body = body or {}
        item = {"to": body.get("to"), "type": body.get("type")}
        if body.get("type") == "text":
            item["text"] = body["text"]["body"]
        elif body.get("type") == "interactive":
            interactive = body["interactive"]
            item["text"] = interactive["body"]["text"]
            item["options"] = ([b["reply"]["title"] for b in interactive["action"]["buttons"]] if interactive["type"] == "button"
                               else [r["title"] for r in interactive["action"]["sections"][0]["rows"]])
        elif body.get("type") == "template":
            item["template"] = body["template"]["name"]
            item["text"] = body["template"].get("components", [{}])[0].get("parameters", [{}])[0].get("text", "")
        sent.append(item)
        return {"messages": [{"id": f"wamid.{uuid4()}"}]}

    monkeypatch.setattr(whatsapp_cloud, "graph", graph)
    monkeypatch.setattr(whatsapp_cloud, "platform_settings", lambda: {"graph_version": "v21.0", "app_secret": "", "public_url": "", "app_id": "", "config_id": ""})
    vault = IntegrationRepository(postgres, Fernet.generate_key().decode())
    run(vault.save(org, "whatsapp_cloud", {"access_token": "test-token", "waba_id": "999", "phone_number_id": "123",
                                           "app_secret": "segredo-teste", "verify_token": "v", "mode": "manual"}))
    return vault, sent


@pytest.fixture()
def worker(monkeypatch):
    """Official number answered by the worker tick (messages the webhook stored but had no time to answer)."""
    postgres = PostgresRepository(URL)
    org = workspace()
    phone_line = FakeOpenWA(postgres)
    vault, sent = official_line(monkeypatch, postgres, org)
    phone_line.sent = sent
    inbox = UnifiedInboxRepository(postgres, vault)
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
                                     "contact_start": "00:00", "contact_end": "23:59", "daily_limit": 50, "enabled": True})))
    return sdr, service, org, phone_line, postgres, drafted


def test_worker_tick_runs_the_flow_on_the_official_number(worker):
    sdr, service, org, line, postgres, drafted = worker
    enable(service, org, support_flow()["definition"])
    line.say("5551999990001", "boa tarde", "Rafael Lima")
    summary = run(sdr.tick(org))
    assert summary["mode"] == "attendance" and summary["attendance"]["handled"] == 1
    assert line.sent[-1]["text"].startswith("Olá, Rafael! Protocolo") and line.sent[-1]["options"][-1] == "Falar com atendente"
    merged = rows(postgres, org, "SELECT coalesce(sum(amount),0) AS n FROM whatsapp_cost_events WHERE kind='merged'")[0]["n"]
    assert merged == 1  # greeting + question went as one message: one less message for Meta to bill
    line.say("5551999990001", "3")
    run(sdr.tick(org))
    assert line.sent[-1]["text"] == "Já chamo um atendente."
    assert drafted == []  # with a flow that answers every message, the SDR never drafts on top


def test_menu_to_many_customers_is_not_treated_as_a_blast(worker):
    sdr, service, org, line, _postgres, _drafted = worker
    enable(service, org, {"nodes": [node("s", "start"), node("m", "menu", text="Escolha:", options=[{"id": "a", "label": "Vendas"}, {"id": "b", "label": "Suporte"}])],
                          "edges": [edge("s", "m")]})
    for index in range(6):
        line.say(f"55519999900{index + 10}", "oi")
    run(sdr.tick(org))
    assert len(line.sent) == 6 and len({item["to"] for item in line.sent}) == 6  # the same menu to 6 people who wrote first


def test_keyword_flow_leaves_the_other_conversations_to_the_sdr(worker):
    sdr, service, org, line, postgres, drafted = worker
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


def test_operator_takeover_silences_the_flow_and_giving_back_restarts_it(worker):
    sdr, service, org, line, postgres, _drafted = worker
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


def test_stop_request_blocks_the_contact_at_once(worker):
    sdr, service, org, line, postgres, _drafted = worker
    enable(service, org, support_flow()["definition"])
    line.say("5551999990040", "não quero mais receber mensagens, me tira da lista", "Carlos")
    run(sdr.tick(org))
    assert [item for item in line.sent if item["to"] == "5551999990040"] == []
    blocked = rows(postgres, org, "SELECT t.status,c.consent_status FROM conversation_threads t JOIN consumers c ON c.id=t.consumer_id WHERE t.provider_thread_id='5551999990040'")[0]
    assert blocked == {"status": "blocked", "consent_status": "opted_out"}


def test_worker_tick_handles_timeouts_for_every_workspace(worker):
    _sdr, service, org, line, postgres, _drafted = worker
    enable(service, org, support_flow()["definition"])
    other = workspace()
    run(service.inbox.integrations.save(other, "whatsapp_cloud", {
        "access_token": "t", "waba_id": "9", "phone_number_id": "8", "app_secret": "s", "verify_token": "v"}))
    enable(service, other, support_flow()["definition"])
    line.say("5551999990050", "oi", "Lia")
    run(_sdr.tick(org))
    rows(postgres, org, "UPDATE attendance_sessions SET timeout_at=now()-interval '1 minute' WHERE status='waiting' RETURNING 1")
    totals = run(service.tick())
    assert totals["organizations"] >= 2 and totals["timeouts"] >= 1
    assert line.sent[-1]["text"] == "Encerrei por falta de resposta. É só chamar de novo."
    assert rows(postgres, other, "SELECT count(*) AS total FROM attendance_sessions")[0]["total"] == 0  # nothing leaked across workspaces


# ---------------------------------------------------------------- QR Code: no automation; official costs and the 24 h window

def test_flows_cannot_be_turned_on_without_the_official_api():
    postgres = PostgresRepository(URL)
    org = workspace()
    service = AttendanceService(postgres, UnifiedInboxRepository(postgres, None), ask=None)
    from kiara_api.http.errors import ApiError
    with pytest.raises(ApiError) as error:
        enable(service, org, support_flow()["definition"])
    assert error.value.code == "whatsapp_official_required"
    assert run(service.active(org)) is False


def _old_conversation(postgres, org, phone, hours):
    async def store():
        async with postgres._transaction(org) as connection:
            return await ingest_message(connection, org, channel="whatsapp", identity=phone, external_id=str(uuid4()), text="Vou pensar",
                                        occurred_at=datetime.now(UTC) - timedelta(hours=hours), direction="inbound", name="Marina Alves")
    return str(run(store())["thread_id"])


def test_after_24_hours_only_an_approved_template_goes_out(monkeypatch):
    from kiara_api.http.errors import ApiError
    from kiara_api.unified_inbox import InboxReply
    postgres = PostgresRepository(URL)
    org = workspace()
    vault, sent = official_line(monkeypatch, postgres, org)
    inbox = UnifiedInboxRepository(postgres, vault)
    thread = _old_conversation(postgres, org, "5551999990060", 30)
    with pytest.raises(ApiError) as error:  # an operator's free text would be refused by Meta: explained before trying
        run(inbox.reply(org, thread, InboxReply(text="Oi Marina!", idempotency_key=f"op-{uuid4()}")))
    assert error.value.code == "whatsapp_window_closed" and sent == []
    with pytest.raises(ApiError):  # Kiara without a chosen template does not send either
        run(inbox.reply(org, thread, InboxReply(text="Oi Marina!", idempotency_key=f"k-{uuid4()}"), by_kiara=True))
    import psycopg
    template = {"name": "kiara_retomada", "language": "pt_BR", "category": "marketing", "body": "Oi {{1}}! Ainda posso ajudar?", "params": 1}
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO whatsapp_web_config(organization_id,config) VALUES(%s,%s)", (org, json.dumps({"reengage_template": template})))
    result = run(inbox.reply(org, thread, InboxReply(text="Oi Marina!", idempotency_key=f"k-{uuid4()}"), by_kiara=True))
    assert result["status"] == "sent" and result["template"] == "kiara_retomada"
    assert sent[-1] == {"to": "5551999990060", "type": "template", "template": "kiara_retomada", "text": "Marina"}
    last = rows(postgres, org, "SELECT body FROM messages WHERE thread_id=%s AND direction='outbound'", thread)[-1]["body"]
    assert last == "Oi Marina! Ainda posso ajudar?"  # the inbox shows what the customer received
    assert rows(postgres, org, "SELECT count(*) AS n FROM whatsapp_cost_events WHERE kind='template'")[0]["n"] == 1
    fresh = _old_conversation(postgres, org, "5551999990061", 2)  # inside the window: free text, no template
    run(inbox.reply(org, fresh, InboxReply(text="Oi! Tudo certo?", idempotency_key=f"op-{uuid4()}")))
    assert sent[-1]["type"] == "text"


def test_meta_pricing_from_the_webhook_feeds_the_cost_panel(cloud):
    client, _service, org, _sent, postgres = cloud

    def status(identifier, category, kind, billable):
        return {"id": identifier, "status": "delivered", "recipient_id": "5511988887777", "timestamp": "1",
                "pricing": {"billable": billable, "pricing_model": "PMP", "category": category, "type": kind}}
    statuses = [status("wamid.a", "service", "free_customer_service", False), status("wamid.b", "service", "free_customer_service", False),
                status("wamid.c", "marketing", "regular", True), status("wamid.d", "utility", "free_entry_point", False)]
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "123"}, "statuses": statuses}}]}]}
    for _ in range(2):  # Meta repeats the pricing on sent/delivered/read: counted once
        raw = json.dumps(payload).encode()
        signature = "sha256=" + hmac.new(b"segredo-teste", raw, hashlib.sha256).hexdigest()
        assert client.post(f"/v1/channels/whatsapp-cloud/{org}/webhook", content=raw,
                           headers={"x-hub-signature-256": signature, "content-type": "application/json"}).status_code == 200
    from kiara_api.whatsapp_costs import WhatsAppCostService
    costs = run(WhatsAppCostService(postgres).costs(owner(org)))
    assert costs["paid"] == 1 and costs["free_service"] == 2 and costs["free_entry_point"] == 1
    assert costs["cost"] == 0.32 and costs["saved"] > 0 and costs["free_service_left"] == 998
    other = workspace()
    assert run(WhatsAppCostService(postgres).costs(owner(other)))["paid"] == 0  # never another workspace's numbers
