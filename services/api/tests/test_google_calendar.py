"""Agenda de verdade: free slots, booking in the client's Google Calendar and the conversation glue (Google replaced)."""
import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from kiara_api import google_calendar as gc
from kiara_api import service_actions as sa
from kiara_api.google_calendar import BRASILIA, CalendarService, ConnectInput, CallbackInput, busy_times, free_slots, slot_label
from kiara_api.http.errors import ApiError
from kiara_api.service_setup import Agenda

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")
MONDAY_7AM = datetime(2026, 12, 14, 7, 0, tzinfo=BRASILIA)


def run(coroutine):
    return asyncio.run(coroutine)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=BRASILIA)


def test_free_slots_respect_hours_notice_busy_times_and_spread_over_days():
    agenda = Agenda(minutes=60, days=[1, 2, 3, 4, 5], start="08:00", end="12:00")
    busy = [(at(14, 10), at(14, 11))]
    slots = free_slots(busy, agenda, MONDAY_7AM, limit=6)
    # 08:00 is too soon (2 h notice), 10:00 is taken; Tuesday fills the rest, 3 per day at most.
    assert slots == ["2026-12-14T09:00", "2026-12-14T11:00", "2026-12-15T08:00", "2026-12-15T09:00", "2026-12-15T10:00",
                     "2026-12-16T08:00"]
    assert slot_label("2026-12-14T09:00") == "seg 14/12 às 09:00"
    weekend_only = Agenda(days=[6], start="09:00", end="11:00", minutes=60)
    assert free_slots([], weekend_only, MONDAY_7AM, limit=3) == ["2026-12-19T09:00", "2026-12-19T10:00"]  # 10 days ahead at most


def test_busy_times_block_all_day_events_and_skip_free_or_cancelled_ones():
    events = [{"start": {"date": "2026-12-15"}, "end": {"date": "2026-12-16"}},
              {"start": {"dateTime": "2026-12-14T09:00:00-03:00"}, "end": {"dateTime": "2026-12-14T09:30:00-03:00"}, "transparency": "transparent"},
              {"start": {"dateTime": "2026-12-14T11:00:00-03:00"}, "end": {"dateTime": "2026-12-14T12:00:00-03:00"}, "status": "cancelled"},
              {"start": {"dateTime": "bad"}}]
    busy = busy_times(events)
    assert busy == [(at(15, 0), at(16, 0))]
    agenda = Agenda(minutes=60, days=[1, 2], start="08:00", end="10:00")
    assert free_slots(busy, agenda, MONDAY_7AM, limit=3) == ["2026-12-14T09:00", "2026-12-21T08:00", "2026-12-21T09:00"]


class Vault:
    def __init__(self, credentials=None):
        self.data = dict(credentials or {})

    async def credentials_for(self, organization_id, provider):
        assert provider == "google_calendar"
        return dict(self.data) if self.data else None

    async def save(self, organization_id, provider, credentials):
        self.data = dict(credentials)

    async def disconnect(self, organization_id, provider):
        self.data = {}


class Google:
    """Google's token and Calendar endpoints, in memory."""

    def __init__(self, busy=()):
        self.events = [{"start": {"dateTime": a.isoformat()}, "end": {"dateTime": b.isoformat()}} for a, b in busy]
        self.created = []

    def __call__(self, method, url, headers, data):
        if url == gc.TOKEN_URL:
            form = parse_qs(data.decode())
            if form["grant_type"] == ["authorization_code"]:
                return 200, {"access_token": "a1", "refresh_token": "r1"}
            return (200, {"access_token": "a2", "expires_in": 3600}) if form["refresh_token"] == ["r1"] else (400, {})
        assert headers["Authorization"].startswith("Bearer ")
        if url.endswith("/calendars/primary"):
            return 200, {"id": "clinica@gmail.com"}
        if method == "GET" and "/events?" in url:
            return 200, {"items": self.events}
        if method == "POST" and url.endswith("/events"):
            event = json.loads(data)
            self.created.append(event)
            self.events.append(event)
            return 200, {"id": "ev1"}
        return 404, {}


class Settings(CalendarService):
    """The client's Configurações without a database."""

    def __init__(self, *args, agenda=None, **kwargs):
        super().__init__(None, *args, **kwargs)
        self.agenda_settings = agenda or Agenda(minutes=60, days=[1, 2, 3, 4, 5], start="08:00", end="12:00")

    async def _settings(self, organization_id):
        return self.agenda_settings


@pytest.fixture
def kiara_google(monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "123-abc.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "s3cr3t")


def test_one_click_connection_keeps_only_the_refresh_token(kiara_google):
    vault, google = Vault(), Google()
    service = Settings(vault, http=google, now=lambda: MONDAY_7AM)
    assert run(service.status("org"))["available"] is True
    start = run(service.connect("org", ConnectInput(redirect_uri="https://kiaraleads.com.br/app/settings/google-agenda")))
    query = parse_qs(urlsplit(start["auth_url"]).query)
    assert query["scope"] == [gc.SCOPE] and query["client_id"] == ["123-abc.apps.googleusercontent.com"]
    with pytest.raises(ApiError):
        run(service.callback("org", CallbackInput(code="abcde", state="wrong-state-123")))
    status = run(service.callback("org", CallbackInput(code="abcde", state=query["state"][0])))
    assert status["connected"] and status["email"] == "clinica@gmail.com"
    assert set(vault.data) == {"refresh_token", "connected_at", "email"} and "s3cr3t" not in json.dumps(vault.data)
    with pytest.raises(ValueError):
        ConnectInput(redirect_uri="https://evil.example/app/settings/google-agenda?x=1")


def test_without_kiaras_google_app_nothing_is_offered(monkeypatch):
    for name in ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "GOOGLE_ADS_CLIENT_ID", "GOOGLE_ADS_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    service = Settings(Vault({"refresh_token": "r1"}), http=Google())
    assert run(service.status("org"))["available"] is False
    assert run(service.agenda("org")) is None
    with pytest.raises(ApiError):
        run(service.connect("org", ConnectInput(redirect_uri="https://kiaraleads.com.br/app/settings/google-agenda")))


def test_booking_checks_the_slot_again_and_respects_the_clients_choice(kiara_google):
    google = Google(busy=[(at(14, 10), at(14, 11))])
    service = Settings(Vault({"refresh_token": "r1"}), http=google, now=lambda: MONDAY_7AM)
    agenda = run(service.agenda("org"))
    assert agenda["confirm"] is True and agenda["slots"][:2] == ["2026-12-14T09:00", "2026-12-14T11:00"]
    booked = run(service.book("org", "2026-12-14T09:00", title="Limpeza · Joana", details="x"))
    assert booked == {"ok": True, "label": "seg 14/12 às 09:00"}
    assert google.created[0]["start"]["dateTime"] == "2026-12-14T09:00:00-03:00" and google.created[0]["summary"] == "Limpeza · Joana"
    assert run(service.book("org", "2026-12-14T09:00", title="Outro", details="")) == {"ok": False}  # just taken
    assert run(service.book("org", "2026-12-14T13:00", title="Fora", details="")) == {"ok": False}  # outside the hours
    assert run(service.book("org", "2026-12-13T09:00", title="Domingo", details="")) == {"ok": False}
    assert len(google.created) == 1
    service.agenda_settings = Agenda(confirm=False)
    assert run(service.book("org", "2026-12-15T09:00", title="Equipe", details="")) is None  # the team confirms
    assert run(Settings(Vault(), http=google).book("org", "2026-12-15T09:00", title="x", details="")) is None


def test_the_ai_sees_only_free_slots_and_the_reply_carries_the_confirmation():
    agenda = {"slots": ["2026-12-14T09:00", "2026-12-15T10:00"], "confirm": True}
    prompt = sa.actions_prompt(["schedule", "order"], agenda)
    assert "[2026-12-14T09:00] seg 14/12 às 09:00" in prompt and "nunca invente outro" in prompt and "vai confirmar na agenda" in prompt
    assert "order (pedido)" in prompt
    assert "[2026-" not in sa.actions_prompt(["schedule"])  # without the calendar: as before
    request = sa.normalize_request({"kind": "schedule", "service": "Limpeza", "when": "seg 9h", "name": "Joana", "slot": "[2026-12-14T09:00]"}, ["schedule"])
    assert request["data"]["slot"] == "2026-12-14T09:00"
    assert "slot" not in sa.normalize_request({"kind": "schedule", "service": "a", "when": "b", "name": "c", "slot": "amanhã"}, ["schedule"])["data"]
    request["confirmation"] = "Agendado: seg 14/12 às 09:00. Te esperamos!"
    assert sa.with_protocol("Perfeito, Joana!", "A-12345", request) == "Perfeito, Joana!\nAgendado: seg 14/12 às 09:00. Te esperamos!\nProtocolo: A-12345"
    assert sa.with_protocol("Ok", "A-1") == "Ok\nProtocolo: A-1"


@pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
def test_a_booked_request_is_done_and_a_taken_slot_stays_for_the_team():
    import psycopg
    from kiara_api.adapters import postgres as adapter
    from kiara_api.adapters.postgres import PostgresRepository
    from kiara_api.unified_inbox import ingest_message

    org = uuid4()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("INSERT INTO organizations(id,slug,name) VALUES(%s,%s,'Agenda')", (org, f"cal-{org}"))
    adapter._ENSURED_ORGANIZATIONS.add(org)
    postgres = PostgresRepository(URL)

    class Fake:
        def __init__(self):
            self.calls = []

        async def book(self, organization_id, code, *, title, details):
            self.calls.append((organization_id, code, title))
            return {"ok": True, "label": "seg 14/12 às 09:00"} if code.endswith("09:00") else {"ok": False}

    fake = Fake()
    sa.use_calendar(fake)
    try:
        async def register(phone, slot):
            async with postgres._transaction(str(org)) as connection:
                found = await ingest_message(connection, str(org), channel="whatsapp", identity=phone, external_id=str(uuid4()), text="oi",
                                             occurred_at=datetime.now(timezone.utc), direction="inbound", name="Joana")
                request = sa.normalize_request({"kind": "schedule", "service": "Limpeza", "when": "segunda", "name": "Joana", "slot": slot}, ["schedule"])
                protocol = await sa.record_request(connection, org, thread_id=found["thread_id"], consumer_id=None, customer="Joana", request=request)
            return protocol, request

        protocol, request = run(register("5511900000101", "2026-12-14T09:00"))
        assert protocol and request["confirmation"].startswith("Agendado: seg 14/12")
        protocol2, request2 = run(register("5511900000102", "2026-12-14T10:00"))
        assert protocol2 and "acabou de ser ocupado" in request2["confirmation"]
        assert fake.calls[0][0] == str(org) and fake.calls[0][2] == "Limpeza · Joana"
        with psycopg.connect(OWNER_URL, autocommit=True) as db:
            rows = {row[0]: row[1:] for row in db.execute(
                "SELECT protocol,status,data->>'when',data->>'agenda' FROM service_requests WHERE organization_id=%s", (org,)).fetchall()}
            notices = [row[0] for row in db.execute(
                "SELECT title FROM action_requests WHERE organization_id=%s AND kind='notice' ORDER BY created_at", (org,)).fetchall()]
        assert rows[protocol] == ("done", "seg 14/12 às 09:00", "Confirmado na Google Agenda")
        assert rows[protocol2][0] == "open"
        assert notices[0].startswith("Agendado na sua agenda: Joana, seg 14/12 às 09:00") and notices[1].startswith("Novo pedido de agendamento")
    finally:
        sa.use_calendar(None)
