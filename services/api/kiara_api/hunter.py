from __future__ import annotations

import asyncio
import contextvars
import hmac
import importlib.util
import ipaddress
import json
import logging
import os
import re
import socket
import threading
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Literal
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.request import Request as UrlRequest
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Header, Request
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, field_validator

from .adapters.postgres import PostgresRepository, _iso, _uuid
from .browser_runtime import browser_task
from .company_data import CompanyLookupError, fetch_company, find_cnpjs
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .hunter_crm import sync_hunter_results
from .hunter_intelligence import expand_provider_query, understand_search
from .hunter_people import decision_maker, people_from_text
from .hunter_research import (
    BIO_MOBILE,
    assign_relative_temperature,
    buying_signals,
    canonical_public_identity,
    clean_summary,
    extract_contacts,
    extract_public_address,
    filter_results,
    folded,
    lead_identities,
    maps_detail_result,
    merge_public_contacts,
    national_phone,
    normalize_result,
    phone_kind,
    phone_number,
    research_options,
    safe_public_url,
    site_markers,
    slow_marker,
    is_page_audit_marker,
    split_locations,
    website_opportunity,
    whatsapp_link,
)
from .scraping_adapters import (
    analyze_with_scrapegraph,
    fetch_public_with_scrapling,
    parse_with_scrapling,
    protected_emails,
)
from .lead_model import ACTIVE_MODEL
from .search_learning import bio_terms, learned_query, tally

ALLOWED_SOURCES = {"web", "google_maps", "instagram", "facebook"}
DOMAIN_BY_SOURCE = {"instagram": "instagram.com", "facebook": "facebook.com", "google_maps": "google.com"}
SOURCE_TIMEOUT_SECONDS = 130
SOURCE_RETRY_TIMEOUT_SECONDS = 90
ENRICHMENT_TIMEOUT_SECONDS = 45
HUNTER_MAX_RESULTS = 100
SOURCE_LABELS = {"web": "Web pública", "google_maps": "Google Maps", "instagram": "Instagram", "facebook": "Facebook"}
logger = logging.getLogger(__name__)
_PROVIDER_HTTP_SLOTS = threading.BoundedSemaphore(2)
_BROWSERBASE_CIRCUIT_LOCK = threading.Lock()
_BROWSERBASE_DISABLED_UNTIL = 0.0


def _safe_error(exc: BaseException) -> str:
    """Error class and a short message for logs, with URLs, query strings and secrets removed.

    Vercel keeps only the log message (not `extra`), so diagnostics must travel in it.
    """
    text = re.sub(r"(?i)(wss?|https?)://\S+", "<url>", str(exc))
    text = re.sub(r"(?i)(api[_-]?key|token|signing[_-]?key|secret|password)\S*", "<redacted>", text)
    return f"{type(exc).__name__}: {' '.join(text.split())[:180]}"


def _browserbase_circuit_open() -> bool:
    with _BROWSERBASE_CIRCUIT_LOCK:
        return time.monotonic() < _BROWSERBASE_DISABLED_UNTIL


def _trip_browserbase_circuit(error: Exception) -> None:
    """Back off configuration/billing failures that cannot recover immediately."""
    if getattr(error, "status_code", None) not in {401, 402, 403}:
        return
    global _BROWSERBASE_DISABLED_UNTIL
    with _BROWSERBASE_CIRCUIT_LOCK:
        _BROWSERBASE_DISABLED_UNTIL = max(_BROWSERBASE_DISABLED_UNTIL, time.monotonic() + 900)


class SearchCreate(BaseModel):
    market: str
    query: str = Field(min_length=2, max_length=300)
    location: str | None = Field(default=None, max_length=160)
    sources: list[str] = Field(min_length=1, max_length=4)
    result_limit: int = Field(default=10, ge=1, le=HUNTER_MAX_RESULTS)
    research_mode: Literal["broad", "focused"] = "broad"
    objective: str = Field(default="", max_length=500)
    website_filter: Literal["any", "without_website", "with_website"] = "any"
    contact_filter: Literal["any", "phone", "whatsapp"] = "any"

    @field_validator("query", "objective", "location", mode="before")
    @classmethod
    def trim_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("query")
    @classmethod
    def require_business_niche(cls, value: str) -> str:
        if re.fullmatch(r"(?:telefone|telefones|whatsapp|contatos?|leads?|empresas?|quentes?)(?:\s+(?:telefone|telefones|whatsapp|contatos?|leads?|empresas?|quentes?))*", folded(value)):
            raise ValueError("Informe o tipo de negócio, por exemplo: psicólogos ou estúdios de pilates. Telefone e WhatsApp são filtros de contato.")
        return value

    @field_validator("market")
    @classmethod
    def valid_market(cls, value: str) -> str:
        if value not in {"b2c", "b2b"}:
            raise ValueError("market must be b2c or b2b")
        return value

    @field_validator("sources")
    @classmethod
    def valid_sources(cls, value: list[str]) -> list[str]:
        unique = list(dict.fromkeys(value))
        if set(unique) - ALLOWED_SOURCES:
            raise ValueError("unsupported source")
        return unique


class InstagramImport(BaseModel):
    market: Literal["b2c", "b2b"] = "b2c"
    profiles: str = Field(min_length=2, max_length=8000)


class FacebookImport(BaseModel):
    market: Literal["b2c", "b2b"] = "b2c"
    profiles: str = Field(min_length=2, max_length=8000)


_INSTAGRAM_HANDLE = re.compile(r"[A-Za-z0-9_.]{1,30}\Z")
_INSTAGRAM_RESERVED = {"p", "reel", "reels", "explore", "stories", "accounts", "direct", "about"}

_FACEBOOK_HANDLE = re.compile(r"[A-Za-z0-9_.-]{1,60}\Z")
_FACEBOOK_RESERVED = {
    "p", "posts", "photos", "videos", "watch", "groups", "events", "share",
    "sharer", "story.php", "permalink.php", "login", "pages", "help",
    "marketplace", "about", "policies", "recover", "settings", "profile.php",
}


def parse_instagram_import(value: str) -> list[dict[str, Any]]:
    """Parse user-selected public profile identities, never posts or session data."""
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line_number, raw in enumerate(value.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        identity, _, notes = line.partition("|")
        identity = identity.strip()
        notes = notes.strip()
        if identity.startswith("@"):
            handle = identity[1:]
        elif identity.lower().startswith(("https://", "http://")):
            parts = urlsplit(identity)
            host = (parts.hostname or "").lower().removeprefix("www.")
            path = parts.path.strip("/")
            if parts.scheme != "https" or host != "instagram.com" or "/" in path or parts.username or parts.password:
                raise ApiError(422, "invalid_instagram_profile", f"Linha {line_number}: use um @ ou URL de perfil do Instagram.")
            handle = path
        else:
            handle = identity
        if not _INSTAGRAM_HANDLE.fullmatch(handle) or handle.lower() in _INSTAGRAM_RESERVED:
            raise ApiError(422, "invalid_instagram_profile", f"Linha {line_number}: @ inválido ou link que não é perfil.")
        if len(notes) > 300:
            raise ApiError(422, "instagram_note_too_long", f"Linha {line_number}: observação deve ter até 300 caracteres.")
        key = handle.lower()
        if key in seen:
            continue
        seen.add(key)
        results.append({
            "source": "instagram", "title": f"@{handle}",
            "url": f"https://www.instagram.com/{handle}/", "summary": notes,
            "public_data": {"provider": "user_supplied", "manual_import": True,
                            "verification_version": 1, "criterion_status": "manual_review",
                            "profile_handle": handle, "user_notes": notes},
        })
        if len(results) > HUNTER_MAX_RESULTS:
            raise ApiError(422, "instagram_import_too_large", f"Importe até {HUNTER_MAX_RESULTS} perfis por vez.")
    if not results:
        raise ApiError(422, "instagram_import_empty", "Informe pelo menos um @ ou URL de perfil.")
    return results


def parse_facebook_import(value: str) -> list[dict[str, Any]]:
    """Parse user-selected public Facebook page or profile identities, never posts or session data."""
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line_number, raw in enumerate(value.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        identity, _, notes = line.partition("|")
        identity = identity.strip()
        notes = notes.strip()
        if identity.startswith("@"):
            handle = identity[1:]
        elif identity.lower().startswith(("https://", "http://")):
            parts = urlsplit(identity)
            host = (parts.hostname or "").lower().removeprefix("www.")
            path = parts.path.strip("/")
            if parts.scheme != "https" or host not in {"facebook.com", "fb.com"} or "/" in path or parts.username or parts.password:
                raise ApiError(422, "invalid_facebook_profile", f"Linha {line_number}: use um @ ou URL de página/perfil do Facebook.")
            handle = path
        else:
            handle = identity
        if not _FACEBOOK_HANDLE.fullmatch(handle) or handle.lower() in _FACEBOOK_RESERVED:
            raise ApiError(422, "invalid_facebook_profile", f"Linha {line_number}: @ inválido ou link que não é página/perfil.")
        if len(notes) > 300:
            raise ApiError(422, "facebook_note_too_long", f"Linha {line_number}: observação deve ter até 300 caracteres.")
        key = handle.lower()
        if key in seen:
            continue
        seen.add(key)
        results.append({
            "source": "facebook", "title": f"@{handle}",
            "url": f"https://www.facebook.com/{handle}/", "summary": notes,
            "public_data": {"provider": "user_supplied", "manual_import": True,
                            "verification_version": 1, "criterion_status": "manual_review",
                            "profile_handle": handle, "user_notes": notes},
        })
        if len(results) > HUNTER_MAX_RESULTS:
            raise ApiError(422, "facebook_import_too_large", f"Importe até {HUNTER_MAX_RESULTS} perfis por vez.")
    if not results:
        raise ApiError(422, "facebook_import_empty", "Informe pelo menos um @ ou URL de página/perfil.")
    return results


@dataclass(slots=True)
class HunterRepository:
    database: PostgresRepository
    push: Any = None  # web_push.PushService: tells the phone when the weekly search brought new leads

    async def create(self, context: RequestContext, payload: SearchCreate, *, origin: str = "") -> dict[str, Any]:
        org, user = _uuid("organization", context.organization_id), _uuid("user", context.user_id)
        filters = research_options(payload.model_dump())
        async with self.database._transaction(context.organization_id) as connection:
            await connection.execute("SELECT set_config('app.user_id', %s, true)", (str(user),))
            await connection.execute("SELECT kiara.ensure_current_user('supabase', %s)", (context.user_id,))
            row = await (await connection.execute(
                """INSERT INTO hunter_searches
                   (organization_id,requested_by,market,query,location,sources,result_limit)
                   VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (org, user, payload.market, payload.query.strip(), payload.location or None,
                 payload.sources, payload.result_limit),
            )).fetchone()
            await connection.execute(
                "INSERT INTO audit_events (organization_id,actor_user_id,action,resource_type,resource_id,correlation_id,metadata) VALUES (%s,%s,'hunter.search.requested','hunter_search',%s,%s,%s)",
                (org, user, row["id"], context.correlation_id, json.dumps({
                    "sources": payload.sources, "research_mode": payload.research_mode,
                    "objective": payload.objective if payload.research_mode == "focused" else "",
                    "website_filter": filters["website_filter"], "contact_filter": filters["contact_filter"],
                    **({"origin": origin} if origin else {}),
                })),
            )
            await self._attach_options(connection, org, row)
        return self._search(row, [])

    async def list(self, context: RequestContext) -> list[dict[str, Any]]:
        org = _uuid("organization", context.organization_id)
        async with self.database._transaction(context.organization_id) as connection:
            searches = await (await connection.execute(
                "SELECT * FROM hunter_searches WHERE organization_id=%s ORDER BY created_at DESC LIMIT 30", (org,)
            )).fetchall()
            results = await (await connection.execute(
                "SELECT * FROM hunter_results WHERE organization_id=%s AND search_id=ANY(%s) ORDER BY created_at,id",
                (org, [row["id"] for row in searches]),
            )).fetchall() if searches else []
            if searches:
                options = await (await connection.execute(
                    "SELECT resource_id,metadata FROM audit_events WHERE organization_id=%s AND action IN ('hunter.search.requested','hunter.search.finished') AND resource_id=ANY(%s) ORDER BY occurred_at",
                    (org, [row["id"] for row in searches]),
                )).fetchall()
                by_id: dict[UUID, dict[str, Any]] = {}
                for item in options:
                    by_id.setdefault(item["resource_id"], {}).update(item["metadata"])
                for row in searches:
                    row["search_options"] = by_id.get(row["id"], {})
        grouped: dict[UUID, list[dict[str, Any]]] = {}
        for result in results:
            grouped.setdefault(result["search_id"], []).append(self._result(result))
        return [self._search(row, grouped.get(row["id"], [])) for row in searches]

    async def clear(self, context: RequestContext) -> int:
        if context.role not in {"owner", "admin", "operator"}:
            raise ApiError(403, "insufficient_role", "Seu perfil não pode limpar pesquisas.")
        org, user = _uuid("organization", context.organization_id), _uuid("user", context.user_id)
        async with self.database._transaction(context.organization_id) as connection:
            await connection.execute("SELECT set_config('app.user_id', %s, true)", (str(user),))
            await connection.execute("SELECT kiara.ensure_current_user('supabase', %s)", (context.user_id,))
            running = await (await connection.execute(
                "SELECT count(*) count FROM hunter_searches WHERE organization_id=%s AND status='running'", (org,)
            )).fetchone()
            if running and running["count"]:
                raise ApiError(409, "hunter_search_running", "Aguarde a pesquisa em execução terminar antes de limpar o histórico.")
            deleted = await (await connection.execute(
                "DELETE FROM hunter_searches WHERE organization_id=%s RETURNING id", (org,)
            )).fetchall()
            await connection.execute(
                "INSERT INTO audit_events (organization_id,actor_user_id,action,resource_type,correlation_id,metadata) VALUES (%s,%s,'hunter.searches.cleared','hunter_search',%s,%s)",
                (org, user, context.correlation_id, json.dumps({"deleted_searches": len(deleted), "pipeline_preserved": True})),
            )
        return len(deleted)

    async def claim_confirmation(self, context: RequestContext, search_id: str) -> dict[str, Any]:
        if context.role not in {"owner", "admin", "operator"}:
            raise ApiError(403, "insufficient_role", "Seu perfil não pode confirmar pesquisas.")
        org, sid, user = (_uuid("organization", context.organization_id),
                          _uuid("hunter_search", search_id), _uuid("user", context.user_id))
        async with self.database._transaction(context.organization_id) as connection:
            await connection.execute("SELECT set_config('app.user_id', %s, true)", (str(user),))
            await connection.execute("SELECT kiara.ensure_current_user('supabase', %s)", (context.user_id,))
            row = await (await connection.execute(
                "SELECT * FROM hunter_searches WHERE organization_id=%s AND id=%s FOR UPDATE", (org, sid)
            )).fetchone()
            if not row:
                raise ApiError(404, "hunter_search_not_found", "Pesquisa não encontrada.")
            if row["status"] != "pending_confirmation":
                raise ApiError(409, "hunter_search_already_confirmed", "Esta pesquisa já foi confirmada.")
            row = await (await connection.execute(
                "UPDATE hunter_searches SET status='running',confirmed_by=%s,confirmed_at=now(),updated_at=now() WHERE organization_id=%s AND id=%s RETURNING *",
                (user, org, sid),
            )).fetchone()
            await self._attach_options(connection, org, row)
            await connection.execute(
                "INSERT INTO audit_events (organization_id,actor_user_id,action,resource_type,resource_id,correlation_id) VALUES (%s,%s,'hunter.search.confirmed','hunter_search',%s,%s)",
                (org, user, sid, context.correlation_id),
            )
            await connection.execute(
                """INSERT INTO jobs
                   (organization_id,kind,state,payload,idempotency_key,max_attempts)
                   VALUES (%s,'hunter.search','queued',%s,%s,12)
                   ON CONFLICT (organization_id,idempotency_key) DO NOTHING""",
                (org, json.dumps({"search_id": str(sid), "requested_by": context.user_id,
                                  "membership_id": context.membership_id,
                                  "role": context.role, "correlation_id": context.correlation_id}),
                 f"hunter.search:{sid}"),
            )
            await connection.execute(
                """INSERT INTO hunter_work_queue (organization_id,search_id)
                   VALUES (%s,%s) ON CONFLICT (organization_id,search_id)
                   DO UPDATE SET available_at=LEAST(hunter_work_queue.available_at,now()),
                     lease_owner=NULL,lease_expires_at=NULL,updated_at=now()""",
                (org, sid),
            )
        return self._search(row, [])

    async def get(self, context: RequestContext, search_id: str) -> dict[str, Any]:
        org, sid = _uuid("organization", context.organization_id), _uuid("hunter_search", search_id)
        async with self.database._transaction(context.organization_id) as connection:
            row = await (await connection.execute(
                "SELECT * FROM hunter_searches WHERE organization_id=%s AND id=%s", (org, sid)
            )).fetchone()
            if not row:
                raise ApiError(404, "hunter_search_not_found", "Pesquisa não encontrada.")
            await self._attach_options(connection, org, row)
            results = await (await connection.execute(
                "SELECT * FROM hunter_results WHERE organization_id=%s AND search_id=%s ORDER BY created_at,id",
                (org, sid),
            )).fetchall()
        return self._search(row, [self._result(item) for item in results])

    async def known_identities(self, context: RequestContext, search_id: str) -> set[str]:
        """Businesses this workspace found in earlier searches (last 365 days), as lead identities."""
        async with self.database._transaction(context.organization_id) as connection:
            cursor = await connection.execute(
                """SELECT public_data FROM hunter_results WHERE organization_id=%s AND search_id<>%s
                   AND created_at > now() - interval '365 days' ORDER BY created_at DESC LIMIT 5000""",
                (_uuid("organization", context.organization_id), _uuid("hunter_search", search_id)))
            rows = await cursor.fetchall()
        known: set[str] = set()
        for row in rows:
            data = row["public_data"] if isinstance(row, dict) else row[0]
            known |= lead_identities({"public_data": data if isinstance(data, dict) else {}})
        return known

    async def claim_work(self, context: RequestContext, search_id: str) -> dict[str, Any] | None:
        """Lease one tenant-scoped Hunter job; expired workers can be recovered safely."""
        org, sid = _uuid("organization", context.organization_id), _uuid("hunter_search", search_id)
        owner = f"{context.correlation_id}:{context.user_id}"[:200]
        async with self.database._transaction(context.organization_id) as connection:
            row = await (await connection.execute(
                """UPDATE jobs SET state='running',attempts=attempts+1,lease_owner=%s,
                          lease_expires_at=now() + interval '4 minutes',updated_at=now()
                   WHERE organization_id=%s AND kind='hunter.search'
                     AND payload->>'search_id'=%s AND attempts < max_attempts
                     AND ((state='queued' AND available_at<=now()) OR
                          (state='running' AND lease_expires_at<now()))
                   RETURNING id,attempts,max_attempts,payload""",
                (owner, org, str(sid)),
            )).fetchone()
        return row

    async def retry_work(self, context: RequestContext, search_id: str, error_code: str,
                         attempts: int, max_attempts: int) -> bool:
        org, sid = _uuid("organization", context.organization_id), _uuid("hunter_search", search_id)
        exhausted = attempts >= max_attempts
        delay = min(900, 15 * (2 ** max(0, attempts - 1)))
        async with self.database._transaction(context.organization_id) as connection:
            await connection.execute(
                """UPDATE jobs SET state=%s,available_at=now()+(%s * interval '1 second'),
                          lease_owner=NULL,lease_expires_at=NULL,last_error_code=%s,updated_at=now()
                   WHERE organization_id=%s AND kind='hunter.search' AND payload->>'search_id'=%s""",
                ("failed" if exhausted else "queued", delay, error_code, org, str(sid)),
            )
            if exhausted:
                await connection.execute(
                    "DELETE FROM hunter_work_queue WHERE organization_id=%s AND search_id=%s", (org, sid),
                )
            else:
                await connection.execute(
                    """UPDATE hunter_work_queue SET available_at=now()+(%s * interval '1 second'),
                         lease_owner=NULL,lease_expires_at=NULL,updated_at=now()
                       WHERE organization_id=%s AND search_id=%s""",
                    (delay, org, sid),
                )
        return exhausted

    async def complete_work(self, context: RequestContext, search_id: str) -> None:
        org, sid = _uuid("organization", context.organization_id), _uuid("hunter_search", search_id)
        async with self.database._transaction(context.organization_id) as connection:
            await connection.execute(
                """UPDATE jobs SET state='succeeded',lease_owner=NULL,lease_expires_at=NULL,
                          last_error_code=NULL,updated_at=now()
                   WHERE organization_id=%s AND kind='hunter.search' AND payload->>'search_id'=%s""",
                (org, str(sid)),
            )
            await connection.execute(
                "DELETE FROM hunter_work_queue WHERE organization_id=%s AND search_id=%s", (org, sid),
            )

    async def claim_next_global(self, worker_id: str) -> tuple[RequestContext, str] | None:
        """Claim identifiers globally, then recover the payload inside its tenant RLS context."""
        async with await self.database._connect(row_factory=dict_row) as connection, connection.transaction():
            row = await (await connection.execute(
                """WITH candidate AS (
                     SELECT organization_id,search_id FROM hunter_work_queue
                     WHERE available_at<=now() AND (lease_owner IS NULL OR lease_expires_at<now())
                     ORDER BY available_at,created_at FOR UPDATE SKIP LOCKED LIMIT 1
                   )
                   UPDATE hunter_work_queue queue SET lease_owner=%s,
                     lease_expires_at=now()+interval '4 minutes',updated_at=now()
                   FROM candidate WHERE queue.organization_id=candidate.organization_id
                     AND queue.search_id=candidate.search_id
                   RETURNING queue.organization_id,queue.search_id""",
                (worker_id[:200],),
            )).fetchone()
        if not row:
            return None
        organization_id, search_id = str(row["organization_id"]), str(row["search_id"])
        async with self.database._transaction(organization_id) as connection:
            job = await (await connection.execute(
                """SELECT payload FROM jobs WHERE organization_id=%s AND kind='hunter.search'
                   AND payload->>'search_id'=%s""",
                (_uuid("organization", organization_id), search_id),
            )).fetchone()
        if not job:
            return None
        payload = job["payload"]
        return RequestContext(
            user_id=str(payload["requested_by"]), organization_id=organization_id,
            membership_id=str(payload["membership_id"]), role=str(payload["role"]),
            correlation_id=str(payload.get("correlation_id") or worker_id),
        ), search_id

    async def finish(self, context: RequestContext, search_id: str, results: list[dict[str, Any]], error: str | None = None,
                     *, validation: dict[str, int] | None = None, warnings: list[str] | None = None) -> dict[str, Any]:
        org, sid = _uuid("organization", context.organization_id), _uuid("hunter_search", search_id)
        async with self.database._transaction(context.organization_id) as connection:
            outcome_warnings = list(warnings or [])
            rejected_results = 0
            for result in results:
                try:
                    async with connection.transaction():
                        await connection.execute(
                            """INSERT INTO hunter_results (organization_id,search_id,source,title,url,summary,public_data)
                               VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (organization_id,search_id,url) DO NOTHING""",
                            (org, sid, result["source"], result["title"][:500], result["url"][:3000],
                             result.get("summary"), json.dumps(result.get("public_data", {}))),
                        )
                except (psycopg.errors.CheckViolation, psycopg.DataError) as exc:
                    rejected_results += 1
                    constraint_name = getattr(getattr(exc, "diag", None), "constraint_name", None)
                    logger.exception(
                        "hunter.result_rejected request_id=%s search_id=%s source=%s error_class=%s constraint=%s",
                        context.correlation_id, search_id, result.get("source"), type(exc).__name__,
                        constraint_name,
                    )
            if rejected_results:
                outcome_warnings.append(
                    f"{rejected_results} resultado(s) incompatível(is) foram isolados sem interromper a pesquisa. "
                    "Os demais resultados foram preservados; contate o administrador com a referência da pesquisa."
                )
            row = await (await connection.execute(
                "UPDATE hunter_searches SET status=%s,error_code=%s,updated_at=now() WHERE organization_id=%s AND id=%s RETURNING *",
                ("failed" if error else "completed", error, org, sid),
            )).fetchone()
            await self._attach_options(connection, org, row)
            saved = await (await connection.execute(
                "SELECT * FROM hunter_results WHERE organization_id=%s AND search_id=%s ORDER BY created_at,id", (org, sid)
            )).fetchall()
            # Hunter discoveries remain isolated until the user explicitly clicks "Adicionar lead" on a result.
            # The weekly routine ("Leads novos") is the client's standing choice: its verified, complete leads go
            # into the CRM by themselves (user_selected=False keeps every evidence and consent check).
            summary = {"created": 0, "existing": 0, "skipped": 0}
            routine = (row.get("search_options") or {}).get("origin") == "routine" and not error
            if routine and saved:
                summary = await self._weekly_routine_crm(connection, org, row, saved)
            if routine:
                text = (f"{summary['created']} leads novos no seu CRM: {row['query']}" + (f" em {row['location']}" if row["location"] else "")
                        if summary["created"] else f"Nenhum lead novo esta semana para {row['query']}. Os achados ficam em Buscar.")
                await connection.execute(
                    """INSERT INTO action_requests(organization_id,source,node_id,kind,title,payload,status)
                       VALUES(%s,'kiara',%s,'notice',%s,%s,'pending')""",
                    (org, f"hunt:{sid}", "Leads novos da semana", json.dumps({"text": text, "search_id": str(sid)})))
            outcome = {"validation": validation or {}, "warnings": outcome_warnings, "sync_summary": summary}
            await connection.execute(
                "INSERT INTO audit_events (organization_id,actor_user_id,action,resource_type,resource_id,correlation_id,metadata) VALUES (%s,%s,'hunter.search.finished','hunter_search',%s,%s,%s)",
                (org, _uuid("user", context.user_id), sid, context.correlation_id, json.dumps(outcome)),
            )
            row["search_options"].update(outcome)
        if routine and summary["created"] and self.push is not None:
            try:
                await self.push.notify(context.organization_id, "Leads novos chegaram", text[:180], "/app", tag=f"hunt-{sid}")
            except Exception:  # noqa: BLE001 - the notice is already in the approval center
                logger.info("hunter.routine_push_failed")
        return self._search(row, [self._result(item) for item in saved])

    async def _weekly_routine_crm(self, connection: Any, org: UUID, row: dict[str, Any], saved: list[dict[str, Any]]) -> dict[str, int]:
        """Only for the "Leads novos toda semana" routine (the client's standing choice): verified, complete results
        go into the CRM, with every evidence and consent check (user_selected=False)."""
        summary = {"created": 0, "existing": 0, "skipped": 0}
        try:
            async with connection.transaction():
                found = self._search(row, [self._result(item) for item in saved])
                summary = await sync_hunter_results(connection, org, found, found["results"])
        except Exception:  # noqa: BLE001 - the results stay in Buscar; the person adds them by hand
            logger.warning("hunter.routine_crm_failed", exc_info=True)
        return summary

    @staticmethod
    async def _attach_options(connection: Any, org: UUID, row: dict[str, Any]) -> None:
        events = await (await connection.execute(
            "SELECT metadata FROM audit_events WHERE organization_id=%s AND resource_id=%s AND action IN ('hunter.search.requested','hunter.search.finished') ORDER BY occurred_at",
            (org, row["id"]),
        )).fetchall()
        row["search_options"] = {}
        for event in events:
            row["search_options"].update(event["metadata"])

    @staticmethod
    def _result(row: dict[str, Any]) -> dict[str, Any]:
        normalized = normalize_result(row)
        return {"id": str(row["id"]), "source": row["source"], "title": normalized["title"],
                "url": row["url"], "summary": normalized["summary"], "public_data": normalized["public_data"]}

    @staticmethod
    def _search(row: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any]:
        options = row.get("search_options") or {}
        payload = {"id": str(row["id"]), "market": row["market"], "query": row["query"],
                "research_mode": options.get("research_mode", "broad"),
                "objective": options.get("objective", ""),
                "website_filter": options.get("website_filter", "any"),
                "contact_filter": options.get("contact_filter", "any"),
                "validation": options.get("validation", {}), "warnings": options.get("warnings", []),
                "sync_summary": options.get("sync_summary", {}),
                "location": row["location"], "sources": row["sources"], "result_limit": row["result_limit"],
                "status": row["status"], "confirmed_at": _iso(row["confirmed_at"]),
                "created_at": _iso(row["created_at"]), "error_code": row["error_code"], "results": results}
        inferred = research_options(payload)
        payload["website_filter"] = inferred["website_filter"]
        payload["contact_filter"] = inferred["contact_filter"]
        # Revalidate stored results too: old searches must not bypass today's
        # minimum evidence and niche checks merely because they were saved.
        if row["status"] == "completed" and results:
            payload["results"], current_validation = filter_results(results, payload)
            if len(payload["results"]) != len(results):
                payload["validation"] = current_validation
                payload["warnings"] = [*payload["warnings"], "Pesquisa antiga: resultados sem evidência suficiente ou fora do perfil foram ocultados. Faça uma nova busca para atualizar os dados."]
        legacy = any(item.get("public_data", {}).get("verification_version") != 1 for item in payload["results"])
        if legacy and row["status"] == "completed":
            # Read-time compatibility only: do not delete historical records or
            # quietly import them into CRM as newly verified discoveries.
            if inferred["website_filter"] != "any" or inferred["contact_filter"] != "any":
                payload["results"], payload["validation"] = filter_results(results, payload)
            for item in payload["results"]:
                item["public_data"].update({"criterion_status": "not_verified", "verification_version": 0})
            payload["warnings"] = [*payload["warnings"],
                "Pesquisa antiga: resultados sem evidência para os filtros foram ocultados. Execute uma nova pesquisa para validar contatos e importar para o CRM."]
        return payload


def _post_json(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(3):
        request = UrlRequest(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with _PROVIDER_HTTP_SLOTS, build_opener().open(request, timeout=45) as response:
                return json.loads(response.read())
        except HTTPError as exc:
            last_error = exc
            if exc.code not in {408, 425, 429, 500, 502, 503, 504} or attempt == 2:
                raise
            retry_after = exc.headers.get("Retry-After", "") if exc.headers else ""
            delay = min(5.0, float(retry_after)) if retry_after.isdigit() else float(2 ** attempt)
            logger.warning("hunter.provider.retry", extra={"status_code": exc.code, "attempt": attempt + 1})
            time.sleep(delay)
        except (OSError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt == 2:
                raise
            logger.warning("hunter.provider.retry", extra={"error_class": type(exc).__name__, "attempt": attempt + 1})
            time.sleep(float(2 ** attempt))
    raise RuntimeError("provider_retry_exhausted") from last_error


async def exa_search(query: str, source: str, limit: int) -> list[dict[str, Any]]:
    key = os.getenv("EXA_API_KEY")
    if not key:
        raise RuntimeError("exa_not_configured")
    body: dict[str, Any] = {"query": query, "type": "auto", "numResults": limit,
                            "contents": {"highlights": {"maxCharacters": 700}}}
    if source in DOMAIN_BY_SOURCE:
        body["includeDomains"] = [DOMAIN_BY_SOURCE[source]]
    data = await asyncio.to_thread(_post_json, "https://api.exa.ai/search",
                                   {"Content-Type": "application/json", "x-api-key": key}, body)
    return [{"source": source, "title": item.get("title") or "Resultado público",
             "url": item.get("url") or "", "summary": " ".join(item.get("highlights") or [])[:1500]}
            for item in data.get("results", []) if item.get("url")]


def _read_serpapi(query: str) -> dict[str, Any]:
    key = os.getenv("SERPAPI_API_KEY", "").strip()
    endpoint = "https://serpapi.com/search.json?" + urlencode({
        "engine": "google", "q": query, "gl": "br", "hl": "pt-br", "google_domain": "google.com.br", "api_key": key,
    })
    with build_opener().open(UrlRequest(endpoint, headers={"Accept": "application/json"}), timeout=30) as response:
        body = response.read(3_000_001)
    if len(body) > 3_000_000:
        raise RuntimeError("serpapi_response_too_large")
    data = json.loads(body.decode("utf-8", errors="replace"))
    if not isinstance(data, dict) or data.get("error"):
        raise RuntimeError("serpapi_failed")  # out of searches, bad key: the other providers carry on
    return data


async def serpapi_search(query: str, source: str, limit: int) -> list[dict[str, Any]]:
    """Google results through SerpAPI: optional, used only when its key is registered (free plan)."""
    if not os.getenv("SERPAPI_API_KEY", "").strip():
        raise RuntimeError("serpapi_not_configured")
    if source not in {"instagram", "facebook"}:
        raise RuntimeError("serpapi_social_only")  # the free quota is short: spent where the snippet is a bio
    domain = DOMAIN_BY_SOURCE[source]
    if f"site:{domain}" not in query:
        query = f"site:{domain} {query}"
    data = await asyncio.to_thread(_read_serpapi, query)
    rows: list[dict[str, Any]] = []
    for item in data.get("organic_results") or []:
        url = safe_public_url(item.get("link")) if isinstance(item, dict) else None
        if not url:
            continue
        rows.append({"source": source, "title": clean_summary(item.get("title"), 500) or "Resultado público",
                     "url": url, "summary": clean_summary(item.get("snippet"), 700),
                     "public_data": {"provider": "serpapi_google"}})
    return rows[:limit]


async def firecrawl_search(query: str, source: str, limit: int) -> list[dict[str, Any]]:
    """Discover public pages through the already configured Firecrawl search API."""
    key = os.getenv("FIRECRAWL_API_KEY", "").strip()
    if not key:
        raise RuntimeError("firecrawl_not_configured")
    domain = DOMAIN_BY_SOURCE.get(source)
    scoped_query = f"site:{domain}/maps {query}" if source == "google_maps" else query
    body: dict[str, Any] = {
        "query": scoped_query,
        "limit": min(limit, HUNTER_MAX_RESULTS),
        "sources": ["web"],
        "country": "BR",
        "timeout": 30_000,
        "ignoreInvalidURLs": True,
    }
    if domain and source != "google_maps":
        body["includeDomains"] = [domain]
    response = await asyncio.to_thread(
        _post_json,
        "https://api.firecrawl.dev/v2/search",
        {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        body,
    )
    rows = (response.get("data") or {}).get("web") or []
    return [{
        "source": source,
        "title": item.get("title") or (item.get("metadata") or {}).get("title") or "Resultado público",
        "url": item.get("url") or (item.get("metadata") or {}).get("sourceURL") or "",
        "summary": item.get("description") or item.get("markdown") or "",
        "public_data": {"provider": "firecrawl_search"},
    } for item in rows if item.get("url") or (item.get("metadata") or {}).get("sourceURL")]


class _PublicIndexParser(HTMLParser):
    def __init__(self, source: str, limit: int) -> None:
        super().__init__(convert_charrefs=True)
        self.source, self.limit = source, limit
        self.rows: list[dict[str, Any]] = []
        self._href = ""
        self._title: list[str] = []
        self._in_result = False
        self._result_tag = ""
        self._snippet: list[str] | None = None
        self._skip_snippet = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = dict(attrs)
        classes = (fields.get("class") or "").split()
        if tag == "a" and "result__snippet" in classes:
            # The excerpt the engine shows under the result (for a profile: the start of its bio), kept
            # only when it points at the result just read: a skipped result's excerpt is never borrowed.
            href = "https:" + (fields.get("href") or "") if (fields.get("href") or "").startswith("//") else fields.get("href") or ""
            target = safe_public_url(unquote((parse_qs(urlsplit(href).query).get("uddg") or [""])[0]))
            matches = bool(self.rows and target) and canonical_public_identity(target) == canonical_public_identity(self.rows[-1]["url"])
            self._snippet = [] if matches else None
            self._skip_snippet = not matches
            return
        if tag == "a" and "result__a" in classes and len(self.rows) < self.limit or tag == "a" and (fields.get("href") or "").startswith(("https://", "http://")) and len(self.rows) < self.limit:
            self._href = fields.get("href") or ""
            self._title = []
            self._in_result = True
            self._result_tag = "a"
        elif tag == "a" and (fields.get("href") or "").startswith("/url?"):
            self._href = (fields.get("href") or "")[4:]
        elif tag == "h3" and self._href and len(self.rows) < self.limit:
            self._title = []
            self._in_result = True
            self._result_tag = "h3"

    def handle_data(self, data: str) -> None:
        if self._snippet is not None:
            self._snippet.append(data)
        elif self._in_result:
            self._title.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._skip_snippet:
            self._skip_snippet = False
            return
        if tag == "a" and self._snippet is not None:
            row = self.rows[-1]
            if not row["summary"]:
                row["summary"] = clean_summary(" ".join(self._snippet), 700)
            self._snippet = None
            return
        if tag != self._result_tag or not self._in_result:
            return
        self._in_result = False
        href = "https:" + self._href if self._href.startswith("//") else self._href
        parts = urlsplit(href)
        if (parts.hostname or "").endswith("duckduckgo.com"):
            href = unquote((parse_qs(parts.query).get("uddg") or [""])[0])
        elif not parts.scheme:
            href = unquote((parse_qs(href).get("q") or [""])[0])
        safe = safe_public_url(href)
        title = clean_summary(" ".join(self._title), 500)
        host = (urlsplit(safe).hostname or "").lower().removeprefix("www.") if safe else ""
        required_domain = DOMAIN_BY_SOURCE.get(self.source)
        source_matches = not required_domain or host == required_domain or host.endswith("." + required_domain)
        if self.source == "google_maps":
            source_matches = bool(safe) and source_matches and "/maps" in urlsplit(safe).path
        if safe and title and source_matches and all(row["url"] != safe for row in self.rows):
            self.rows.append({
                "source": self.source,
                "title": title,
                "url": safe,
                "summary": "",
                "public_data": {"provider": "public_web_index"},
            })


def _read_public_index_endpoint(endpoint: str, source: str, limit: int) -> list[dict[str, Any]]:
    request = UrlRequest(endpoint, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.7",
    })
    with build_opener().open(request, timeout=20) as response:
        if response.headers.get_content_type() != "text/html":
            raise RuntimeError("public_index_invalid_response")
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise RuntimeError("public_index_response_too_large")
    parser = _PublicIndexParser(source, min(limit, HUNTER_MAX_RESULTS))
    parser.feed(body.decode("utf-8", errors="replace"))
    return parser.rows


def _read_public_index(query: str, source: str, limit: int) -> list[dict[str, Any]]:
    scoped = query
    domain = DOMAIN_BY_SOURCE.get(source)
    if domain and f"site:{domain}" not in scoped:
        scoped = f"site:{domain} {scoped}"
    endpoints = [
        "https://search.brave.com/search?" + urlencode({"q": scoped, "source": "web"}),
        "https://html.duckduckgo.com/html/?" + urlencode({"q": scoped}),
    ]
    last_error: Exception | None = None
    for endpoint in endpoints:
        try:
            rows = _read_public_index_endpoint(endpoint, source, limit)
            if rows:
                return rows
        except (OSError, RuntimeError) as exc:
            last_error = exc
            logger.warning("hunter.public_index.endpoint_unavailable", extra={
                "host": urlsplit(endpoint).hostname, "error_class": type(exc).__name__,
            })
    if last_error:
        raise RuntimeError("public_index_unavailable") from last_error
    return []


async def indexed_search(query: str, source: str, limit: int) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_read_public_index, query, source, limit)


def _social_profile_url(value: Any, source: str) -> str | None:
    url = safe_public_url(value)
    if not url:
        return None
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    segments = parts.path.strip("/").split("/")
    first = segments[0].lower()
    if source == "instagram":
        valid = (host == "instagram.com" and len(segments) == 1
                 and _INSTAGRAM_HANDLE.fullmatch(segments[0]) and first not in _INSTAGRAM_RESERVED)
    else:
        valid = host in {"facebook.com", "fb.com"} and (
            len(segments) == 1 and _FACEBOOK_HANDLE.fullmatch(segments[0]) and first not in _FACEBOOK_RESERVED
            or first == "profile.php" and len(segments) == 1 and (parse_qs(parts.query).get("id") or [""])[0].isdigit()
            or first in {"people", "pages"} and len(segments) in {2, 3}
            and bool(segments[1]) and (len(segments) == 2 or segments[-1].isdigit())
        )
    return url if valid else None


async def website_social_search(query: str, source: str, limit: int) -> list[dict[str, Any]]:
    """Discover explicit profile links on public sites; never guess usernames."""
    websites = await exa_search(query, "web", min(limit, 6))
    slots = asyncio.Semaphore(3)

    async def links_from(row: dict[str, Any]) -> list[dict[str, Any]]:
        url = safe_public_url(row.get("url"))
        if not url or (urlsplit(url).hostname or "").endswith(("instagram.com", "facebook.com")):
            return []
        async with slots:
            try:
                text, links, _ = await asyncio.to_thread(_fetch_public_page, url)
            except (OSError, ValueError, RuntimeError):
                return []
        profiles = list(dict.fromkeys(profile for link in links if (profile := _social_profile_url(link, source))))
        # One profile on the page: it is the business's own site, whose phone, WhatsApp, e-mail and address
        # belong to that profile. Several: a guide or directory, whose contacts and title belong to nobody listed.
        own_site = len(profiles) == 1
        contacts = {key: value for key, value in extract_contacts(text, links).items()
                    if key in {"phone", "whatsapp_url", "email"} and value} if own_site else {}
        return [{"source": source,
                 "title": (row.get("title") or "Perfil público") if own_site else "@" + urlsplit(profile).path.strip("/").split("/")[0],
                 "url": profile, "summary": "", "public_data": {
                     "provider": "website_profile_link", "discovery_url": url,
                     **({"website_url": url, "site_owned_profile": True, **contacts} if own_site else {}),
                 }} for profile in profiles]

    batches = await asyncio.gather(*(links_from(row) for row in websites))
    seen: set[str] = set()
    result = []
    for row in (item for batch in batches for item in batch):
        identity = canonical_public_identity(row["url"])
        if identity not in seen:
            seen.add(identity)
            result.append(row)
    return result[:limit]


async def public_search(query: str, source: str, limit: int) -> list[dict[str, Any]]:
    """Ask every discovery provider at once and interleave their answers.

    Exa, Firecrawl, the credential-free public index and (for social sources) profile links found
    on business websites each see a different slice of the web. Running them together and
    alternating their results gives a wider, more varied pool than stopping at the first answer.
    Providers without credentials fail fast and are simply skipped.
    """
    original_query = query
    if source == "instagram":
        query = f"site:instagram.com/ {query} Instagram perfil bio"
    elif source == "facebook":
        query = f"site:facebook.com/ {query} Facebook pagina perfil contato"

    def profiles(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [row for row in rows if _social_profile_url(row.get("url"), source)] if source in {"instagram", "facebook"} else rows

    tools: dict[str, Any] = {"exa": exa_search, "firecrawl": firecrawl_search, "index": indexed_search, "serpapi": serpapi_search}
    skipped = _SKIP_TOOLS.get()  # paid tools that, for this niche, keep finding only what the free ones already find
    providers: dict[str, Any] = {name: tool(query, source, limit) for name, tool in tools.items() if (source, name) not in skipped}
    if source in {"instagram", "facebook"}:
        providers["website_links"] = website_social_search(original_query, source, limit)
    names = list(providers)
    asked = _TOOLS_ASKED.get()
    outcomes = await asyncio.gather(*providers.values(), return_exceptions=True)
    batches: list[list[dict[str, Any]]] = []
    for name, outcome in zip(names, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            logger.info("hunter.discovery.provider_skipped", extra={"source": source, "provider": name, "error_class": type(outcome).__name__})
            continue
        rows = profiles(outcome)
        for row in rows:
            row.setdefault("discovered_by", name)
            row["found_by"] = [name]
        if asked is not None:
            asked.add((source, name))
        batches.append(rows)
        logger.info("hunter.discovery.provider_completed", extra={"source": source, "provider": name, "candidate_count": len(rows)})
    if not batches:
        raise RuntimeError("public_index_unavailable")
    return interleave_unique(batches, limit)


def interleave_unique(batches: list[list[dict[str, Any]]], limit: int) -> list[dict[str, Any]]:
    """Round-robin across providers, skipping URLs another provider already returned."""
    merged: list[dict[str, Any]] = []
    seen: dict[str, dict[str, Any]] = {}
    for position in range(max((len(batch) for batch in batches), default=0)):
        for batch in batches:
            if position >= len(batch):
                continue
            row = batch[position]
            url = safe_public_url(row.get("url"))
            identity = canonical_public_identity(url) if url else f"invalid:{row.get('url')}:{row.get('title')}"
            if identity in seen:
                _also_found_by(seen[identity], row)
                continue
            if len(merged) >= limit:
                continue  # past the limit only the "also found by" marks are still collected
            seen[identity] = row
            merged.append(row)
    return merged


def _also_found_by(kept: dict[str, Any], duplicate: dict[str, Any]) -> None:
    """Remember every tool that found the same profile: what only one tool finds is what that tool is worth."""
    tools = [*(kept.get("found_by") or []), *(duplicate.get("found_by") or [])]
    if tools:
        kept["found_by"] = list(dict.fromkeys(tools))
    if not kept.get("summary") and duplicate.get("summary"):
        kept["summary"] = duplicate["summary"]


async def multi_public_search(queries: list[str], source: str, limit: int) -> list[dict[str, Any]]:
    """Search a few auditable variants and merge them without duplicate URLs."""
    unique_queries = list(dict.fromkeys(query.strip() for query in queries if query.strip()))[:3]
    batches = await asyncio.gather(
        *(public_search(query, source, limit) for query in unique_queries), return_exceptions=True,
    )
    merged: list[dict[str, Any]] = []
    seen: dict[str, dict[str, Any]] = {}
    errors: list[BaseException] = []
    for batch in batches:
        if isinstance(batch, BaseException):
            errors.append(batch)
            continue
        for row in batch:
            url = safe_public_url(row.get("url"))
            if url:
                identity = canonical_public_identity(url)
            else:
                identity = f"invalid:{row.get('url')}:{row.get('title')}"
            if identity in seen:
                _also_found_by(seen[identity], row)
                continue
            if len(merged) >= limit:
                continue
            seen[identity] = row
            merged.append(row)
    if not merged and errors:
        raise RuntimeError(str(errors[0])) from errors[0]
    return merged


class _InstagramBioParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.bio = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        fields = dict(attrs)
        if fields.get("property") in {"og:description", "twitter:description"} or fields.get("name") == "description":
            self.bio = self.bio or (fields.get("content") or "")


def _read_social_description(url: str, source: str) -> str:
    _assert_public_destination(url)
    request = UrlRequest(url, headers={"User-Agent": "KiaraResearchBot/1.0", "Accept": "text/html",
                                       "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.7"})
    with build_opener(_SafeRedirectHandler()).open(request, timeout=8) as response:
        # Login redirects are not profile evidence, even when they return 200.
        if canonical_public_identity(_social_profile_url(response.geturl(), source)) != canonical_public_identity(url):
            return ""
        if response.headers.get_content_type() != "text/html":
            raise ValueError("unsupported_content")
        payload = response.read(500_001)
        if len(payload) > 500_000:
            raise ValueError("page_too_large")
    parser = _InstagramBioParser()
    parser.feed(payload.decode("utf-8", errors="replace"))
    return _validated_social_description(parser.bio)


def _validated_social_description(value: Any) -> str:
    description = clean_summary(value, 500)
    generic = folded(description)
    if any(text in generic for text in (
        "log in to", "login to", "sign up for", "create an account", "entre no instagram",
        "entre no facebook", "faca login", "crie uma conta", "inicia sessao", "iniciar sesion",
        "see instagram photos and videos", "connect with friends", "conecte-se com amigos",
    )):
        return ""
    return description


def _read_public_instagram_bio(url: str) -> str:
    return _read_social_description(url, "instagram")


def _firecrawl_social_description(url: str, source: str) -> str:
    key = os.getenv("FIRECRAWL_API_KEY", "").strip()
    if not key or not _social_profile_url(url, source):
        return ""
    _assert_public_destination(url)
    response = _post_json("https://api.firecrawl.dev/v2/scrape", {
        "Content-Type": "application/json", "Authorization": f"Bearer {key}",
    }, {"url": url, "formats": ["rawHtml"], "onlyMainContent": False,
        "timeout": 15000, "maxAge": 0, "proxy": "basic"})
    data = response.get("data") or {}
    metadata = data.get("metadata") or {}
    # Require successful, same-profile page evidence, not search snippets,
    # summaries generated by an LLM, or a login page returned with HTTP 200.
    final_url = metadata.get("url") or metadata.get("sourceURL")
    if (response.get("success") is not True or metadata.get("statusCode") != 200
            or canonical_public_identity(_social_profile_url(final_url, source)) != canonical_public_identity(url)):
        return ""
    parser = _InstagramBioParser()
    raw = data.get("rawHtml")
    if isinstance(raw, str):
        parser.feed(raw[:500000])
    return _validated_social_description(parser.bio or metadata.get("ogDescription") or metadata.get("description"))


async def _inspect_social_description(url: str, source: str, reader: Any, use_fallback: bool) -> str:
    try:
        description = await asyncio.to_thread(reader, url)
    except (OSError, ValueError, TypeError, UnicodeError):
        description = ""
    if description or not use_fallback or not os.getenv("FIRECRAWL_API_KEY", "").strip():
        return description
    try:
        return await asyncio.wait_for(asyncio.to_thread(_firecrawl_social_description, url, source), timeout=20)
    except (OSError, ValueError, TypeError, RuntimeError, TimeoutError):
        return ""




def apply_instagram_profile(row: dict[str, Any], found: dict[str, Any]) -> None:
    """Official profile facts (Business Discovery) onto a lead: bio, site, contacts and activity."""
    from .instagram_discovery import profile_facts

    data = row.setdefault("public_data", {})
    facts = profile_facts(found)
    link = facts.pop("bio_link", None)
    bio = facts["profile_bio"]
    evidence = ". ".join(part for part in (facts["display_name"], bio) if part)
    data.update(facts)
    data.update({"profile_bio": evidence[:1200], "bio_status": "verified_public_profile",
                 "provider": "instagram_business_discovery", "official_profile": True})
    contacts = extract_contacts(bio, [link] if link else [])
    if not contacts.get("phone"):
        match = BIO_MOBILE.search(bio)
        contacts["phone"] = phone_number(match.group()) if match else None
    contacts.pop("instagram_url", None)
    merge_public_contacts(data, contacts)
    safe_link = safe_public_url(link) if link else None
    if safe_link and not whatsapp_link(safe_link) and not data.get("website_url"):
        host = (urlsplit(safe_link).hostname or "").lower().removeprefix("www.")
        if host not in {"instagram.com", "facebook.com", "fb.com"}:
            data["website_url"] = safe_link  # read later like any site: link pages (Linktree) carry WhatsApp
    if facts["display_name"]:
        row["title"] = facts["display_name"]
    row["summary"] = clean_summary(bio) or row.get("summary")
    reasons = list(data.get("profile_signals") or [])
    if facts["followers_count"]:
        reasons.append(f"{facts['followers_count']:,} seguidores".replace(",", "."))
    days = facts.get("days_since_post")
    if days is not None:
        reasons.append("Postou nesta semana" if days <= 7 else "Postou neste mês" if days <= 31 else f"Sem posts há {days} dias")
    data["profile_signals"] = reasons


async def inspect_instagram_bios(rows: list[dict[str, Any]], lookup: Any = None) -> None:
    """Verify profile bios: through the official Business Discovery API when the workspace connected its
    Instagram, otherwise where Instagram serves the public page without login."""
    slots = asyncio.Semaphore(4)

    async def inspect(row: dict[str, Any], index: int) -> None:
        url = safe_public_url(row.get("url"))
        parts = urlsplit(url) if url else None
        host = (parts.hostname or "").lower().removeprefix("www.") if parts else ""
        path = parts.path.strip("/") if parts else ""
        if host != "instagram.com" or not _INSTAGRAM_HANDLE.fullmatch(path) or path.lower() in _INSTAGRAM_RESERVED:
            return
        data = row.setdefault("public_data", {})
        data["profile_handle"] = path
        if lookup is not None:
            async with slots:
                try:
                    found = await asyncio.wait_for(lookup(path), timeout=20)
                except Exception as exc:  # noqa: BLE001 - the public reading below still runs
                    logger.info("hunter.instagram_discovery.lookup_failed", extra={"error_class": type(exc).__name__})
                    found = None
            if found:
                apply_instagram_profile(row, found)
                return
        async with slots:
            bio = await _inspect_social_description(url, "instagram", _read_public_instagram_bio, index < 8)
        data["bio_status"] = "verified_public_profile" if bio else "indexed_excerpt_only"
        if bio:
            data["profile_bio"] = bio
            row["summary"] = bio

    await asyncio.gather(*(inspect(row, index) for index, row in enumerate(rows[:30])))


class _FacebookAboutParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.about = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        fields = dict(attrs)
        if fields.get("property") in {"og:description", "twitter:description"} or fields.get("name") == "description":
            self.about = self.about or (fields.get("content") or "")


def _read_public_facebook_about(url: str) -> str:
    return _read_social_description(url, "facebook")


async def inspect_facebook_pages(rows: list[dict[str, Any]]) -> None:
    """Verify public page descriptions where Facebook serves them without login."""
    slots = asyncio.Semaphore(4)

    async def inspect(row: dict[str, Any], index: int) -> None:
        url = safe_public_url(row.get("url"))
        parts = urlsplit(url) if url else None
        host = (parts.hostname or "").lower().removeprefix("www.") if parts else ""
        path = parts.path.strip("/") if parts else ""
        segments = path.split("/") if path else []
        if host not in {"facebook.com", "fb.com"}:
            return
        if not segments:
            return
        first = segments[0].lower()
        if first == "profile.php" and len(segments) == 1:
            handle = (parse_qs(parts.query).get("id") or [""])[0]
            if not handle.isdigit():
                return
        elif len(segments) == 1 and _FACEBOOK_HANDLE.fullmatch(segments[0]) and first not in _FACEBOOK_RESERVED:
            handle = segments[0]
        elif first in {"people", "pages"} and len(segments) in {2, 3} and (len(segments) == 2 or segments[-1].isdigit()):
            handle = segments[-1] if segments[-1].isdigit() else segments[1]
        else:
            return
        data = row.setdefault("public_data", {})
        data["profile_handle"] = handle
        async with slots:
            about = await _inspect_social_description(url, "facebook", _read_public_facebook_about, index < 8)
        data["page_status"] = "verified_public_page" if about else "indexed_excerpt_only"
        data["bio_status"] = "verified_public_profile" if about else "indexed_excerpt_only"
        if about:
            data["profile_bio"] = about
            row["summary"] = about

    await asyncio.gather(*(inspect(row, index) for index, row in enumerate(rows[:30])))


def _remember_people(data: dict[str, Any], text: str) -> None:
    """CNPJ and named people (owner, partner, professional) printed on the business's own pages."""
    if not data.get("cnpj"):
        found = find_cnpjs(text)
        if found:
            data["cnpj"] = found[0]
    people = people_from_text(text)
    if people:
        known = {person["name"].lower() for person in data.get("site_people") or []}
        data["site_people"] = [*(data.get("site_people") or []), *(p for p in people if p["name"].lower() not in known)][:5]


COMPANY_LOOKUPS_PER_SEARCH = 30
COMPANY_LOOKUP_SECONDS = 25


async def identify_decision_makers(results: list[dict[str, Any]], lookup=fetch_company) -> int:
    """Public registry (CNPJ from the lead's own site) + named people -> who to talk to. Returns how many found."""
    slots = asyncio.Semaphore(4)

    async def company(item: dict[str, Any]) -> None:
        data = item["public_data"]
        async with slots:
            try:
                data["company"] = await asyncio.to_thread(lookup, data["cnpj"])
            except (CompanyLookupError, OSError, ValueError, TypeError):
                pass

    pending = [item for item in results if item.get("public_data", {}).get("cnpj") and not item["public_data"].get("company")]
    if pending:
        tasks = [asyncio.create_task(company(item)) for item in pending[:COMPANY_LOOKUPS_PER_SEARCH]]
        _, late = await asyncio.wait(tasks, timeout=COMPANY_LOOKUP_SECONDS)
        for task in late:
            task.cancel()
        await asyncio.gather(*late, return_exceptions=True)
    found = 0
    for item in results:
        data = item.setdefault("public_data", {})
        person = decision_maker(data.get("company"), data.pop("site_people", None), item.get("title"))
        if person:
            data["decision_maker"] = person
            found += 1
    return found


def _needs_more_contact(item: dict[str, Any]) -> bool:
    data = item.get("public_data", {})
    return (data.get("enrichment") != "completed"
            or not (data.get("phone") or data.get("whatsapp_url"))
            or item.get("source") == "web" and data.get("address_evidence") != "verified_public_page")


async def enrich_results(results: list[dict[str, Any]]) -> None:
    """Enrich in layers: each stage only works on leads the previous one left incomplete.

    1. Kiara's own collector (Scrapling parser + Chrome-impersonating fetch), free, for everyone;
    2. Firecrawl scrape, when configured, for pages that blocked or hid the contacts;
    3. Obscura (real browser over CDP), when configured, for JavaScript-only pages;
    4. ScrapeGraphAI hints, when configured (never treated as verified facts).
    """
    await native_enrich_results(results)
    key = os.getenv("FIRECRAWL_API_KEY", "").strip()
    pending = [item for item in results if _needs_more_contact(item)]
    if key and pending:
        await _firecrawl_enrich(pending[:20], key)
        pending = [item for item in pending if _needs_more_contact(item)]
    if pending:
        try:
            await asyncio.wait_for(obscura_enrich_results(pending), timeout=8)
        except Exception as exc:  # noqa: BLE001 — optional renderers must not discard native facts
            logger.warning("hunter.obscura.enrichment_unavailable", extra={"error_class": type(exc).__name__})
    await _optional_semantic_enrichment(results)


async def _firecrawl_enrich(results: list[dict[str, Any]], key: str) -> None:
    candidates = []
    for item in results:
        data = item.setdefault("public_data", {})
        target = safe_public_url(data.get("website_url")) or (safe_public_url(item.get("url")) if item.get("source") == "web" else None)
        if target:
            data["enrichment_url"] = target
            candidates.append(item)

    async def enrich(item: dict[str, Any]) -> None:
        try:
            response = await asyncio.to_thread(
                _post_json, "https://api.firecrawl.dev/v2/scrape",
                {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                {"url": item["public_data"]["enrichment_url"], "formats": ["markdown", "links"], "onlyMainContent": True,
                 "timeout": 20000},
            )
            content = (response.get("data") or {}).get("markdown")
            if response.get("success") and isinstance(content, str) and content.strip():
                links = (response.get("data") or {}).get("links") or []
                contacts = extract_contacts(content[:40000], links)
                merge_public_contacts(item.setdefault("public_data", {}), contacts)
                _remember_people(item["public_data"], content[:40000])
                if item.get("source") == "web":
                    item["public_data"].update(extract_public_address(content[:40000], item["public_data"]["enrichment_url"]))
                quality, signals = website_opportunity(item["public_data"]["enrichment_url"], content, links)
                item.setdefault("public_data", {}).update({
                    "enrichment": "completed", "provider": "firecrawl",
                    "website_quality_score": quality, "website_quality_signals": signals,
                })
                item["summary"] = clean_summary(content)
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
            logger.info("hunter.firecrawl.scrape_unavailable", extra={"url_host": urlsplit(item["public_data"]["enrichment_url"]).hostname})

    await asyncio.gather(*(enrich(item) for item in candidates))


async def _optional_semantic_enrichment(results: list[dict[str, Any]]) -> None:
    try:
        await asyncio.wait_for(semantic_enrich_results(results), timeout=4)
    except Exception as exc:  # noqa: BLE001 — hints are optional; inspected contact facts are retained
        logger.warning("hunter.scrapegraph.unavailable", extra={"error_class": type(exc).__name__})


class _PublicHtmlParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.text: list[str] = []
        self.links: list[str] = []
        self._ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored += 1
        protected = dict(attrs).get("data-cfemail")
        if protected:
            self.links.extend(protected_emails([protected]))
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(urljoin(self.base_url, href))

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._ignored:
            self._ignored -= 1

    def handle_data(self, data: str) -> None:
        if not self._ignored and data.strip():
            self.text.append(data.strip())


def _assert_public_destination(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("unsafe_url")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    for item in socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM):
        address = ipaddress.ip_address(item[4][0])
        if not address.is_global:
            raise ValueError("unsafe_destination")


class _SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        _assert_public_destination(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_public_page(url: str) -> tuple[str, list[str], str]:
    started = time.monotonic()
    text, links, provider = _fetch_public_page_once(url)
    return text, links + slow_marker(time.monotonic() - started), provider


def _fetch_public_page_once(url: str) -> tuple[str, list[str], str]:
    _assert_public_destination(url)
    try:
        text, links, final_url = fetch_public_with_scrapling(url)
        _assert_public_destination(final_url)
        return text, links, "scrapling_http"
    except (ImportError, ModuleNotFoundError, OSError, ValueError, TypeError, AttributeError, UnicodeError) as exc:
        logger.info("hunter.scrapling.fetch_fallback %s", _safe_error(exc), extra={
            "url_host": urlsplit(url).hostname, "error_class": type(exc).__name__,
        })
    request = UrlRequest(url, headers={
        "User-Agent": "KiaraResearchBot/1.0 (+public-contact-research)",
        "Accept": "text/html,application/xhtml+xml;q=0.9",
    })
    with build_opener(_SafeRedirectHandler()).open(request, timeout=12) as response:
        content_type = response.headers.get_content_type()
        if content_type not in {"text/html", "application/xhtml+xml"}:
            raise ValueError("unsupported_content")
        payload = response.read(2_000_001)
        if len(payload) > 2_000_000:
            raise ValueError("page_too_large")
        charset = response.headers.get_content_charset() or "utf-8"
        page_url = response.geturl()
    html = payload.decode(charset, errors="replace")
    try:
        text, links = parse_with_scrapling(html, page_url)
        return text, links, "kiara_native"
    except (ImportError, ValueError, TypeError):
        parser = _PublicHtmlParser(page_url)
        parser.feed(html)
        return " ".join(parser.text)[:40000], parser.links[:500] + site_markers(html), "python_html_parser"


NATIVE_ENRICH_MAX_SITES = 24  # was 12: a search for 15 leads read barely half of their sites (measured 2026-12-07)
NATIVE_ENRICH_CONCURRENCY = 6


async def native_enrich_results(results: list[dict[str, Any]]) -> None:
    """Zero-config, bounded HTML enrichment that runs inside the Kiara API."""
    candidates: list[dict[str, Any]] = []
    # Businesses already confirmed on Maps first: their site is where e-mail, WhatsApp and the owner's name are.
    ordered = sorted(results, key=lambda item: item.get("public_data", {}).get("detail_inspected") is not True)
    for item in ordered:
        data = item.setdefault("public_data", {})
        if data.get("enrichment") == "completed" and (
            item.get("source") != "web" or data.get("address_evidence") == "verified_public_page"
        ):
            continue
        target = safe_public_url(data.get("website_url")) or (safe_public_url(item.get("url")) if item.get("source") == "web" else None)
        host = (urlsplit(target).hostname or "").lower().removeprefix("www.") if target else ""
        is_meta = host in {"instagram.com", "facebook.com", "fb.com"} or host.endswith((".instagram.com", ".facebook.com"))
        if target and not is_meta and len(candidates) < NATIVE_ENRICH_MAX_SITES:
            data["enrichment_url"] = target
            candidates.append(item)
    slots = asyncio.Semaphore(NATIVE_ENRICH_CONCURRENCY)

    async def enrich(item: dict[str, Any]) -> None:
        async with slots:
            try:
                target = item["public_data"]["enrichment_url"]
                content, links, provider = await asyncio.to_thread(_fetch_public_page, target)
                if not content.strip():
                    return
                target_host = (urlsplit(target).hostname or "").lower().removeprefix("www.")
                relevant = re.compile(
                    r"/(?:contato|contact|fale-conosco|sobre|about|equipe|team|unidades?|locations?|servicos?|services?)(?:/|$)",
                    re.IGNORECASE,
                )
                internal_pages: list[str] = []
                for link in links:
                    safe = safe_public_url(link)
                    parts = urlsplit(safe) if safe else None
                    host = (parts.hostname or "").lower().removeprefix("www.") if parts else ""
                    if (safe and host == target_host and relevant.search(parts.path)
                            and safe.rstrip("/") != target.rstrip("/") and safe not in internal_pages):
                        internal_pages.append(safe)
                    if len(internal_pages) >= 3:
                        break
                page_count = 1
                combined_content = content[:40000]
                address = extract_public_address(content[:40000], target)
                combined_links = list(links[:500])
                for page_url in internal_pages:
                    try:
                        child_content, child_links, _ = await asyncio.to_thread(_fetch_public_page, page_url)
                    except (OSError, ValueError, TypeError, AttributeError, UnicodeError):
                        continue
                    page_count += 1
                    address = address or extract_public_address(child_content[:30000], page_url)
                    combined_content = (combined_content + "\n" + child_content[:30000])[:100000]
                    combined_links.extend(link for link in child_links[:300] if not is_page_audit_marker(link))  # audit = home page
                contacts = extract_contacts(combined_content, combined_links)
                merge_public_contacts(item["public_data"], contacts)
                _remember_people(item["public_data"], combined_content)
                # The site of an official Instagram profile also proves where the business is.
                if (item.get("source") == "web" or item["public_data"].get("official_profile") is True
                        or item["public_data"].get("site_owned_profile") is True):
                    item["public_data"].update(address)
                quality, signals = website_opportunity(target, combined_content, combined_links)
                item["public_data"].update({
                    "enrichment": "completed", "provider": provider,
                    "website_quality_score": quality, "website_quality_signals": signals,
                    "buying_signals": buying_signals(combined_links),
                    "pages_inspected": page_count,
                })
                item["summary"] = clean_summary(combined_content)
            except (OSError, ValueError, TypeError, AttributeError, UnicodeError):
                item["public_data"].setdefault("enrichment", "unavailable")

    await asyncio.gather(*(enrich(item) for item in candidates))


async def semantic_enrich_results(results: list[dict[str, Any]]) -> None:
    """Add unverified business context through the open-source ScrapeGraphAI graph."""
    if not os.getenv("KIARA_SCRAPEGRAPH_MODEL", "").strip():
        return
    prompt = (
        "Resuma em JSON o ramo de atividade e serviços descritos nesta página pública. "
        "Não invente telefone, WhatsApp, e-mail, identidade, ausência de site ou filtros comerciais."
    )
    for item in results[:3]:
        data = item.get("public_data") or {}
        target = safe_public_url(data.get("enrichment_url"))
        if data.get("enrichment") != "completed" or not target:
            continue
        try:
            _assert_public_destination(target)
            hint = await asyncio.wait_for(
                asyncio.to_thread(analyze_with_scrapegraph, target, prompt), timeout=20,
            )
            item.setdefault("public_data", {})["semantic_hint"] = {
                "provider": "scrapegraphai", "verified": False, "data": hint,
            }
        except (ImportError, OSError, ValueError, TypeError, RuntimeError, TimeoutError):
            logger.warning("hunter.scrapegraph.unavailable", extra={"url_host": urlsplit(target).hostname})


def _obscura_connection() -> tuple[str, dict[str, str]] | None:
    """Return a server-side Obscura CDP connection without leaking its secret."""
    endpoint = os.getenv("OBSCURA_CDP_URL", "").strip()
    if not endpoint:
        # Kiara's own Chromium on the always-on Debian server (kiara-maps-browser), behind the gateway:
        # free and without a minute limit. KIARA_MAPS_BROWSER=off turns it off.
        from .server_gateway import gateway_configuration
        base, token = gateway_configuration()
        if not base or os.getenv("KIARA_MAPS_BROWSER", "").strip().lower() == "off":
            return None
        return "wss://" + base.split("://", 1)[1] + "/cdp", {"Authorization": f"Bearer {token}"}
    parsed = urlsplit(endpoint)
    if parsed.scheme not in {"https", "wss", "http", "ws"} or not parsed.hostname or parsed.username or parsed.password:
        logger.warning("hunter.obscura.invalid_endpoint")
        return None
    headers: dict[str, str] = {}
    token = os.getenv("OBSCURA_AUTH_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return endpoint, headers


@browser_task
async def obscura_enrich_results(results: list[dict[str, Any]]) -> None:
    """Render dynamic public pages through Obscura and extract observable facts."""
    connection = _obscura_connection()
    if not connection:
        return
    from playwright.async_api import Error as PlaywrightError
    from playwright.async_api import async_playwright

    candidates: list[dict[str, Any]] = []
    for item in results:
        data = item.setdefault("public_data", {})
        target = safe_public_url(data.get("website_url")) or (safe_public_url(item.get("url")) if item.get("source") == "web" else None)
        if target and len(candidates) < 20:
            data["enrichment_url"] = target
            candidates.append(item)
    if not candidates:
        return

    endpoint, headers = connection
    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect_over_cdp(endpoint, headers=headers, timeout=10_000)
        context = await browser.new_context()
        slots = asyncio.Semaphore(4)

        async def enrich(item: dict[str, Any]) -> None:
            async with slots:
                page = await context.new_page()
                try:
                    await page.goto(item["public_data"]["enrichment_url"], wait_until="domcontentloaded", timeout=15_000)
                    await page.wait_for_timeout(500)
                    snapshot = await page.evaluate("""() => ({
                        text: (document.body?.innerText || '').slice(0, 40000),
                        links: Array.from(document.querySelectorAll('a[href]'), a => a.href).slice(0, 500)
                    })""")
                    content = snapshot.get("text", "") if isinstance(snapshot, dict) else ""
                    links = snapshot.get("links", []) if isinstance(snapshot, dict) else []
                    if content.strip():
                        contacts = extract_contacts(content, links)
                        merge_public_contacts(item["public_data"], contacts)
                        if item.get("source") == "web":
                            item["public_data"].update(extract_public_address(content, page.url))
                        quality, signals = website_opportunity(item["public_data"]["enrichment_url"], content, links)
                        item["public_data"].update({
                            "enrichment": "completed", "provider": "obscura",
                            "website_quality_score": quality, "website_quality_signals": signals,
                        })
                        item["summary"] = clean_summary(content)
                    else:
                        item["public_data"]["enrichment"] = "unavailable"
                except (PlaywrightError, TimeoutError, ValueError, TypeError, AttributeError):
                    item["public_data"]["enrichment"] = "unavailable"
                finally:
                    await page.close()

        try:
            await asyncio.gather(*(enrich(item) for item in candidates))
        finally:
            await context.close()
            await browser.close()


async def google_places_search(query: str, limit: int) -> list[dict[str, Any]]:
    """Use Places Text Search when the server administrator configured it."""
    key = os.getenv("GOOGLE_PLACES_API_KEY", "").strip()
    if not key:
        raise RuntimeError("google_places_not_configured")
    field_mask = (
        "places.id,places.displayName,places.formattedAddress,places.nationalPhoneNumber,"
        "places.internationalPhoneNumber,places.websiteUri,places.googleMapsUri,places.primaryType,"
        "places.types,places.rating,places.userRatingCount,places.businessStatus,nextPageToken"
    )
    rows: list[dict[str, Any]] = []
    page_token: str | None = None
    while len(rows) < min(limit, HUNTER_MAX_RESULTS):
        body: dict[str, Any] = {
            "textQuery": query, "languageCode": "pt-BR", "regionCode": "BR",
            "pageSize": min(20, limit - len(rows)),
        }
        if page_token:
            body["pageToken"] = page_token
        response = await asyncio.to_thread(
            _post_json, "https://places.googleapis.com/v1/places:searchText",
            {"Content-Type": "application/json", "X-Goog-Api-Key": key, "X-Goog-FieldMask": field_mask}, body,
        )
        for place in response.get("places") or []:
            place_id = str(place.get("id") or "").strip()
            display = place.get("displayName") or {}
            title = display.get("text") if isinstance(display, dict) else display
            if not place_id or not title:
                continue
            maps_url = safe_public_url(place.get("googleMapsUri"))
            website = safe_public_url(place.get("websiteUri"))
            phone = place.get("internationalPhoneNumber") or place.get("nationalPhoneNumber")
            rating, reviews = place.get("rating"), place.get("userRatingCount")
            summary = [place.get("primaryType") or "Perfil empresarial no Google Maps"]
            if rating is not None:
                summary.append(f"Nota {rating}" + (f" ({reviews} avaliações)" if reviews is not None else ""))
            rows.append({
                "source": "google_maps", "title": str(title),
                "url": maps_url or f"https://www.google.com/maps/place/?q=place_id:{quote(place_id, safe='')}",
                "summary": " · ".join(summary),
                "public_data": {
                    "provider": "google_places", "place_id": place_id, "detail_inspected": True,
                    "address": place.get("formattedAddress"), "phone": phone, "website_url": website,
                    "website_status": "present" if website else "not_listed",
                    "business_status": place.get("businessStatus"), "rating": rating,
                    "user_rating_count": reviews, "types": place.get("types") or [],
                },
            })
            if len(rows) >= limit:
                break
        page_token = response.get("nextPageToken")
        if not page_token or len(rows) >= limit:
            break
    return rows[:limit]


DATAFORSEO_MAPS_URL = "https://api.dataforseo.com/v3/serp/google/maps/live/advanced"


def _dataforseo_credentials() -> tuple[str, str] | None:
    login, password = os.getenv("DATAFORSEO_LOGIN", "").strip(), os.getenv("DATAFORSEO_PASSWORD", "").strip()
    return (login, password) if login and password else None


async def dataforseo_maps_search(query: str, limit: int) -> list[dict[str, Any]]:
    """Google Maps listings through DataForSEO, a paid data provider (about US$0.002 per search of up to 100
    places, 2026-12): phone, site, address and rating come ready, so Kiara's own browser does not ask Google
    and Google's "unusual traffic" pause does not apply."""
    credentials = _dataforseo_credentials()
    if not credentials:
        raise RuntimeError("dataforseo_not_configured")
    import base64

    token = base64.b64encode(f"{credentials[0]}:{credentials[1]}".encode()).decode()
    body = [{"keyword": query[:700], "location_name": "Brazil", "language_code": "pt",
             "depth": max(20, min(100, limit)), "device": "desktop"}]
    response = await asyncio.to_thread(_post_json, DATAFORSEO_MAPS_URL,
                                       {"Content-Type": "application/json", "Authorization": f"Basic {token}"}, body)
    task = next(iter(response.get("tasks") or []), {}) if isinstance(response, dict) else {}
    if response.get("status_code") != 20000 or task.get("status_code") != 20000:
        logger.warning("hunter.dataforseo.failed", extra={"status_code": task.get("status_code") or response.get("status_code")})
        raise RuntimeError("dataforseo_failed")
    result = next(iter(task.get("result") or []), {}) or {}
    return [row for item in result.get("items") or [] if (row := dataforseo_place(item))][:limit]


def dataforseo_place(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict) or item.get("type") != "maps_search" or not item.get("title"):
        return None
    # The same id Kiara's browser reads from a Maps link (!1s0x..:0x..): known businesses stay recognised.
    identity = str(item.get("feature_id") or item.get("place_id") or item.get("cid") or "").strip()
    if not identity:
        return None
    cid = str(item.get("cid") or "").strip()
    url = (f"https://maps.google.com/?cid={quote(cid, safe='')}" if cid.isdigit()
           else f"https://www.google.com/maps/place/?q=place_id:{quote(str(item.get('place_id') or identity), safe='')}")
    website = safe_public_url(item.get("url"))
    rating_box = item.get("rating") if isinstance(item.get("rating"), dict) else {}
    rating, reviews = rating_box.get("value"), rating_box.get("votes_count")
    rating = float(rating) if isinstance(rating, (int, float)) and 0 < rating <= 5 else None
    reviews = int(reviews) if isinstance(reviews, int) and not isinstance(reviews, bool) and reviews >= 0 else None
    category = str(item.get("category") or "").strip()
    summary = [category or "Perfil empresarial no Google Maps"]
    if rating is not None:
        summary.append(f"Nota {rating}" + (f" ({reviews} avaliações)" if reviews else ""))
    data: dict[str, Any] = {
        "provider": "dataforseo_maps", "place_id": identity, "detail_inspected": True,
        "address": item.get("address"), "address_evidence": "verified_maps_detail" if item.get("address") else None,
        "phone": phone_number(item.get("phone")), "website_url": website,
        "website_status": "present" if website else "not_listed",
        "rating": rating, "user_rating_count": reviews, "types": [category] if category else [],
        "source_url": url,
    }
    if isinstance(item.get("is_claimed"), bool):
        data["listing_claimed"] = item["is_claimed"]
    return {"source": "google_maps", "title": str(item["title"])[:300], "url": url,
            "summary": " · ".join(summary), "public_data": data}


def _maps_identity(row: dict[str, Any]) -> str:
    data = row.get("public_data") or {}
    if data.get("place_id"):
        return f"place:{str(data['place_id']).lower()}"
    url = safe_public_url(row.get("url")) or ""
    token = re.search(r"!1s([^!/?&]+)", unquote(url))
    if token:
        return f"place:{token.group(1).lower()}"
    phone = re.sub(r"\D", "", str(data.get("phone") or ""))[-11:]
    if len(phone) >= 10:
        return f"phone:{phone}:{folded(str(row.get('title') or ''))[:40]}"
    return f"url:{canonical_public_identity(url) or row.get('title')}"


_MAPS_FILL_FIELDS = ("phone", "website_url", "address", "rating", "user_rating_count", "business_status", "types", "email", "whatsapp_url")


def merge_maps_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per business; a verified row is the base and other providers fill its gaps."""
    merged: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = _maps_identity(row)
        current = merged.get(key)
        if current is None:
            merged[key] = row
            continue
        current_verified = current.get("public_data", {}).get("detail_inspected") is True
        row_verified = row.get("public_data", {}).get("detail_inspected") is True
        base, other = (row, current) if row_verified and not current_verified else (current, row)
        data, extra = base.setdefault("public_data", {}), other.get("public_data") or {}
        for field in _MAPS_FILL_FIELDS:
            if data.get(field) in (None, "", []) and extra.get(field) not in (None, "", []):
                data[field] = extra[field]
                if field == "website_url":
                    # Another Maps source saw a website on the same business listing.
                    data["website_status"] = "present"
        providers = [*base.get("providers", [data.get("provider")]), *other.get("providers", [extra.get("provider")])]
        base["providers"] = [item for item in dict.fromkeys(providers) if item]
        merged[key] = base
    return sorted(merged.values(), key=lambda row: row.get("public_data", {}).get("detail_inspected") is not True)


async def maps_search(query: str, limit: int) -> list[dict[str, Any]]:
    """Google Maps from every configured source, merged into one list of businesses.

    The structured sources (Google Places API and the gosom Google Maps Scraper) run together;
    when they do not reach the requested amount, a browser session (Obscura, Browserbase or a
    local Chromium) reads more business panels and the public index is the last supplement.
    """
    def verified(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [row for row in rows if row.get("public_data", {}).get("detail_inspected") is True]

    async def places() -> list[dict[str, Any]]:
        try:
            return await google_places_search(query, limit)
        except Exception as exc:  # noqa: BLE001 - every source is optional
            logger.info("hunter.google_places.unavailable", extra={"error_class": type(exc).__name__})
            return []

    async def native() -> list[dict[str, Any]]:
        if not os.getenv("KIARA_MAPS_SCRAPER_EXECUTABLE", "").strip():
            return []
        try:
            from .maps_scraper import native_maps_search

            return await native_maps_search(query, limit)
        except Exception as exc:  # noqa: BLE001 - every source is optional
            logger.warning("hunter.maps.native_scraper_unavailable", extra={"error_class": type(exc).__name__})
            return []

    async def dataforseo() -> list[dict[str, Any]]:
        if not _dataforseo_credentials():
            return []
        try:
            # Billed per page of up to 100 places: the whole page costs the same and leaves room to skip known ones.
            return await dataforseo_maps_search(query, HUNTER_MAX_RESULTS)
        except Exception as exc:  # noqa: BLE001 - every source is optional
            logger.warning("hunter.dataforseo.unavailable", extra={"error_class": type(exc).__name__})
            return []

    batches = await asyncio.gather(places(), native(), dataforseo())
    structured = merge_maps_rows([row for batch in batches for row in batch])
    if batches[2]:
        # Businesses the workspace already has do not count toward "enough": the browser is only asked when the
        # provider's list ran out of new ones.
        known = _KNOWN_PLACES.get()
        structured = [row for row in structured if f"place:{str(row['public_data'].get('place_id') or '').lower()}" not in known]
    if len(verified(structured)) >= limit:
        return structured[:limit]
    try:
        browsed = await _maps_browser_search(query, limit, [row for row in structured if row not in verified(structured)])
    except Exception:
        if structured:
            return structured[:limit]
        raise
    return merge_maps_rows([*structured, *browsed])[:limit]


MAPS_BROWSER_QUEUE_SECONDS = 80


async def _in_browser_line(operation: Any, queue_seconds: float) -> Any:
    """Kiara's own Maps browser serves a few searches at a time; when it is busy (HTTP 503 before the
    handshake) wait in line a little instead of falling back to weaker sources."""
    deadline = time.monotonic() + queue_seconds
    delay = 2.0
    while True:
        try:
            return await operation()
        except Exception as exc:  # noqa: BLE001 - only "busy" is retried; anything else falls back
            if "503" not in str(exc) or time.monotonic() + delay > deadline:
                raise
            logger.info("hunter.maps_browser.queued")
            await asyncio.sleep(delay)
            delay = min(delay * 1.5, 8.0)


# Maps places ("place:<id>") the workspace already has, set for the duration of one search.
_KNOWN_PLACES: contextvars.ContextVar[frozenset[str]] = contextvars.ContextVar("hunter_known_places", default=frozenset())
# What Kiara learned from earlier searches (see search_learning): paid tools to skip, words that find good profiles.
_SKIP_TOOLS: contextvars.ContextVar[frozenset[tuple[str, str]]] = contextvars.ContextVar("hunter_skip_tools", default=frozenset())
_LEARNED_TERMS: contextvars.ContextVar[dict[str, list[str]] | None] = contextvars.ContextVar("hunter_learned_terms", default=None)
_TOOLS_ASKED: contextvars.ContextVar[set[tuple[str, str]] | None] = contextvars.ContextVar("hunter_tools_asked", default=None)
_PLACE_TOKEN = re.compile(r"!1s([^!/?&]+)")


def known_place(item: dict[str, Any]) -> bool:
    """A listed Maps place this workspace already found (its id is in the list link): no panel is opened for it."""
    known = _KNOWN_PLACES.get()
    if not known:
        return False
    token = _PLACE_TOKEN.search(unquote(str(item.get("url") or "")))
    return bool(token) and f"place:{token.group(1).lower()}" in known


async def _read_kiara_browser(endpoint: str, query: str, limit: int, headers: dict[str, str]) -> list[dict[str, Any]]:
    from .cdp_maps import read_maps

    return await _in_browser_line(lambda: read_maps(endpoint, maps_search_url(query), min(limit, HUNTER_MAX_RESULTS),
                                                    MAPS_DETAIL_SCRIPT, maps_detail_result, headers=headers,
                                                    skip=known_place),
                                  MAPS_BROWSER_QUEUE_SECONDS)


MAPS_RECHECK_MAX_SECONDS = 60
# The API function lives 300 s; site reading (45 s), owner lookup (25 s) and saving need the rest.
HUNTER_RESEARCH_BUDGET_SECONDS = 200
MAPS_RECHECK_MIN_SECONDS = 20


def unverified_maps_panels(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Maps places listed by the browser whose panel did not load in time (not index snippets)."""
    return [row for row in rows if row.get("source") == "google_maps"
            and row.get("public_data", {}).get("detail_inspected") is not True
            and row.get("public_data", {}).get("provider") != "maps_public_index"
            and "/maps/place/" in str(row.get("url") or "")]


async def recheck_maps_panels(rows: list[dict[str, Any]], budget: float) -> int:
    """Look again at Maps panels that timed out while the browser was busy; rows are updated in place.
    Returns how many were confirmed on this second look."""
    from .cdp_maps import maps_paused, read_panels

    connection = _obscura_connection()
    if not connection or not rows or budget < MAPS_RECHECK_MIN_SECONDS or maps_paused():
        return 0

    endpoint, headers = connection
    items = [{"title": row.get("title") or "", "url": row["url"]} for row in rows]
    started = time.monotonic()

    async def attempt() -> list[dict[str, Any]]:
        remaining = budget - (time.monotonic() - started)
        if remaining < MAPS_RECHECK_MIN_SECONDS:
            raise RuntimeError("maps_recheck_no_time")
        return await read_panels(endpoint, items, MAPS_DETAIL_SCRIPT, maps_detail_result, headers=headers,
                                 budget=remaining - 5)

    try:
        fresh = await asyncio.wait_for(_in_browser_line(attempt, budget / 2), timeout=budget)
    except Exception as exc:  # noqa: BLE001 - a second look is a bonus; the first pass stands
        logger.info("hunter.maps.recheck_unavailable %s", _safe_error(exc))
        return 0
    confirmed = 0
    for row, new in zip(rows, fresh, strict=False):
        if new.get("public_data", {}).get("detail_inspected") is True:
            row.clear()
            row.update(new)
            confirmed += 1
    logger.info("hunter.maps.recheck_done", extra={"rechecked": len(rows), "confirmed": confirmed})
    return confirmed


async def _read_maps_remote(connect_url: str, query: str, limit: int, *, headers: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Remote browser over raw CDP first (works on Vercel, waits in line when Kiara's browser is busy);
    Playwright's driver is the fallback."""
    try:
        return await _read_kiara_browser(connect_url, query, limit, headers or {})
    except Exception as exc:  # noqa: BLE001 - Playwright remains an independent path where it is installed
        logger.warning("hunter.maps.raw_cdp_failed %s", _safe_error(exc))
        if importlib.util.find_spec("playwright") is None:
            raise
    return await _read_maps_cdp(connect_url, query, limit, headers=headers)


async def _create_browserbase_session(client: Any, project: str, attempts: int = 3) -> Any:
    """Plans limit concurrent sessions; the previous search's session may still be releasing."""
    for attempt in range(attempts):
        try:
            return await asyncio.wait_for(asyncio.to_thread(client.sessions.create, project_id=project, keep_alive=False), timeout=12)
        except Exception as exc:  # noqa: BLE001 - only "too many sessions" is retried
            if getattr(exc, "status_code", None) != 429 or attempt == attempts - 1:
                raise
            logger.info("hunter.maps.browserbase_busy_retry", extra={"attempt": attempt + 1})
            await asyncio.sleep(4 * (attempt + 1))
    raise RuntimeError("browserbase_unavailable")


async def _maps_browser_search(query: str, limit: int, unverified_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Browser-based Maps reading (Obscura, Browserbase, local Chromium) with index supplement."""
    unverified_rows = list(unverified_rows)

    def has_verified_details(rows: list[dict[str, Any]]) -> bool:
        return any(row.get("public_data", {}).get("detail_inspected") is True for row in rows)

    async def supplement(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = sorted(rows, key=lambda row: row.get("public_data", {}).get("detail_inspected") is not True)
        if len(rows) >= limit:
            return rows[:limit]
        try:
            indexed = await maps_index_search(query, limit)
        except Exception as exc:
            logger.warning("hunter.maps.index_supplement_unavailable", extra={"error_class": type(exc).__name__})
            if rows:
                return rows[:limit]
            raise
        merged: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in [*rows, *indexed]:
            url = safe_public_url(row.get("url"))
            if not url or url in seen:
                continue
            seen.add(url)
            merged.append(row)
            if len(merged) >= limit:
                break
        return merged

    async def local_or_index() -> list[dict[str, Any]]:
        try:
            rows = await _read_maps_local(query, limit)
        except Exception as exc:  # noqa: BLE001 — public index remains the final no-browser fallback
            logger.warning("hunter.maps.local_browser_unavailable %s", _safe_error(exc), extra={"error_class": type(exc).__name__})
            rows = []
        if not rows and not unverified_rows:
            return await maps_index_search(query, limit)
        return await supplement(rows if has_verified_details(rows) else [*rows, *unverified_rows])

    obscura = _obscura_connection()
    key, project = os.getenv("BROWSERBASE_API_KEY"), os.getenv("BROWSERBASE_PROJECT_ID")
    if not obscura and (not key or not project):
        return await local_or_index()
    # Remote browsers are read over raw CDP (cdp_maps.py), which needs no Playwright: the API on Vercel ships
    # without it (its 111 MB pushed the bundle over Vercel's size limit, so every new instance installed 50
    # packages before answering; measured 2026-11-18).
    if obscura:
        endpoint, headers = obscura
        try:
            rows = await _read_maps_remote(endpoint, query, limit, headers=headers)
            if has_verified_details(rows):
                return await supplement(rows)
            unverified_rows.extend(rows)
            logger.warning("hunter.obscura.maps_details_unverified")
        except Exception as exc:  # noqa: BLE001 — Browserbase remains the isolated fallback
            logger.warning("hunter.obscura.maps_failed %s", _safe_error(exc), extra={"error_class": type(exc).__name__})
    if not key or not project:
        return await local_or_index()
    if _browserbase_circuit_open():
        logger.warning("hunter.maps.browserbase_circuit_open")
        return await local_or_index()
    try:
        from browserbase import Browserbase
    except ImportError as exc:
        logger.warning("hunter.maps.browserbase_library_unavailable", extra={"error_class": type(exc).__name__})
        return await local_or_index()
    client = Browserbase(api_key=key, timeout=10, max_retries=0)
    try:
        session = await _create_browserbase_session(client, project)
    except Exception as exc:  # noqa: BLE001 — indexed public Maps pages remain available
        _trip_browserbase_circuit(exc)
        logger.warning("hunter.maps.browserbase_unavailable %s", _safe_error(exc), extra={
            "error_class": type(exc).__name__, "provider_status": getattr(exc, "status_code", None),
        })
        client.close()
        return await local_or_index()
    try:
        try:
            rows = await _read_maps_remote(session.connect_url, query, limit)
            if has_verified_details(rows):
                return await supplement(rows)
            unverified_rows.extend(rows)
            logger.warning("hunter.maps.browserbase_details_unverified")
            return await local_or_index()
        except Exception as exc:  # noqa: BLE001 — a local browser can recover a broken remote session
            logger.warning("hunter.maps.browserbase_session_failed %s", _safe_error(exc), extra={"error_class": type(exc).__name__})
            return await local_or_index()
    finally:
        try:
            await asyncio.wait_for(asyncio.to_thread(client.sessions.update, session.id,
                project_id=project, status="REQUEST_RELEASE", timeout=4), timeout=5)
        except Exception as exc:  # noqa: BLE001 — a cleanup failure must not erase completed research
            logger.warning("hunter.maps.session_release_failed", extra={"error_class": type(exc).__name__})
        client.close()


async def maps_index_search(query: str, limit: int) -> list[dict[str, Any]]:
    """Fallback for public Maps pages indexed on the web; no browser session required."""
    rows = await public_search(f"{query} Google Maps", "google_maps", limit)
    indexed: list[dict[str, Any]] = []
    for row in rows:
        url = safe_public_url(row.get("url"))
        parsed = urlsplit(url) if url else None
        host = (parsed.hostname or "").lower() if parsed else ""
        google_host = host in {"google.com", "google.com.br"} or host.endswith((".google.com", ".google.com.br"))
        if parsed and google_host and "/maps" in parsed.path:
            row.setdefault("public_data", {}).update({
                "detail_inspected": False,
                "website_status": "unknown",
                "provider": "maps_public_index",
            })
            indexed.append(row)
    return indexed


@browser_task
async def _read_maps_cdp(connect_url: str, query: str, limit: int, *, headers: dict[str, str] | None = None) -> list[dict[str, Any]]:
    from playwright.async_api import Error as PlaywrightError
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect_over_cdp(connect_url, headers=headers or None, timeout=10_000)
        try:
            context = browser.contexts[0]
            page = context.pages[0]
            return await _collect_maps_page(context, page, query, limit)
        finally:
            try:
                await asyncio.wait_for(browser.close(), timeout=5)
            except (PlaywrightError, TimeoutError, RuntimeError):
                logger.warning("hunter.maps.browser_cleanup_failed")


@browser_task
async def _read_maps_local(query: str, limit: int) -> list[dict[str, Any]]:
    """Use a locally installed Chromium without an API key or remote CDP service."""
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, timeout=10_000)
        try:
            context = await browser.new_context(locale="pt-BR")
            page = await context.new_page()
            return await _collect_maps_page(context, page, query, limit)
        finally:
            await browser.close()


async def _collect_maps_page(context: Any, page: Any, query: str, limit: int) -> list[dict[str, Any]]:
    from playwright.async_api import Error as PlaywrightError
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    try:
            # Kiara researches Brazilian businesses. Remote browsers run abroad (Browserbase is in the
            # US), and Maps ranks by the map viewport/IP, so "padaria" alone returned US bakeries.
            # Anchor the viewport on Brazil and the region on BR; a city in the query still wins.
            await page.goto(maps_search_url(query), wait_until="domcontentloaded", timeout=25_000)
            await _dismiss_google_consent(page)
            await page.wait_for_selector('a[href*="/maps/place/"], h1.DUwDvf, [role="feed"], [role="main"]', timeout=8_000)
            # Allow the business list, not just the Maps application shell, to load.
            try:
                await page.wait_for_selector('a[href*="/maps/place/"], h1.DUwDvf', timeout=6_000)
            except PlaywrightTimeoutError:
                if await page.locator('[role="feed"]').count() == 0:
                    raise RuntimeError("maps_results_unavailable")
            items = await page.locator('a[href*="/maps/place/"]').evaluate_all(
                "els => [...new Map(els.map(e => [e.href, {title: e.getAttribute('aria-label') || e.textContent.trim(), url: e.href}])).values()]"
            )
            if not items and await page.locator('h1.DUwDvf').count():
                items = [{"title": await page.locator('h1.DUwDvf').first.inner_text(), "url": page.url}]
            items = [item for item in items if safe_public_url(item.get("url"))][:min(limit, HUNTER_MAX_RESULTS)]
            feed = page.locator('[role="feed"]')
            attempts = 0
            while len(items) < min(limit, HUNTER_MAX_RESULTS) and await feed.count() and attempts < 20:
                attempts += 1
                await feed.evaluate("element => element.scrollBy(0, Math.max(element.clientHeight * 1.8, 900))")
                await page.wait_for_timeout(700)
                items = await page.locator('a[href*="/maps/place/"]').evaluate_all(
                    "els => [...new Map(els.map(e => [e.href, {title: e.getAttribute('aria-label') || e.textContent.trim(), url: e.href}])).values()]"
                )
                items = [item for item in items if safe_public_url(item.get("url"))][:min(limit, HUNTER_MAX_RESULTS)]
            # Fewer concurrent Maps tabs leave time for each business panel to hydrate.
            slots = asyncio.Semaphore(4)

            async def inspect(item: dict[str, Any]) -> dict[str, Any]:
                async with slots:
                    detail_page = await context.new_page()
                    try:
                        await detail_page.goto(item["url"], wait_until="domcontentloaded", timeout=15_000)
                        await detail_page.wait_for_function("""() => {
                            const heading = document.querySelector('h1.DUwDvf') || document.querySelector('[role="main"] h1');
                            const panel = heading?.closest('[role="main"]');
                            return panel && panel.querySelector('[data-item-id="address"], [data-item-id^="phone:"], a[data-item-id="authority"]')
                                && !panel.querySelector('[role="progressbar"]');
                        }""", timeout=12_000)
                        detail = await detail_page.evaluate(MAPS_DETAIL_SCRIPT)
                        return maps_detail_result(item, detail)
                    except (PlaywrightError, TimeoutError, ValueError, TypeError):
                        return maps_detail_result(item, {})
                    finally:
                        await detail_page.close()

            tasks = [asyncio.create_task(inspect(item)) for item in items]
            if not tasks:
                return []
            done, pending = await asyncio.wait(tasks, timeout=75)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            return [task.result() if task in done and not task.cancelled() and task.exception() is None
                    else maps_detail_result(item, {}) for item, task in zip(items, tasks)]
    finally:
        try:
            await page.close()
        except PlaywrightError:
            logger.warning("hunter.maps.page_cleanup_failed")


MAPS_BRAZIL_VIEWPORT = "@-14.235,-51.9253,5z"


def maps_search_url(query: str) -> str:
    """Google Maps search anchored on Brazil (viewport + gl=br), in Portuguese.

    Maps reads "A para B" as directions ("contabilidade para médicos" opened a route to a clinic named
    Multi Médicos), so the connectors that mean "to" are dropped from the Maps text only."""
    query = re.sub(r"\s{2,}", " ", re.sub(r"(?i)\b(?:para|pra|p/|ate|até)\b", " ", query)).strip()
    return f"https://www.google.com/maps/search/{quote(query, safe='')}/{MAPS_BRAZIL_VIEWPORT}?hl=pt-BR&gl=br"


async def _read_maps_session(session: Any, query: str, limit: int) -> list[dict[str, Any]]:
    """Compatibility wrapper for existing callers and contract tests."""
    return await _read_maps_cdp(session.connect_url, query, limit)


async def _dismiss_google_consent(page: Any) -> None:
    """Continue past Google's regional consent screen when it is presented.

    The action is scoped to the Browserbase research session. It stores no
    customer identity and does not weaken browser or application security.
    """
    if (urlsplit(getattr(page, "url", "")).hostname or "").lower() == "consent.google.com":
        buttons = page.get_by_role("button", name=re.compile(
            r"^(?:Aceitar tudo|Accept all|Concordo|I agree)$", re.IGNORECASE,
        ))
        if await buttons.count():
            await buttons.first.click(timeout=5_000)
            await page.wait_for_load_state("domcontentloaded", timeout=12_000)


MAPS_DETAIL_SCRIPT = """() => {
    const heading = document.querySelector('h1.DUwDvf') || document.querySelector('[role="main"] h1');
    const panel = heading?.closest('[role="main"]');
    if (!panel) return {};
    const website = panel.querySelector('a[data-item-id="authority"]');
    const websiteButton = panel.querySelector('[data-item-id="authority"], [aria-label^="Website:"], [aria-label^="Site:"]');
    const phone = panel.querySelector('[data-item-id^="phone:"], a[href^="tel:"]');
    const address = panel.querySelector('[data-item-id="address"]');
    return {
        title: heading.textContent.trim(),
        loaded: !!(address || phone || website),
        website: website?.href || null,
        website_button: !!websiteButton,
        phone: phone?.getAttribute('href') || phone?.getAttribute('aria-label') || phone?.textContent || null,
        address: (address?.getAttribute('aria-label') || address?.textContent || '').replace(/^(?:Address|Endereço):\\s*/i, ''),
        category: panel.querySelector('button[jsaction*="category"]')?.textContent || '',
        rating: (panel.querySelector('div.F7nice span[aria-hidden="true"]')?.textContent
            || [...panel.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label')).find(l => /^[\\d,.]+ estrelas?|^[\\d,.]+ stars?/i.test(l || '')) || ''),
        reviews: ([...panel.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label'))
            .find(l => /[\\d.\\s]+ (avaliações|avaliação|reviews?)/i.test(l || '')) || panel.querySelector('div.F7nice span[aria-label]')?.getAttribute('aria-label') || ''),
        links: [...panel.querySelectorAll('a[href]')].map(a => a.href),
    };
}"""


def research_query(search: dict[str, Any]) -> str:
    options = research_options(search)
    base = " ".join(filter(None, [options["provider_query"], search.get("location")]))
    objective = options["remaining_objective"]
    if objective:
        return f"{base}. Critério de interesse: {objective}"
    return base


def expanded_research_query(search: dict[str, Any]) -> str:
    """Expanded query for indexes; Maps receives the concise user wording."""
    options = research_options(search)
    base = expand_provider_query(options["provider_query"], search.get("location"))
    objective = options["remaining_objective"]
    return f"{base}. Critério de interesse: {objective}" if objective else base


def city_searches(search: dict[str, Any]) -> list[dict[str, Any]]:
    """One search per requested city (a single city, or none, stays one search)."""
    cities = split_locations(search.get("location"))
    if len(cities) <= 1:
        return [search]
    return [{**search, "location": city} for city in cities]


MAPS_CITY_CONCURRENCY = 3
MAPS_CITIES_DEADLINE_SECONDS = 120


async def maps_search_cities(search: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Maps per city, a few at a time, interleaved so every city is represented; cities still running at the
    deadline are dropped and the ones that finished are kept."""
    searches = city_searches(search)
    if len(searches) == 1:
        return await maps_search(research_query(search), limit)
    share = max(5, -(-limit // len(searches)))
    gate = asyncio.Semaphore(MAPS_CITY_CONCURRENCY)

    async def one(city_search: dict[str, Any]) -> list[dict[str, Any]]:
        async with gate:
            return await maps_search(research_query(city_search), share)

    tasks = [asyncio.create_task(one(item)) for item in searches]
    _, pending = await asyncio.wait(tasks, timeout=MAPS_CITIES_DEADLINE_SECONDS)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    batches = [task.result() for task in tasks if task.done() and not task.cancelled() and task.exception() is None]
    if not batches:
        errors = [task.exception() for task in tasks if task.done() and not task.cancelled() and task.exception()]
        raise errors[0] if errors else RuntimeError("provider_timeout")
    return merge_maps_rows(interleave_unique(batches, limit * 2))[:limit]


async def web_search_cities(search: dict[str, Any], source: str, limit: int) -> list[dict[str, Any]]:
    searches = city_searches(search)
    if len(searches) == 1:
        variants = research_query_variants(search)
        terms = (_LEARNED_TERMS.get() or {}).get(source) or []
        if terms and len(variants) > 1:
            # Words the bios of good profiles in this niche use replace the generic "contato telefone site".
            options = research_options(search)
            concise = " ".join(filter(None, [options["provider_query"], search.get("location")]))
            variants = [*variants[:2], learned_query(concise, terms)]
        return await multi_public_search(variants, source, limit)
    # One concise query per city keeps the index cost close to a single-city search.
    return await multi_public_search([research_query(item) for item in searches], source, limit)


def research_query_variants(search: dict[str, Any]) -> list[str]:
    """Cover semantic, concise, and contact-oriented provider phrasing."""
    options = research_options(search)
    primary = expanded_research_query(search)
    concise = " ".join(filter(None, [options["provider_query"], search.get("location")]))
    contact = f"{concise} contato telefone site"
    return list(dict.fromkeys(value.strip() for value in (primary, concise, contact) if value.strip()))


def _place_evidence(text: str, location: str | None) -> bool:
    """Every word of at least one requested city appears in the text."""
    for city in split_locations(location) or []:
        words = re.findall(r"[a-z]{4,}", folded(city))
        if words and all(word in text for word in words):
            return True
    return False


def _instagram_profile_matches(row: dict[str, Any], search: dict[str, Any]) -> bool:
    """Require a current profile bio that matches the requested niche and location."""
    url = safe_public_url(row.get("url"))
    parts = urlsplit(url) if url else None
    if not parts or (parts.hostname or "").lower().removeprefix("www.") != "instagram.com":
        return False
    segments = parts.path.strip("/").split("/")
    publication = len(segments) == 2 and segments[0].lower() in {"p", "reel", "tv"}
    profile = len(segments) == 1 and _INSTAGRAM_HANDLE.fullmatch(segments[0]) and segments[0].lower() not in _INSTAGRAM_RESERVED
    if not profile and not publication:
        return False
    options = research_options(search)
    plan = understand_search(options["provider_query"], search.get("location"))
    # The words the person typed always count ("confeitaria" must not become only "Alimentação").
    semantic_terms = [options["provider_query"], plan.get("entity") or "", *plan.get("services", []), *plan.get("alternatives", [])]
    niche = [word.rstrip("s") for word in re.findall(r"[a-z]{4,}", folded(" ".join(semantic_terms) or options["provider_query"]))
             if word not in {"para", "com", "sem", "quero", "buscar", "encontrar"}]
    indexed = folded(" ".join(str(row.get(key) or "") for key in ("title", "summary")) + " " + (segments[0] if profile else ""))
    bio = folded(str(row.get("public_data", {}).get("profile_bio") or ""))
    data = row.setdefault("public_data", {})
    data["content_kind"] = "publication" if publication else "profile"
    data["niche_evidence"] = bool(niche and any(word in indexed or word in bio for word in niche))
    data["location_evidence"] = _place_evidence(indexed + " " + bio, search.get("location"))
    data["bio_niche_evidence"] = bool(niche and any(word in bio for word in niche))
    data["bio_location_evidence"] = _place_evidence(bio, search.get("location"))
    return bool(
        profile
        and data.get("bio_status") == "verified_public_profile"
        and data["bio_niche_evidence"]
        and (not search.get("location") or data["bio_location_evidence"])
    )


def _facebook_profile_matches(row: dict[str, Any], search: dict[str, Any]) -> bool:
    """Require a current page description that matches the requested niche and location."""
    url = safe_public_url(row.get("url"))
    parts = urlsplit(url) if url else None
    if not parts or (parts.hostname or "").lower().removeprefix("www.") not in {"facebook.com", "fb.com"}:
        return False
    segments = parts.path.strip("/").split("/")
    if not segments or segments == [""]:
        return False
    first = segments[0].lower()
    publication = (
        first in {"posts", "photos", "videos", "watch", "events", "share", "sharer", "story.php", "permalink.php"}
        or (len(segments) >= 2 and segments[1].lower() in {"posts", "photos", "videos"})
    )
    profile = (
        (len(segments) == 1 and _FACEBOOK_HANDLE.fullmatch(segments[0]) and first not in _FACEBOOK_RESERVED)
        or (first in {"pages", "people"} and len(segments) >= 2)
        or (first == "profile.php" and (parse_qs(parts.query).get("id") or [""])[0].isdigit())
    )
    if not profile and not publication:
        return False
    options = research_options(search)
    plan = understand_search(options["provider_query"], search.get("location"))
    # The words the person typed always count ("confeitaria" must not become only "Alimentação").
    semantic_terms = [options["provider_query"], plan.get("entity") or "", *plan.get("services", []), *plan.get("alternatives", [])]
    niche = [word.rstrip("s") for word in re.findall(r"[a-z]{4,}", folded(" ".join(semantic_terms) or options["provider_query"]))
             if word not in {"para", "com", "sem", "quero", "buscar", "encontrar"}]
    indexed = folded(" ".join(str(row.get(key) or "") for key in ("title", "summary")) + " " + (segments[0] if profile else ""))
    bio = folded(str(row.get("public_data", {}).get("profile_bio") or ""))
    data = row.setdefault("public_data", {})
    data["content_kind"] = "publication" if publication else "profile"
    data["niche_evidence"] = bool(niche and any(word in indexed or word in bio for word in niche))
    data["location_evidence"] = _place_evidence(indexed + " " + bio, search.get("location"))
    data["bio_niche_evidence"] = bool(niche and any(word in bio for word in niche))
    data["bio_location_evidence"] = _place_evidence(bio, search.get("location"))
    return bool(
        profile
        and data.get("bio_status") == "verified_public_profile"
        and data["bio_niche_evidence"]
        and (not search.get("location") or data["bio_location_evidence"])
    )


_SHARED_HOSTS = ("instagram.com", "facebook.com", "fb.com", "google.com", "google.com.br", "goo.gl", "wa.me",
                 "whatsapp.com", "linktr.ee", "youtube.com", "tiktok.com", "linkedin.com", "ifood.com.br",
                 "wixsite.com", "business.site", "negocio.site", "bit.ly", "doctoralia.com.br", "booking.com")
_SOURCE_RANK = {"google_maps": 0, "web": 1, "instagram": 2, "facebook": 3}


def _own_host(url: Any) -> str | None:
    host = (urlsplit(safe_public_url(url) or "").hostname or "").lower().removeprefix("www.")
    return host if host and not any(host == shared or host.endswith("." + shared) for shared in _SHARED_HOSTS) else None


# Words that describe the kind of business, not which one: "Clínica Sorriso" and "Clínica Dente de Leite"
# share "clinica" but are different companies, even when a shared front desk gives them the same phone.
_GENERIC_NAME_WORDS = frozenset({
    "clinica", "clinicas", "centro", "studio", "estudio", "espaco", "instituto", "consultorio", "escritorio", "loja",
    "lojas", "salao", "academia", "odontologia", "odontologica", "medica", "medico", "estetica", "advocacia",
    "advogados", "associados", "grupo", "servicos", "comercio", "empresa", "oficina", "restaurante", "barbearia",
    "petshop", "veterinaria", "hospital", "farmacia", "contabilidade", "imobiliaria", "escola", "sociedade", "ltda",
})


def _title_tokens(row: dict[str, Any]) -> set[str]:
    return {token for token in folded(str(row.get("title") or "")).split()
            if len(token) >= 4 and token.strip(".,;:|-–()") not in _GENERIC_NAME_WORDS}


def combine_same_business(candidates: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """The same business found by several sources becomes one candidate with every contact found.

    Matching is conservative: the same Maps place, the business's own website domain, or the same
    phone number together with a shared word in the name. Shared platforms (Instagram, iFood,
    Linktree...) never identify a business on their own.
    """
    groups: list[dict[str, Any]] = []
    for row in candidates:
        data = row.get("public_data") or {}
        keys: set[str] = set()
        if data.get("place_id"):
            keys.add(f"place:{str(data['place_id']).lower()}")
        for url in (data.get("website_url"), row.get("url") if row.get("source") == "web" else None):
            host = _own_host(url)
            if host:
                keys.add(f"site:{host}")
        phone = re.sub(r"\D", "", str(data.get("phone") or ""))[-11:]
        phone_key = f"phone:{phone}" if len(phone) >= 10 else None
        tokens = _title_tokens(row)
        target = next((group for group in groups if keys & group["keys"]
                       or phone_key and phone_key in group["keys"] and tokens & group["tokens"]), None)
        if target is None:
            groups.append({"rows": [row], "keys": keys | ({phone_key} if phone_key else set()), "tokens": tokens})
        else:
            target["rows"].append(row)
            target["keys"] |= keys | ({phone_key} if phone_key else set())
            target["tokens"] |= tokens
    combined, merged = [], 0
    for group in groups:
        rows = sorted(group["rows"], key=lambda item: (
            item.get("public_data", {}).get("detail_inspected") is not True, _SOURCE_RANK.get(item.get("source"), 9)))
        base, others = rows[0], rows[1:]
        if others:
            merged += len(others)
            data = base.setdefault("public_data", {})
            for other in others:
                extra = other.get("public_data") or {}
                for field in ("phone", "whatsapp_url", "email"):
                    if not data.get(field) and extra.get(field):
                        data[field] = extra[field]
            data["also_found_on"] = [url for url in dict.fromkeys(safe_public_url(other.get("url")) for other in others) if url][:5]
        combined.append(base)
    return combined, merged


async def execute_research(search: dict[str, Any], known: set[str] | None = None,
                           instagram_lookup: Any = None, hints: dict[str, Any] | None = None) -> dict[str, Any]:
    """Bound provider work, retain partial successes, then apply hard filters.

    `known` holds identities (place, phone, website) of businesses this workspace already found: they are
    skipped so a new search brings new companies. `hints` is what earlier searches taught (search_learning):
    paid tools to skip and words to search with. The outcome's "learning" says what this search taught.
    """
    hints = hints or {}
    _SKIP_TOOLS.set(frozenset(hints.get("skip") or ()))
    _LEARNED_TERMS.set(dict(hints.get("terms") or {}))
    ACTIVE_MODEL.set(hints.get("lead_model"))  # Kiara's own lead model, only once it beat the fixed rules
    asked: set[tuple[str, str]] = set()
    _TOOLS_ASKED.set(asked)
    options = research_options(search)
    started = time.monotonic()
    logger.info("hunter.research.started", extra={
        "sources": search["sources"], "result_limit": search["result_limit"],
        "has_location": bool(search.get("location")), "research_mode": search.get("research_mode", "broad"),
    })
    # Filter after recall: never spend the user's result allowance on rejects.
    per_source = min(HUNTER_MAX_RESULTS, search["result_limit"] * 3)
    _KNOWN_PLACES.set(frozenset(key for key in (known or ()) if key.startswith("place:")))
    def source_task(source: str) -> asyncio.Task[list[dict[str, Any]]]:
        operation = maps_search_cities(search, per_source) if source == "google_maps" else web_search_cities(search, source, per_source)
        return asyncio.create_task(operation)

    def valid_task(task: asyncio.Task[Any]) -> bool:
        if task.cancelled() or task.exception() is not None:
            return False
        value = task.result()
        return isinstance(value, list) and all(isinstance(item, dict) for item in value)

    tasks = {source: source_task(source) for source in search["sources"]}
    _, pending = await asyncio.wait(tasks.values(), timeout=SOURCE_TIMEOUT_SECONDS)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    # Google paused Maps reading (too many queries): the businesses' own sites keep the search going.
    from .cdp_maps import maps_paused

    if "google_maps" in search["sources"] and "web" not in tasks and maps_paused():
        backup = asyncio.create_task(web_search_cities(search, "web", per_source))
        await asyncio.wait([backup], timeout=SOURCE_RETRY_TIMEOUT_SECONDS)
        if not backup.done():
            backup.cancel()
            await asyncio.gather(backup, return_exceptions=True)
        elif valid_task(backup):
            tasks["web"] = backup
            logger.info("hunter.research.maps_paused_web_backup")
    retry_sources = [source for source, task in tasks.items() if not valid_task(task)]
    if retry_sources:
        retries = {source: source_task(source) for source in retry_sources}
        retry_timeout = min(SOURCE_RETRY_TIMEOUT_SECONDS, SOURCE_TIMEOUT_SECONDS)
        _, retry_pending = await asyncio.wait(retries.values(), timeout=retry_timeout)
        for task in retry_pending:
            task.cancel()
        await asyncio.gather(*retry_pending, return_exceptions=True)
        for source, retry in retries.items():
            if valid_task(retry):
                tasks[source] = retry
                logger.info("hunter.research.source_recovered", extra={"source": source})
    candidates: list[dict[str, Any]] = []
    warnings: list[str] = []
    failures: list[str] = []
    allowed_errors = {"exa_not_configured", "firecrawl_not_configured", "public_index_unavailable", "browserbase_not_configured", "browser_provider_unavailable", "provider_timeout"}
    source_failure_messages = {
        # Clients never see provider or configuration names; the logs carry the technical cause for the administrators.
        "public_index_unavailable": "{source} está fora do ar no momento. Tente novamente em alguns minutos.",
        "exa_not_configured": "{source} não está disponível na sua conta no momento.",
        "firecrawl_not_configured": "{source} não está disponível na sua conta no momento.",
        "browserbase_not_configured": "A busca não está disponível no momento.",
        "browser_provider_unavailable": "A busca está temporariamente indisponível. Tente novamente em alguns minutos.",
    }
    for source, task in tasks.items():
        if task.cancelled() or task.exception() is not None:
            code = str(task.exception()) if not task.cancelled() else "provider_timeout"
            failures.append(code if code in allowed_errors else "provider_error")
            warnings.append(source_failure_messages.get(
                code,
                "{source} não concluiu a consulta por uma falha inesperada. Tente novamente; se persistir, contate o administrador.",
            ).format(source=SOURCE_LABELS[source]) + " Os resultados das outras fontes foram preservados.")
        else:
            batch = task.result()
            if isinstance(batch, list) and all(isinstance(item, dict) for item in batch):
                candidates.extend(batch)
                logger.info("hunter.research.source_completed", extra={"source": source, "candidate_count": len(batch)})
            else:
                failures.append("provider_error")
                warnings.append(f"{SOURCE_LABELS[source]} retornou dados inválidos. Os resultados das outras fontes foram preservados.")
    instagram_rows = [row for row in candidates if row.get("source") == "instagram"]
    if instagram_rows:
        await inspect_instagram_bios(instagram_rows, instagram_lookup)
        for row in instagram_rows:
            _instagram_profile_matches(row, search)
        if any(row.get("public_data", {}).get("bio_status") == "indexed_excerpt_only" for row in candidates):
            warnings.append("Perfis do Instagram sem bio atual verificável foram excluídos; confirme o acesso público ou pesquise outra fonte.")
    facebook_rows = [row for row in candidates if row.get("source") == "facebook"]
    if facebook_rows:
        await inspect_facebook_pages(facebook_rows)
        for row in facebook_rows:
            _facebook_profile_matches(row, search)
        if any(row.get("public_data", {}).get("page_status") == "indexed_excerpt_only" for row in candidates):
            warnings.append("Páginas do Facebook sem descrição atual verificável foram excluídas; confirme o acesso público ou pesquise outra fonte.")
    # Businesses this workspace already has are dropped before any site is read: no time spent on repeats.
    skipped = 0
    if known:
        fresh = [item for item in candidates if not (lead_identities(item) & known)]
        skipped, candidates = len(candidates) - len(fresh), fresh
    # Maps panels that timed out while the shared browser was busy get a second look, when the first pass
    # did not confirm enough businesses and there is time left (measured 2026-12-07: with 4 searches at once,
    # 16-31 panels per search timed out and a search for 15 leads delivered 3).
    if "google_maps" in search["sources"]:
        verified_maps = sum(row.get("source") == "google_maps" and row.get("public_data", {}).get("detail_inspected") is True
                            for row in candidates)
        pending_panels = unverified_maps_panels(candidates)[:max(0, per_source - verified_maps)]
        if pending_panels:
            budget = min(MAPS_RECHECK_MAX_SECONDS, HUNTER_RESEARCH_BUDGET_SECONDS - (time.monotonic() - started))
            await recheck_maps_panels(pending_panels, budget)
            if known:  # a confirmed panel may reveal a phone or site already in the CRM
                fresh = [item for item in candidates if not (lead_identities(item) & known)]
                skipped, candidates = skipped + len(candidates) - len(fresh), fresh
    # Enrich eligible public websites even in broad searches. This fills phone,
    # WhatsApp, e-mail and technical website evidence before CRM sync. A search
    # explicitly requesting businesses without a website remains zero-crawl:
    # Maps details are already the bounded source of truth for that constraint.
    enrichable = [] if options["website_filter"] == "without_website" else candidates
    if enrichable:
        try:
            await asyncio.wait_for(enrich_results(enrichable), timeout=ENRICHMENT_TIMEOUT_SECONDS)
        except TimeoutError:
            warnings.append("O enriquecimento atingiu o limite de tempo; somente os contatos já encontrados foram mantidos.")
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
            warnings.append("O enriquecimento não foi concluído; os resultados originais foram preservados.")
    candidates, combined_count = combine_same_business(candidates)
    # (same business in two sources: merged silently; it is not something the client needs to act on)
    if known:  # the site may have revealed a phone or WhatsApp already in the CRM
        fresh = [item for item in candidates if not (lead_identities(item) & known)]
        skipped, candidates = skipped + len(candidates) - len(fresh), fresh
    if skipped:
        warnings.append(f"{skipped} empresa(s) que você já tinha encontrado antes foram puladas.")
    results, validation = filter_results(candidates, search)
    validation["source_failures"] = len(failures)
    # The requested amount is filled in order of confidence (filter_results already sorts
    # confirmed > probable > to review): weaker leads only appear when confirmed ones run out,
    # labeled on the card, so a search is never empty just because confirmation failed. Within
    # the same confidence, whoever can be reached on WhatsApp comes first.
    for item in results:
        data = item.setdefault("public_data", {})
        phone, digits = str(data.get("phone") or ""), national_phone(data.get("phone"))
        if digits and (not phone.startswith("+") or phone.startswith("+55")):
            data["phone"] = f"+55{digits}"  # WhatsApp format; Maps shows Brazilian numbers with a 0 trunk prefix
        data["phone_kind"] = phone_kind(data.get("phone"))
    tier_rank = {"confirmed": 0, "probable": 1, "to_review": 2}
    reach_rank = {"celular": 1, "fixo": 2, "": 3}
    results.sort(key=lambda item: (tier_rank.get(item["public_data"].get("lead_tier"), 3),
                                   0 if item["public_data"].get("whatsapp_url") else reach_rank[item["public_data"]["phone_kind"]]))
    results = results[:search["result_limit"]]
    try:
        named = await identify_decision_makers(results)
    except Exception as exc:  # noqa: BLE001 - the owner's name is a bonus; the leads stand on their own
        logger.warning("hunter.decision_makers_unavailable", extra={"error_class": type(exc).__name__})
        named = 0
    if named:
        warnings.append(f"Responsável identificado em {named} de {len(results)} lead(s).")
    assign_relative_temperature(results)
    validation["accepted"] = len(results)
    if options["website_filter"] == "without_website":
        warnings.append("Sem site significa que a ficha do negócio não informa site; não prova que um site não existe.")
        if "google_maps" not in search["sources"]:
            warnings.append("O filtro sem site não pôde ser verificado nesta busca; resultados sem evidência foram excluídos.")
    if options["contact_filter"] == "whatsapp":
        warnings.append("WhatsApp confirmado exige um link público. Empresas só com celular aparecem como Provável: confirme antes de chamar.")
    if options["email_filter"] == "without_email":
        warnings.append("Sem e-mail significa que nenhum endereço foi encontrado nas fontes e páginas inspecionadas; não prova ausência em toda a internet.")
    if options["website_quality_filter"] == "opportunity":
        warnings.append("Oportunidade digital usa sinais técnicos verificáveis; a Kiara não classifica gosto visual como fato.")
        without_site = sum(item.get("source") == "google_maps" and item.get("public_data", {}).get("detail_inspected") is True
                           and item.get("public_data", {}).get("website_status") == "not_listed" for item in candidates)
        if without_site and len(results) < search["result_limit"]:
            warnings.append(f"{without_site} empresa(s) encontradas não têm site, uma oportunidade ainda maior. "
                            "Pesquise o mesmo nicho com \"sem site\" para vê-las.")
    if validation["unknown"]:
        warnings.append(f"{validation['unknown']} candidato(s) excluído(s) por falta de evidência para os filtros solicitados.")
    # Counted on the leads delivered (after the requested amount), not on every candidate checked.
    partial_count = sum(item.get("public_data", {}).get("lead_tier") in {"probable", "to_review"} for item in results)
    if partial_count:
        warnings.append(
            f"{partial_count} lead(s) aparecem como Provável ou A conferir: falta confirmar telefone, endereço ou critério. "
            "Confira a fonte antes de abordar."
        )
    if options["unsupported_criterion"]:
        warnings.append("O critério livre foi enviado à busca, mas não pôde ser comprovado automaticamente. Esses resultados não foram importados para o CRM.")
    short = len(results) < search["result_limit"]
    if short and any(item.get("public_data", {}).get("enrichment") == "unavailable" for item in candidates):
        warnings.append("Algumas páginas não permitiram enriquecimento; dados indisponíveis não foram inventados.")
    from .cdp_maps import maps_paused

    if short and "google_maps" in search["sources"] and maps_paused():
        warnings.append("A busca foi limitada por alguns minutos. Tente de novo em cerca de meia hora para completar a busca.")
    elif short and any(item.get("public_data", {}).get("provider") == "maps_public_index" for item in candidates):
        warnings.append("Nem todas as fichas responderam a tempo; trechos sem ficha comercial confirmada foram excluídos. Tente de novo em alguns minutos ou divida a busca por bairro ou cidade vizinha.")
    unverified_maps = sum(item.get("source") == "google_maps" and item.get("public_data", {}).get("detail_inspected") is not True for item in candidates)
    if short and unverified_maps:
        warnings.append(f"{unverified_maps} ficha(s) de negócio não puderam ser verificadas e foram excluídas. Tente novamente para consultar os detalhes públicos; contatos não confirmados não foram importados.")
    error = (failures[0] if len(set(failures)) == 1 else "provider_error") if len(failures) == len(tasks) else None
    logger.info("hunter.research.finished", extra={
        "candidate_count": len(candidates), "accepted_count": len(results),
        "excluded_count": validation["excluded"], "source_failures": len(failures), "error_code": error,
    })
    learned = {"tools": tally(asked, candidates, results), "terms": bio_terms(results, search),
               "skipped": sorted(f"{source}:{tool}" for source, tool in _SKIP_TOOLS.get())}
    return {"results": results, "validation": validation, "warnings": warnings, "error": error, "learning": learned}


def create_hunter_router(repository: HunterRepository, usage=None, learning=None, instagram=None) -> APIRouter:
    router = APIRouter(prefix="/v1/hunter", tags=["hunter"])

    async def run_leased_search(context: RequestContext, search_id: str) -> dict[str, Any]:
        leased = await repository.claim_work(context, search_id)
        if leased is None:
            return await repository.get(context, search_id)
        search = await repository.get(context, search_id)
        try:
            known = await repository.known_identities(context, search_id)
        except Exception as exc:  # noqa: BLE001 - skipping repeats is a bonus, never a reason to fail the search
            logger.warning("hunter.known_identities_unavailable", extra={"error_class": type(exc).__name__})
            known = set()
        try:
            lookup = None
            if instagram is not None and "instagram" in (search.get("sources") or []):
                try:  # the workspace's own connected Instagram confirms the profiles (official API)
                    lookup = await instagram.for_organization(context.organization_id)
                except Exception as exc:  # noqa: BLE001 - the public reading remains
                    logger.info("hunter.instagram_discovery.unavailable", extra={"error_class": type(exc).__name__})
            hints = await learning.search_hints(search) if learning is not None else None
            outcome = await execute_research(search, known, lookup, hints)
        except Exception as exc:  # noqa: BLE001 — the durable boundary must requeue unknown transient failures
            logger.warning("hunter.research.unexpected_error", extra={"error_class": type(exc).__name__})
            outcome = {"results": [], "error": "transient_worker_error", "validation": {},
                       "warnings": ["A execução foi interrompida e continuará automaticamente; nenhum contato foi perdido."]}
        if outcome["error"]:
            exhausted = await repository.retry_work(
                context, search_id, outcome["error"], leased["attempts"], leased["max_attempts"],
            )
            if not exhausted:
                current = await repository.get(context, search_id)
                current["warnings"] = [*current.get("warnings", []), *outcome["warnings"],
                    "As fontes limitaram temporariamente a consulta. A pesquisa permanece na fila e será retomada."]
                return current
        completed = await repository.finish(context, search_id, outcome["results"], outcome["error"],
                                            validation=outcome["validation"], warnings=outcome["warnings"])
        if not outcome["error"]:
            await repository.complete_work(context, search_id)
            if learning is not None:  # each search teaches which tools pay off and which words find good profiles
                await learning.record_search(context.organization_id, search, outcome.get("learning"))
        return completed

    @router.post("/instagram/import", status_code=201)
    async def import_instagram(payload: InstagramImport, context: RequestContext = Depends(authenticated_context)) -> dict[str, Any]:  # noqa: B008 — FastAPI dependency marker
        if context.role not in {"owner", "admin", "operator"}:
            raise ApiError(403, "insufficient_role", "Seu perfil não pode importar perfis.")
        results = parse_instagram_import(payload.profiles)
        search = await repository.create(context, SearchCreate(
            market=payload.market, query="Perfis do Instagram selecionados pelo usuário",
            sources=["instagram"], result_limit=len(results),
        ))
        await repository.claim_confirmation(context, search["id"])
        completed = await repository.finish(context, search["id"], results,
            validation={"checked": len(results), "accepted": len(results), "excluded": 0, "unknown": 0, "source_failures": 0},
            warnings=["Perfis e observações fornecidos pelo usuário. A Kiara não leu sua sessão do Instagram nem confirmou bio, telefone ou mensagens."],
        )
        await repository.complete_work(context, search["id"])
        return completed

    @router.post("/facebook/import", status_code=201)
    async def import_facebook(payload: FacebookImport, context: RequestContext = Depends(authenticated_context)) -> dict[str, Any]:  # noqa: B008 — FastAPI dependency marker
        if context.role not in {"owner", "admin", "operator"}:
            raise ApiError(403, "insufficient_role", "Seu perfil não pode importar páginas ou perfis.")
        results = parse_facebook_import(payload.profiles)
        search = await repository.create(context, SearchCreate(
            market=payload.market, query="Páginas do Facebook selecionadas pelo usuário",
            sources=["facebook"], result_limit=len(results),
        ))
        await repository.claim_confirmation(context, search["id"])
        completed = await repository.finish(context, search["id"], results,
            validation={"checked": len(results), "accepted": len(results), "excluded": 0, "unknown": 0, "source_failures": 0},
            warnings=["Páginas e observações fornecidas pelo usuário. A Kiara não leu sua sessão do Facebook nem confirmou dados, telefone ou mensagens."],
        )
        await repository.complete_work(context, search["id"])
        return completed

    @router.post("/searches", status_code=201)
    async def create_search(payload: SearchCreate, context: RequestContext = Depends(authenticated_context)) -> dict[str, Any]:  # noqa: B008 — FastAPI dependency marker
        return await repository.create(context, payload)

    @router.get("/searches")
    async def list_searches(context: RequestContext = Depends(authenticated_context)) -> dict[str, Any]:  # noqa: B008 — FastAPI dependency marker
        return {"items": await repository.list(context)}

    @router.get("/searches/{search_id}")
    async def get_search(search_id: str, context: RequestContext = Depends(authenticated_context)) -> dict[str, Any]:  # noqa: B008
        return await repository.get(context, search_id)

    @router.post("/searches/{search_id}/results/{result_id}/add-lead")
    async def add_result_to_leads(
        search_id: str,
        result_id: str,
        context: RequestContext = Depends(authenticated_context),  # noqa: B008
    ) -> dict[str, Any]:
        if context.role not in {"owner", "admin", "operator"}:
            raise ApiError(403, "insufficient_role", "Seu perfil não pode adicionar leads.")
        org = _uuid("organization", context.organization_id)
        sid = _uuid("hunter_search", search_id)
        rid = _uuid("hunter_result", result_id)
        async with repository.database._transaction(context.organization_id) as connection:
            search_row = await (await connection.execute(
                "SELECT * FROM hunter_searches WHERE organization_id=%s AND id=%s FOR UPDATE",
                (org, sid),
            )).fetchone()
            if not search_row:
                raise ApiError(404, "hunter_search_not_found", "A pesquisa selecionada não foi encontrada.")
            await repository._attach_options(connection, org, search_row)
            result_row = await (await connection.execute(
                "SELECT * FROM hunter_results WHERE organization_id=%s AND search_id=%s AND id=%s FOR UPDATE",
                (org, sid, rid),
            )).fetchone()
            if not result_row:
                raise ApiError(404, "hunter_result_not_found", "O resultado selecionado não foi encontrado.")
            result = repository._result(result_row)
            summary = await sync_hunter_results(
                connection, org, repository._search(search_row, []), [result], user_selected=True,
            )
            if summary["skipped"]:
                reason = result.get("public_data", {}).get("crm_skip_reason")
                message = (
                    "Esta publicação não representa um contato individual." if reason == "publication_not_contact"
                    else "A fonte deste resultado não possui uma identidade segura para criar o lead." if reason == "invalid_source_url"
                    else "Este resultado não tem todos os dados obrigatórios: nome/empresa, telefone ou WhatsApp, cidade/endereço comprovado e URL pública da fonte." if reason == "incomplete_lead"
                    else "Este contato está bloqueado ou não pode ser reativado."
                )
                raise ApiError(422, "hunter_result_not_eligible", message, {"reason": reason})
            pipeline_entry_id = result.get("public_data", {}).get("pipeline_entry_id")
            return {"added": True, "already_existed": bool(summary["existing"]), "pipeline_entry_id": pipeline_entry_id}

    @router.delete("/searches")
    async def clear_searches(context: RequestContext = Depends(authenticated_context)) -> dict[str, Any]:  # noqa: B008 — FastAPI dependency marker
        return {"deleted": await repository.clear(context), "pipeline_preserved": True}

    @router.post("/searches/{search_id}/confirm")
    async def confirm_search(search_id: str, request: Request,
                             idempotency_key: str = Header(min_length=8, max_length=200),
                             context: RequestContext = Depends(authenticated_context)) -> dict[str, Any]:  # noqa: B008 — FastAPI dependency marker
        del request, idempotency_key
        if usage is not None:  # the plan counts the leads asked for, once, when the search starts
            current = await repository.get(context, search_id)
            if current.get("status") == "pending_confirmation":
                await usage.consume(context, "leads", int(current.get("result_limit") or 30))
        if learning is not None:  # the workspace joins the learning registry (lessons from its searches)
            await learning.touch(context.organization_id)
        return await repository.claim_confirmation(context, search_id)

    @router.post("/searches/{search_id}/process")
    async def process_search(search_id: str, request: Request,
                             context: RequestContext = Depends(authenticated_context)) -> dict[str, Any]:  # noqa: B008
        del request
        return await run_leased_search(context, search_id)

    async def drain_one(worker_id: str) -> dict[str, Any]:
        """One queued search per minute tick: the weekly routine's searches (and any the browser left behind) finish
        even with nobody on the site. Searches being processed hold a lease, so nothing runs twice."""
        claimed = await repository.claim_next_global(worker_id)
        if not claimed:
            return {"processed": False}
        context, search_id = claimed
        result = await run_leased_search(context, search_id)
        return {"processed": True, "status": result["status"]}

    router.drain_one = drain_one  # type: ignore[attr-defined] - main.py runs it on the automation minute tick

    @router.get("/internal/drain")
    async def drain_queue(request: Request) -> dict[str, Any]:
        expected = os.getenv("KIARA_WORKER_TOKEN") or os.getenv("CRON_SECRET")
        supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not expected or not supplied or not hmac.compare_digest(supplied, expected):
            raise ApiError(401, "worker_unauthorized", "Worker não autorizado.")
        claimed = await repository.claim_next_global(request.state.correlation_id)
        if not claimed:
            return {"processed": False, "queue": "empty"}
        context, search_id = claimed
        result = await run_leased_search(context, search_id)
        return {"processed": True, "search_id": search_id, "status": result["status"]}

    return router
