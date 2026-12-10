"""Instagram Direct and Messenger in the one inbox: Meta's webhook, turning the channels on, one record per person and
Kiara answering on those channels. The Graph API is a recorder; nobody real receives anything.

The database tests run only with the disposable test database (port 55432); see test_attendance_db.py."""
import hashlib
import hmac
import json
import random
from datetime import UTC, datetime, timedelta

import pytest

from kiara_api import meta_messaging
from kiara_api.meta_messaging import MetaMessaging, parse_events, phone_in

from test_attendance_db import OWNER_URL, URL, rows
from test_attendance_e2e import owner, run, worker  # noqa: F401 - the fixture

db = pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
SECRET = "segredo-do-app"


def ids() -> tuple[str, str]:
    base = random.randint(10**14, 10**15 - 1)
    return str(base), str(base + 1)


def event(kind: str, account: str, peer: str, text: str = "", *, echo=False, mid="", attachments=None) -> dict:
    message = {"mid": mid or f"m_{random.randint(1, 10**12)}"}
    if text:
        message["text"] = text
    if attachments:
        message["attachments"] = attachments
    if echo:
        message["is_echo"] = True
    sender, recipient = (account, peer) if echo else (peer, account)
    return {"object": kind, "entry": [{"id": account, "messaging": [
        {"sender": {"id": sender}, "recipient": {"id": recipient}, "timestamp": int(datetime.now(UTC).timestamp() * 1000), "message": message}]}]}


def signed(payload: dict) -> tuple[bytes, str]:
    raw = json.dumps(payload).encode()
    return raw, "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- pure parts

def test_phone_written_in_the_message():
    assert phone_in("meu zap é (51) 99999-1234, chama lá") == "5551999991234"
    assert phone_in("+55 11 98888 7777") == "5511988887777"
    assert phone_in("o pedido 123456 chegou") == ""
    assert phone_in("") == ""


def test_webhook_events_become_messages():
    found = parse_events(event("instagram", "111", "222", "oi, quanto custa?"))
    assert found[0]["channel"] == "instagram" and found[0]["peer"] == "222" and found[0]["direction"] == "inbound"
    echo = parse_events(event("page", "111", "222", "respondido pelo celular", echo=True))[0]
    assert echo["channel"] == "facebook" and echo["peer"] == "222" and echo["direction"] == "outbound"
    photo = parse_events(event("instagram", "111", "222", attachments=[{"type": "image", "payload": {}}]))[0]
    assert photo["text"] == "[imagem]"
    assert parse_events({"object": "page", "entry": [{"id": "111", "messaging": [{"read": {"watermark": 1}}]}]}) == []
    with pytest.raises(ValueError):
        parse_events({"object": "whatsapp_business_account", "entry": []})


# ---------------------------------------------------------------- with the database

@pytest.fixture()
def meta(monkeypatch, worker):  # noqa: F811
    sdr, _service, org, _line, postgres, _drafted = worker
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", "verifica")
    page, insta = ids()
    calls: list[tuple] = []

    def graph(method, path, *, version, token=None, params=None, body=None, **_):
        calls.append((method, path, body))
        if path == "me/accounts":
            return {"data": [{"id": page, "name": "Clínica Sorriso",
                              "instagram_business_account": {"id": insta, "username": "clinicasorriso"}}]}
        if path == page and (params or {}).get("fields") == "access_token":
            return {"access_token": "page-token"}
        if path.endswith("/subscribed_apps"):
            return {"success": True}
        return {"name": "Marina Souza"}

    vault = sdr.inbox.integrations
    run(vault.save(org, "meta_publishing", {"access_token": "user-token", "app_secret": ""}))
    service = MetaMessaging(postgres, vault, graph=graph)
    return service, sdr, org, postgres, page, insta, calls


@db
def test_turning_on_subscribes_the_page_and_links_both_channels(meta):
    service, _sdr, org, _postgres, page, insta, calls = meta
    status = run(service.activate(owner(org)))
    assert {(item["kind"], item["id"]) for item in status["channels"]} == {("page", page), ("instagram", insta)}
    assert ("POST", f"{page}/subscribed_apps", None) in calls
    assert status["problems"] == [] and status["meta_connected"] is True


@db
def test_a_direct_lands_in_the_inbox_and_joins_the_contact_by_phone(meta):
    service, _sdr, org, postgres, _page, insta, _calls = meta
    run(service.activate(owner(org)))
    raw, signature = signed(event("instagram", insta, "90001", "oi! quero saber do clareamento"))
    assert run(service.receive(raw, signature)) == {"accepted": 1}
    assert run(service.receive(raw, signature)) == {"accepted": 0}  # Meta retries: stored once
    thread = rows(postgres, org, "SELECT channel,metadata,consumer_id FROM conversation_threads WHERE channel='instagram'")[0]
    assert thread["metadata"]["via"] == "meta_page" and thread["metadata"]["recipient_id"] == "90001"
    name = rows(postgres, org, "SELECT display_name FROM consumers WHERE id=%s", thread["consumer_id"])[0]["display_name"]
    assert name == "Marina Souza"

    with pytest.raises(Exception):
        run(service.receive(raw, "sha256=errado"))

    # The same person already talks on WhatsApp: writing the number in the Direct joins both conversations.
    import psycopg
    with psycopg.connect(OWNER_URL, autocommit=True) as conn:
        whatsapp = conn.execute("SELECT consumer_id FROM conversation_threads WHERE organization_id=%s AND channel='whatsapp' LIMIT 1", (org,)).fetchone()
    if whatsapp is None:  # no WhatsApp conversation in this workspace yet: one comes through the inbox
        from kiara_api.unified_inbox import ingest_message

        async def add():
            async with postgres._transaction(org) as connection:
                await ingest_message(connection, org, channel="whatsapp", identity="5551999991234", external_id="w1",
                                     text="oi", occurred_at=datetime.now(UTC) - timedelta(days=1), direction="inbound", name="Marina")
        run(add())
    raw, signature = signed(event("instagram", insta, "90001", "meu whats é 51 99999-1234"))
    run(service.receive(raw, signature))
    owners = rows(postgres, org, "SELECT channel,consumer_id FROM conversation_threads WHERE channel IN ('instagram','whatsapp')")
    assert len({row["consumer_id"] for row in owners}) == 1  # one person, one record


@db
def test_kiara_answers_the_direct_when_the_channel_is_on(meta, monkeypatch):
    service, sdr, org, postgres, page, insta, _calls = meta
    run(service.activate(owner(org)))
    sent: list[tuple] = []

    def send(client, page_id, peer, text):
        sent.append((page_id, peer, text))
        return f"mid.{len(sent)}"

    monkeypatch.setattr(meta_messaging, "send_message", send)
    import psycopg
    with psycopg.connect(OWNER_URL, autocommit=True) as conn:
        conn.execute("UPDATE whatsapp_web_config SET config=config || %s::jsonb WHERE organization_id=%s",
                     (json.dumps({"ai_channels": ["instagram"]}), org))

    raw, signature = signed(event("instagram", insta, "90002", "vocês atendem sábado?"))
    run(service.receive(raw, signature))
    raw, signature = signed(event("page", page, "90003", "oi pelo messenger"))
    run(service.receive(raw, signature))
    prompts = []

    async def ask(conversation):
        prompts.append(conversation[0]["content"])
        if conversation[0]["content"].startswith("Você atende"):
            return json.dumps({"reply": "Oi! Posso te ajudar com orçamento.", "handoff": False})
        return json.dumps({"stage": "contacted", "temperature": "warm", "score": 50, "summary": "quer saber", "handoff": False})

    sdr.ask = ask
    run(sdr.tick(org))
    assert any("pelo Direct do Instagram" in prompt for prompt in prompts)
    assert [(item[0], item[1]) for item in sent] == [(page, "90002")]  # Instagram on, Messenger off
    assert sent[0][2] == "Oi! Posso te ajudar com orçamento."
    stored = rows(postgres, org, "SELECT body FROM messages WHERE direction='outbound' ORDER BY sent_at")
    assert stored and stored[-1]["body"] == "Oi! Posso te ajudar com orçamento."


@db
def test_no_reply_after_meta_window(meta, monkeypatch):
    service, sdr, org, postgres, _page, insta, _calls = meta
    run(service.activate(owner(org)))
    old = event("instagram", insta, "90004", "oi")
    old["entry"][0]["messaging"][0]["timestamp"] = int((datetime.now(UTC) - timedelta(days=2)).timestamp() * 1000)
    raw, signature = signed(old)
    run(service.receive(raw, signature))
    thread = rows(postgres, org, "SELECT id FROM conversation_threads WHERE channel='instagram'")[0]["id"]
    from kiara_api.http.errors import ApiError
    from kiara_api.unified_inbox import InboxReply
    with pytest.raises(ApiError) as problem:
        run(sdr.inbox.reply(org, str(thread), InboxReply(text="oi", idempotency_key="teste-janela-1")))
    assert problem.value.code == "meta_window_closed"
