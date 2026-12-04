"""Kiara Atendimento against a real Postgres with every migration applied, as the restricted app role.

Runs only when KIARA_PG_APP_TEST_URL points to the disposable test database (port 55432, never production), e.g.
  docker run -d --name kiara-pgtest -e POSTGRES_PASSWORD=test -p 127.0.0.1:55432:5432 postgres:16-alpine
  create roles kiara_app/kiara_runtime/anon/authenticated, then scripts/apply_migrations.py against it;
  KIARA_PG_APP_TEST_URL=postgresql://kiara_app:app@127.0.0.1:55432/postgres
"""
import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.attendance import AttendanceService, FlowDefinition, FlowSave
from kiara_api.http.context import RequestContext
from kiara_api.unified_inbox import UnifiedInboxRepository, ingest_message

from test_attendance import support_flow

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")          # restricted app role: RLS and grants apply
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")        # same database as its owner, only to create the workspaces
pytestmark = pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")


def workspace() -> str:
    """A workspace row created by the owner (the app role cannot create organizations), marked as ensured."""
    import psycopg

    from kiara_api.adapters import postgres as adapter

    org = uuid4()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,'Teste')", (org, f"att-{org}"))
    adapter._ENSURED_ORGANIZATIONS.add(org)
    return str(org)


def run(coroutine):
    return asyncio.run(coroutine)


@pytest.fixture()
def world(monkeypatch):
    from cryptography.fernet import Fernet
    from kiara_api import whatsapp_cloud
    from kiara_api.integrations import IntegrationRepository
    # Official number with Meta replaced by a recorder: the outbox keeps every text Kiara sent.
    monkeypatch.setattr(whatsapp_cloud, "graph", lambda *args, **kwargs: {"messages": [{"id": f"wamid.{uuid4()}"}]})
    monkeypatch.setattr(whatsapp_cloud, "platform_settings", lambda: {"graph_version": "v21.0", "app_secret": "", "public_url": "", "app_id": "", "config_id": ""})
    postgres = PostgresRepository(URL)
    org = workspace()
    vault = IntegrationRepository(postgres, Fernet.generate_key().decode())
    run(vault.save(org, "whatsapp_cloud", {"access_token": "test-token", "waba_id": "999", "phone_number_id": "123", "app_secret": "s", "verify_token": "v"}))
    context = RequestContext(user_id=str(uuid4()), organization_id=org, membership_id="m", role="owner", correlation_id="c")
    service = AttendanceService(postgres, UnifiedInboxRepository(postgres, vault), ask=None)
    run(service.save_flow(context, None, FlowSave(name="Suporte", definition=FlowDefinition.model_validate(support_flow()["definition"]), enabled=True)))
    return postgres, service, org, context


def say(postgres, org, phone, text, name="Maria Souza"):
    async def go():
        async with postgres._transaction(org) as connection:
            result = await ingest_message(connection, org, channel="whatsapp", identity=phone, external_id=str(uuid4()), text=text,
                                          occurred_at=datetime.now(UTC) + timedelta(seconds=1), direction="inbound", name=name)
        return result["thread_id"]
    return run(go())


def rows(postgres, org, sql, *params):
    async def go():
        async with postgres._transaction(org) as connection:
            return await (await connection.execute(sql, params)).fetchall()
    return run(go())


def outbox(postgres, org, thread):
    return [row["body"] for row in rows(postgres, org, "SELECT body FROM commercial_outbox WHERE thread_id=%s ORDER BY created_at", thread)]


def test_a_conversation_goes_through_menu_to_a_queue(world):
    postgres, service, org, _ = world
    thread = say(postgres, org, "5511999990001", "oi")
    assert run(service.handle_threads(org, [thread])) == 1
    sent = outbox(postgres, org, thread)
    assert len(sent) == 1 and sent[0].startswith("Olá, Maria! Protocolo") and sent[0].endswith("3. Falar com atendente")
    assert run(service.handle_threads(org, [thread])) == 0  # nothing new: never answers twice
    session = rows(postgres, org, "SELECT status,state,timeout_at FROM attendance_sessions WHERE thread_id=%s", thread)[0]
    assert session["status"] == "waiting" and session["state"]["node"] == "menu" and session["timeout_at"]

    say(postgres, org, "5511999990001", "2")
    assert run(service.handle_threads(org, [thread])) == 1
    assert outbox(postgres, org, thread)[-1] == "Um especialista do financeiro já vai falar com você."
    state = rows(postgres, org, "SELECT handoff,automation_enabled,metadata FROM conversation_threads WHERE id=%s", thread)[0]
    assert state["handoff"] is True and state["metadata"]["queue"] == "Financeiro"
    notice = rows(postgres, org, "SELECT title,payload FROM action_requests WHERE kind='notice' AND node_id=%s", f"att:handoff:{thread}")[0]
    assert notice["title"] == "Atendimento para Financeiro: Maria Souza" and "Protocolo" in notice["payload"]["text"]

    say(postgres, org, "5511999990001", "alô? alguém?")
    run(service.handle_threads(org, [thread]))
    assert len(outbox(postgres, org, thread)) == 2  # a person attends now: the flow stays quiet
    overview = run(service.overview(org))
    assert overview["counts"]["handoff"] == 1 and overview["queues"] == {"Financeiro": 1}
    assert overview["items"][0]["data"]["opcao"] == "Financeiro"


def test_lease_timeout_opt_out_and_worker_tick(world):
    postgres, service, org, _ = world
    busy = say(postgres, org, "5511999990002", "oi")
    rows(postgres, org, "INSERT INTO attendance_sessions(organization_id,thread_id,lease_until) VALUES(%s,%s,now()+interval '1 minute') RETURNING 1", org, busy)
    assert run(service.handle_threads(org, [busy])) == 0  # someone else is answering it

    quiet = say(postgres, org, "5511999990003", "bom dia")
    run(service.handle_threads(org, [quiet]))
    rows(postgres, org, "UPDATE attendance_sessions SET timeout_at=now()-interval '1 minute' WHERE thread_id=%s RETURNING 1", quiet)
    result = run(service.process_organization(org))
    assert result["timeouts"] == 1
    assert outbox(postgres, org, quiet)[-1] == "Encerrei por falta de resposta. É só chamar de novo."

    stop = say(postgres, org, "5511999990004", "para de me mandar mensagem")
    run(service.handle_threads(org, [stop]))
    blocked = rows(postgres, org, "SELECT t.status,c.consent_status FROM conversation_threads t JOIN consumers c ON c.id=t.consumer_id WHERE t.id=%s", stop)[0]
    assert blocked == {"status": "blocked", "consent_status": "opted_out"} and outbox(postgres, org, stop) == []

    rows(postgres, org, "UPDATE attendance_sessions SET lease_until=NULL WHERE thread_id=%s RETURNING 1", busy)
    totals = run(service.tick())  # cross-tenant worker index, as the restricted role
    assert totals["organizations"] >= 1 and len(outbox(postgres, org, busy)) == 1


def test_workspaces_never_see_each_other(world):
    postgres, service, org, _ = world
    other = workspace()
    assert run(service.list_flows(other)) == []
    assert len(run(service.list_flows(org))) == 1
    assert run(service.active(other)) is False and run(service.active(org)) is True
    thread = say(postgres, org, "5511999990005", "oi")
    assert run(service.handle_threads(other, [thread])) == 0  # another workspace cannot touch this conversation
    assert outbox(postgres, org, thread) == []


def test_old_messages_from_before_the_flow_are_never_answered(world):
    postgres, service, org, context = world
    async def old():
        async with postgres._transaction(org) as connection:
            result = await ingest_message(connection, org, channel="whatsapp", identity="5511999990006", external_id="old", text="oi",
                                          occurred_at=datetime.now(UTC) - timedelta(minutes=5), direction="inbound", name="Antigo")
        return result["thread_id"]
    thread = run(old())
    assert run(service.handle_threads(org, [thread])) == 0 and outbox(postgres, org, thread) == []
    del context
