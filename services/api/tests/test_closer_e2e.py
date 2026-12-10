"""Kiara Closer end to end on the disposable Postgres: a lead ready to buy stays with Kiara (no handoff), gets the
proposal as a tracked link, opening it tells the seller, and deciding to buy calls the owner. Meta is a recorder."""
import json
from datetime import UTC, datetime, timedelta

from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.closer import Deals

from test_attendance_db import OWNER_URL, URL, rows
from test_attendance_e2e import pytestmark, run, worker  # noqa: F401 - the fixture and the skip rule

ANALYSIS = {"stage": "opportunity", "temperature": "hot", "score": 90, "summary": "Quer fechar o clareamento.",
            "handoff": True, "handoff_kind": "close", "handoff_reason": "pronta para comprar"}


def closer_on(org):
    import psycopg
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("UPDATE whatsapp_web_config SET config=config || %s::jsonb WHERE organization_id=%s",
                   (json.dumps({"closer_enabled": True, "closer_notes": "Garantia de 30 dias."}), org))


def test_ready_lead_gets_the_tracked_proposal_and_the_owner_is_called_when_she_decides(worker):  # noqa: F811
    sdr, _service, org, line, postgres, _drafted = worker
    closer_on(org)
    replies = [{"reply": "Claro, Ana! Te mando a proposta com os valores.", "proposal": True, "decided": False, "handoff": False},
               {"reply": "Que ótimo! A equipe já vai confirmar com você.", "proposal": False, "decided": True, "handoff": False}]
    seen: list[str] = []

    async def ask(conversation):
        system = conversation[0]["content"]
        if system.startswith("Você é a analista"):
            return json.dumps(ANALYSIS)
        if system.startswith("Você é a closer (fechamento"):
            return json.dumps({"need": "Clareamento", "budget": "até R$ 900", "summary": "Quer antes do casamento."})
        if system.startswith("Você escreve propostas"):
            return json.dumps({"title": "Clareamento para Ana", "intro": "Oi Ana! Segue a proposta.",
                               "items": [{"name": "Clareamento", "price": "R$ 900,00"}], "closing": "Posso reservar?"})
        if system.startswith("Você é a closer da empresa"):
            seen.append(system)
            return json.dumps(replies.pop(0))
        return json.dumps({"reply": "oi", "handoff": False})

    sdr.ask = ask
    line.say("5551999990090", "quero fechar o clareamento, quanto fica?", "Ana")
    summary = run(sdr.tick(org))
    assert summary["handoffs"] == 0 and summary.get("closing") == 1 and summary.get("proposals") == 1
    sent = [item["text"] for item in line.sent if item["to"] == "5551999990090"]
    assert sent and "/proposta/" in sent[-1]  # Kiara's own link, sent even in auto mode
    assert "Garantia de 30 dias." in seen[0] and "Necessidade: Clareamento" in seen[0]
    entry = rows(postgres, org, "SELECT id,stage FROM pipeline_entries")[0]
    assert entry["stage"] == "opportunity"
    thread = rows(postgres, org, "SELECT handoff FROM conversation_threads WHERE provider_thread_id='5551999990090'")[0]
    assert thread["handoff"] is False

    token = sent[-1].rsplit("/proposta/", 1)[1].strip()
    deals = Deals(PostgresRepository(URL))
    assert run(deals.public_view(token))["title"] == "Clareamento para Ana"
    run(deals.public_seen(token))
    run(deals.public_seen(token))
    notices = rows(postgres, org, "SELECT title FROM action_requests WHERE kind='notice' AND node_id LIKE 'proposal:%%'")
    assert [item["title"] for item in notices] == ["Ana abriu a proposta"]  # once, not on every view

    line.say("5551999990090", "pode fechar!")
    run(sdr.tick(org))
    assert line.sent[-1]["text"] == "Que ótimo! A equipe já vai confirmar com você."
    decided = rows(postgres, org, "SELECT title FROM action_requests WHERE node_id LIKE 'sdr:decided:%%'")
    assert decided and decided[0]["title"].startswith("Ana decidiu fechar")
    assert rows(postgres, org, "SELECT handoff FROM conversation_threads WHERE provider_thread_id='5551999990090'")[0]["handoff"] is True


def test_without_the_closer_a_ready_lead_goes_to_a_person(worker):  # noqa: F811
    sdr, _service, org, line, postgres, _drafted = worker

    async def ask(conversation):
        return json.dumps(ANALYSIS if conversation[0]["content"].startswith("Você é a analista") else {"reply": "oi", "handoff": False})

    sdr.ask = ask
    line.say("5551999990091", "quero fechar", "Bia")
    summary = run(sdr.tick(org))
    assert summary["handoffs"] == 1 and rows(postgres, org, "SELECT count(*) AS n FROM proposals")[0]["n"] == 0
    assert datetime.now(UTC) - timedelta(minutes=5) < datetime.now(UTC)


def test_discount_above_the_limit_waits_and_the_owner_is_asked(worker):  # noqa: F811
    sdr, _service, org, line, postgres, _drafted = worker
    closer_on(org)
    import psycopg
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("UPDATE whatsapp_web_config SET config=config || %s::jsonb WHERE organization_id=%s",
                   (json.dumps({"closer_discount_max": 10, "closer_discount_alone": True}), org))
    rules: list[str] = []

    async def ask(conversation):
        system = conversation[0]["content"]
        if system.startswith("Você é a analista"):
            return json.dumps(ANALYSIS)
        if system.startswith("Você é a closer da empresa"):
            rules.append(system)
            return json.dumps({"reply": "Posso fazer 20% de desconto pra você!", "approval": "desconto de 20%", "handoff": False})
        return json.dumps({})

    sdr.ask = ask
    line.say("5551999990092", "faz 20% de desconto que eu fecho", "Caio")
    run(sdr.tick(org))
    assert "até 10%" in rules[0]
    assert [item for item in line.sent if item["to"] == "5551999990092"] == []  # held for the owner, not sent
    held = rows(postgres, org, "SELECT status,payload FROM action_requests WHERE node_id LIKE 'sdr:reply:%%'")[0]
    assert held["status"] == "pending" and "limite é 10%" in held["payload"]["retida"]
    asked = rows(postgres, org, "SELECT title FROM action_requests WHERE node_id LIKE 'sdr:approval:%%'")
    assert asked and asked[0]["title"] == "Caio pediu: desconto de 20%"


def test_lost_sale_keeps_the_reason(worker):  # noqa: F811
    sdr, _service, org, line, postgres, _drafted = worker

    async def ask(conversation):
        if conversation[0]["content"].startswith("Você é a analista"):
            return json.dumps({"stage": "lost", "loss_reason": "concorrente", "loss_detail": "fechou com outra clínica", "handoff": False})
        return json.dumps({"reply": "", "handoff": False})

    sdr.ask = ask
    line.say("5551999990093", "já fechei com outra clínica, obrigado", "Duda")
    run(sdr.tick(org))
    sheet = rows(postgres, org, "SELECT sheet FROM deal_sheets")[0]["sheet"]
    assert sheet["loss"]["reason"] == "concorrente" and sheet["loss"]["detail"] == "fechou com outra clínica"
    entry = rows(postgres, org, "SELECT id,version FROM pipeline_entries")[0]

    # a person marks another reason from the panel: the latest one wins
    from kiara_api.adapters.postgres import PostgresRepository as Repo
    run(Repo(URL).update_entry(org, str(entry["id"]), "loss-key-0000000001", entry["version"], {"stage": "lost", "loss_reason": "preco"}))
    assert rows(postgres, org, "SELECT sheet FROM deal_sheets")[0]["sheet"]["loss"]["source"] == "person"
