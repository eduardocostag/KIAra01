"""Agenda de verdade: the client's Google Calendar, connected in one click with Kiara's own Google app.

Kiara reads the busy times of the client's main calendar, offers only free slots in the conversation (within the days,
hours and length the client set in Configurações → Atendimento) and, when the client allows it, books the chosen slot
herself. Without the connection, scheduling works as before: Kiara takes the request and the team confirms.

OAuth: Kiara's Google client (GOOGLE_OAUTH_CLIENT_ID/SECRET, or the Google Ads client when it is the same app), scope
calendar.events only. The refresh token is kept encrypted in the vault (provider google_calendar). Times are Brasília.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated, Any, Callable

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

PROVIDER = "google_calendar"
SCOPE = "https://www.googleapis.com/auth/calendar.events"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"
CALLBACK_PATH = "/app/settings/google-agenda"
BRASILIA = timezone(timedelta(hours=-3))
WEEKDAYS = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"]
SLOT_CODE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
NOTICE = timedelta(hours=2)   # never offer a slot that starts too soon
HORIZON_DAYS = 10
CACHE_SECONDS = 60
Context = Annotated[RequestContext, Depends(authenticated_context)]  # module level: routes resolve it by name
Http = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, Any]]]


def default_http(method: str, url: str, headers: dict[str, str], data: bytes | None) -> tuple[int, dict[str, Any]]:
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310 - fixed Google hosts
            body = response.read(500_000)
            return response.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read(100_000) or b"{}")
        except ValueError:
            return error.code, {}


def platform_client() -> dict[str, str] | None:
    """Kiara's Google OAuth client. The Google Ads client is reused when no separate one is set (same Google app)."""
    client_id = (os.getenv("GOOGLE_OAUTH_CLIENT_ID") or os.getenv("GOOGLE_ADS_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("GOOGLE_OAUTH_CLIENT_SECRET") or os.getenv("GOOGLE_ADS_CLIENT_SECRET") or "").strip()
    if not (client_id.endswith(".apps.googleusercontent.com") and client_secret):
        return None
    return {"client_id": client_id, "client_secret": client_secret}


# ---------------------------------------------------------------- slots (pure, tested)

def _minutes(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def slot_code(moment: datetime) -> str:
    return moment.astimezone(BRASILIA).strftime("%Y-%m-%dT%H:%M")


def slot_label(code: str) -> str:
    moment = datetime.strptime(code, "%Y-%m-%dT%H:%M")
    return f"{WEEKDAYS[(moment.weekday() + 1) % 7]} {moment:%d/%m} às {moment:%H:%M}"


def parse_code(code: str) -> datetime | None:
    if not SLOT_CODE.match(code or ""):
        return None
    try:
        return datetime.strptime(code, "%Y-%m-%dT%H:%M").replace(tzinfo=BRASILIA)
    except ValueError:
        return None


def free_slots(busy: list[tuple[datetime, datetime]], agenda: Any, now: datetime, *, limit: int = 8, per_day: int = 3) -> list[str]:
    """Free starts within the client's days and hours, a few per day so the options spread over the week."""
    length = timedelta(minutes=int(agenda.minutes))
    earliest = now + NOTICE
    found: list[str] = []
    today = now.astimezone(BRASILIA).date()
    for offset in range(HORIZON_DAYS + 1):
        day = today + timedelta(days=offset)
        if (day.weekday() + 1) % 7 not in agenda.days:
            continue
        start = datetime.combine(day, datetime.min.time(), BRASILIA) + timedelta(minutes=_minutes(agenda.start))
        end = datetime.combine(day, datetime.min.time(), BRASILIA) + timedelta(minutes=_minutes(agenda.end))
        taken = 0
        slot = start
        while slot + length <= end and taken < per_day:
            if slot >= earliest and not any(slot < busy_end and busy_start < slot + length for busy_start, busy_end in busy):
                found.append(slot_code(slot))
                taken += 1
                if len(found) >= limit:
                    return found
            slot += length
    return found


def busy_times(events: list[dict[str, Any]]) -> list[tuple[datetime, datetime]]:
    """Busy intervals from Google events (all-day events block the whole day; free-marked events are ignored)."""
    result = []
    for event in events:
        if event.get("status") == "cancelled" or event.get("transparency") == "transparent":
            continue
        start, end = event.get("start") or {}, event.get("end") or {}
        try:
            if "dateTime" in start:
                result.append((datetime.fromisoformat(start["dateTime"]), datetime.fromisoformat(end["dateTime"])))
            elif "date" in start:
                first, last = date.fromisoformat(start["date"]), date.fromisoformat(end.get("date") or start["date"])
                result.append((datetime.combine(first, datetime.min.time(), BRASILIA), datetime.combine(last, datetime.min.time(), BRASILIA)))
        except (ValueError, KeyError):
            continue
    return result


# ---------------------------------------------------------------- service

class ConnectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    redirect_uri: str = Field(min_length=10, max_length=300)

    @field_validator("redirect_uri")
    @classmethod
    def _redirect(cls, value: str) -> str:
        parsed = urllib.parse.urlparse(value.strip())
        local = parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")
        if not (parsed.scheme == "https" or local) or parsed.path.rstrip("/") != CALLBACK_PATH or parsed.query or parsed.fragment:
            raise ValueError("Endereço de retorno inválido.")
        return f"{parsed.scheme}://{parsed.netloc}{CALLBACK_PATH}"


class CallbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=5, max_length=1000)
    state: str = Field(min_length=10, max_length=100)


class CalendarService:
    def __init__(self, postgres: PostgresRepository | None, vault, *, http: Http = default_http,
                 now: Callable[[], datetime] | None = None) -> None:
        self._postgres, self._vault, self._http = postgres, vault, http
        self._now = now or (lambda: datetime.now(UTC))
        self._cache: dict[str, tuple[float, dict[str, Any] | None]] = {}

    # -- connection
    async def _credentials(self, organization_id: str) -> dict[str, str]:
        if self._vault is None:
            return {}
        return await self._vault.credentials_for(organization_id, PROVIDER) or {}

    async def status(self, organization_id: str) -> dict[str, Any]:
        credentials = await self._credentials(organization_id)
        return {"available": platform_client() is not None and self._vault is not None,
                "connected": bool(credentials.get("refresh_token")), "email": credentials.get("email", ""),
                "connected_at": credentials.get("connected_at", "")}

    async def connect(self, organization_id: str, body: ConnectInput) -> dict[str, Any]:
        client = platform_client()
        if client is None or self._vault is None:
            raise ApiError(503, "calendar_unavailable", "A conexão com a Google Agenda ainda não está liberada.")
        state = secrets.token_urlsafe(24)
        current = await self._credentials(organization_id)
        await self._vault.save(organization_id, PROVIDER, {**{key: value for key, value in current.items() if key in {"refresh_token", "email", "connected_at"}},
                                                          "oauth_state": state, "redirect_uri": body.redirect_uri})
        query = urllib.parse.urlencode({"client_id": client["client_id"], "redirect_uri": body.redirect_uri, "response_type": "code",
                                        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state})
        return {"auth_url": f"{AUTH_URL}?{query}"}

    async def callback(self, organization_id: str, body: CallbackInput) -> dict[str, Any]:
        client = platform_client()
        credentials = await self._credentials(organization_id)
        expected = credentials.get("oauth_state", "")
        if client is None or not expected or not secrets.compare_digest(expected, body.state):
            raise ApiError(422, "calendar_state_mismatch", "Esse retorno do Google não é desta conexão. Clique em Conectar de novo.")
        form = urllib.parse.urlencode({"code": body.code, "client_id": client["client_id"], "client_secret": client["client_secret"],
                                       "redirect_uri": credentials.get("redirect_uri", ""), "grant_type": "authorization_code"}).encode()
        status, payload = await asyncio.to_thread(self._http, "POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form)
        refresh = payload.get("refresh_token") if isinstance(payload, dict) else None
        if status != 200 or not refresh:
            raise ApiError(422, "calendar_oauth_failed", "O Google não liberou o acesso à agenda. Tente conectar de novo.")
        saved = {"refresh_token": str(refresh), "connected_at": self._now().isoformat()}
        try:
            code, calendar = await asyncio.to_thread(self._http, "GET", f"{API}/calendars/primary",
                                                     {"Authorization": f"Bearer {payload.get('access_token', '')}"}, None)
            if code == 200 and isinstance(calendar.get("id"), str):
                saved["email"] = calendar["id"][:200]
        except Exception:  # noqa: BLE001 - the account name is a nicety
            pass
        await self._vault.save(organization_id, PROVIDER, saved)
        self._cache.pop(organization_id, None)
        return await self.status(organization_id)

    async def disconnect(self, organization_id: str) -> None:
        if self._vault is not None:
            await self._vault.disconnect(organization_id, PROVIDER)
        self._cache.pop(organization_id, None)

    async def _token(self, credentials: dict[str, str]) -> str | None:
        client = platform_client()
        if client is None or not credentials.get("refresh_token"):
            return None
        form = urllib.parse.urlencode({**client, "refresh_token": credentials["refresh_token"], "grant_type": "refresh_token"}).encode()
        status, payload = await asyncio.to_thread(self._http, "POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form)
        return str(payload["access_token"]) if status == 200 and payload.get("access_token") else None

    async def _busy(self, token: str, first: datetime, last: datetime) -> list[tuple[datetime, datetime]] | None:
        query = urllib.parse.urlencode({"timeMin": first.isoformat(), "timeMax": last.isoformat(), "singleEvents": "true",
                                        "orderBy": "startTime", "maxResults": "250"})
        status, payload = await asyncio.to_thread(self._http, "GET", f"{API}/calendars/primary/events?{query}",
                                                  {"Authorization": f"Bearer {token}"}, None)
        return busy_times(payload.get("items") or []) if status == 200 else None

    # -- used by the conversations
    async def agenda(self, organization_id: str) -> dict[str, Any] | None:
        """{"slots": [codes], "confirm": bool} for the AI, or None when there is no connected calendar (or it failed).
        Cached a minute: the SDR asks once per tick for every conversation."""
        cached = self._cache.get(organization_id)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        result = None
        try:
            credentials = await self._credentials(organization_id)
            token = await self._token(credentials) if credentials.get("refresh_token") else None
            if token:
                agenda = await self._settings(organization_id)
                now = self._now()
                busy = await self._busy(token, now, now + timedelta(days=HORIZON_DAYS + 1))
                if busy is not None:
                    result = {"slots": free_slots(busy, agenda, now), "confirm": bool(agenda.confirm)}
        except Exception:  # noqa: BLE001 - without the calendar, Kiara takes the request and the team confirms
            result = None
        self._cache[organization_id] = (time.monotonic(), result)
        return result

    async def _settings(self, organization_id: str):
        from .service_setup import Agenda, read_setup
        if self._postgres is None:
            return Agenda()
        async with self._postgres._transaction(organization_id) as connection:
            setup = await read_setup(connection, _uuid("organization", organization_id))
        return setup.agenda or Agenda()

    async def book(self, organization_id: str, code: str, *, title: str, details: str) -> dict[str, Any] | None:
        """Books the slot when the client lets Kiara confirm. {"ok": True, "label": ...} when booked, {"ok": False} when
        the slot is no longer free (or outside the client's hours), None when there is nothing to do (no calendar, or
        the team confirms)."""
        start = parse_code(code)
        credentials = await self._credentials(organization_id)
        if start is None or not credentials.get("refresh_token"):
            return None
        agenda = await self._settings(organization_id)
        if not agenda.confirm:
            return None
        token = await self._token(credentials)
        if not token:
            return None
        end = start + timedelta(minutes=int(agenda.minutes))
        inside = ((start.weekday() + 1) % 7 in agenda.days and start >= self._now() + NOTICE
                  and _minutes(agenda.start) <= start.hour * 60 + start.minute and end.hour * 60 + end.minute <= _minutes(agenda.end)
                  and end.date() == start.date())
        busy = await self._busy(token, start - timedelta(minutes=1), end + timedelta(minutes=1)) if inside else None
        if busy is None or any(start < busy_end and busy_start < end for busy_start, busy_end in busy):
            self._cache.pop(organization_id, None)
            return {"ok": False}
        event = {"summary": title[:200], "description": details[:2000],
                 "start": {"dateTime": start.isoformat(), "timeZone": "America/Sao_Paulo"},
                 "end": {"dateTime": end.isoformat(), "timeZone": "America/Sao_Paulo"}}
        status, _payload = await asyncio.to_thread(self._http, "POST", f"{API}/calendars/primary/events",
                                                   {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                                                   json.dumps(event).encode())
        self._cache.pop(organization_id, None)
        return {"ok": True, "label": slot_label(code)} if status in (200, 201) else {"ok": False}


WRITE_ROLES = {"owner", "admin"}


def create_calendar_router(service: CalendarService) -> APIRouter:
    router = APIRouter(prefix="/v1/calendar", tags=["calendar"])

    def owner(context: RequestContext) -> None:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "calendar_forbidden", "Só o dono ou um administrador conecta a agenda.")

    @router.get("")
    async def status(context: Context) -> dict[str, Any]:
        return await service.status(context.organization_id)

    @router.post("/connect")
    async def connect(body: ConnectInput, context: Context) -> dict[str, Any]:
        owner(context)
        return await service.connect(context.organization_id, body)

    @router.post("/callback")
    async def callback(body: CallbackInput, context: Context) -> dict[str, Any]:
        owner(context)
        return await service.callback(context.organization_id, body)

    @router.delete("")
    async def disconnect(context: Context) -> dict[str, Any]:
        owner(context)
        await service.disconnect(context.organization_id)
        return {"connected": False}

    @router.get("/slots")
    async def slots(context: Context) -> dict[str, Any]:
        agenda = await service.agenda(context.organization_id)
        return {"slots": [{"code": code, "label": slot_label(code)} for code in (agenda or {}).get("slots", [])]}

    return router
