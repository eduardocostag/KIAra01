"""Official WhatsApp (Meta Cloud API) costs: what each message costs the client and how Kiara keeps it low.

How Meta charges (per delivered message, rate card in force since Oct 1, 2026):
- service: Kiara's free-form answers inside the 24 h customer service window. 1,000 free per number per month,
  then a small fee (Brazil about R$ 0,035).
- utility / authentication templates: about the same small fee.
- marketing templates: about 9x more (Brazil about R$ 0,32). The only way to write to someone outside the 24 h window.
- free entry point: a customer who comes from a click-to-WhatsApp ad opens a window where every message is free.

So what saves money is avoiding marketing templates and needless messages. Kiara:
1. answers and follows up while the 24 h window is open (a free-form service message, never a template);
2. sends what it has to say in a step as one message, not several bubbles;
3. uses an approved template only to re-engage after the window closed, at most once per silence, and only if the
   client chose one;
4. shows the real numbers: Meta reports the category and whether each message was billed (webhook statuses).

Rates are reference values in BRL for the estimates on screen; the bill is always Meta's. They can be updated
without a deploy through KIARA_META_RATES_BRL (JSON, e.g. {"marketing": 0.3217}).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .adapters.postgres import PostgresRepository, _uuid

logger = logging.getLogger(__name__)

PROVIDER = "whatsapp_cloud"
SERVICE_WINDOW = timedelta(hours=24)
FREE_SERVICE_PER_MONTH = 1000
WINDOW_FOLLOWUP_LEAD = timedelta(hours=3)   # follow up this long before the free window closes
WINDOW_FOLLOWUP_MIN_GAP = timedelta(hours=2)  # ...but never sooner than this after Kiara's own last message
_DEFAULT_RATES = {"marketing": 0.3217, "utility": 0.035, "authentication": 0.035, "service": 0.035}
_TEMPLATE_NAME = re.compile(r"^[a-z0-9_]{1,512}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?$")


def rates() -> dict[str, float]:
    values = dict(_DEFAULT_RATES)
    try:
        override = json.loads(os.getenv("KIARA_META_RATES_BRL", "") or "{}")
    except ValueError:
        override = {}
    for key, value in (override.items() if isinstance(override, dict) else []):
        try:
            if key in values and 0 <= float(value) < 10:
                values[key] = float(value)
        except (ValueError, TypeError):
            continue
    return values


def rate_for(category: str) -> float:
    table = rates()
    category = (category or "service").lower()
    if category.startswith("marketing"):
        return table["marketing"]
    return table.get(category, table["service"])


# ---------------------------------------------------------------- the 24 h window

def window(last_inbound: datetime | None, now: datetime | None = None) -> dict[str, Any]:
    """Free-form messages (no template) are allowed only up to 24 h after the customer's last message."""
    now = now or datetime.now(UTC)
    if last_inbound is None:
        return {"open": False, "closes_at": None}
    closes = last_inbound + SERVICE_WINDOW
    return {"open": now < closes, "closes_at": closes}


async def last_inbound(connection, org, thread_uuid) -> datetime | None:
    row = await (await connection.execute(
        "SELECT max(sent_at) AS at FROM messages WHERE organization_id=%s AND thread_id=%s AND direction='inbound'",
        (org, thread_uuid))).fetchone()
    return row["at"] if row and row["at"] else None


def window_followup_due(last_inbound_at: datetime, last_outbound_at: datetime, now: datetime | None = None) -> bool:
    """Follow up while it is still free: a few hours before the 24 h window closes, if Kiara's last message was
    not just now. After that only a paid template can reach the customer."""
    now = now or datetime.now(UTC)
    closes = last_inbound_at + SERVICE_WINDOW
    return closes - WINDOW_FOLLOWUP_LEAD <= now < closes - timedelta(minutes=10) and now - last_outbound_at >= WINDOW_FOLLOWUP_MIN_GAP


# ---------------------------------------------------------------- templates (approved at Meta)

def render(template: dict[str, Any], name: str) -> str:
    first = (str(name or "").strip().split() or ["tudo bem"])[0][:40]
    return re.sub(r"\{\{\s*1\s*\}\}", first, str(template.get("body") or "")).strip()[:1024]


def template_payload(template: dict[str, Any], phone: str, name: str) -> dict[str, Any]:
    if not _TEMPLATE_NAME.fullmatch(str(template.get("name") or "")) or not _LANGUAGE.fullmatch(str(template.get("language") or "")):
        raise ValueError("Modelo inválido.")
    body: dict[str, Any] = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone, "type": "template",
                            "template": {"name": template["name"], "language": {"code": template["language"]}}}
    if int(template.get("params") or 0) >= 1:
        first = (str(name or "").strip().split() or ["tudo bem"])[0][:40]
        body["template"]["components"] = [{"type": "body", "parameters": [{"type": "text", "text": first}]}]
    return body


def send_template(credentials: dict[str, str], phone: str, template: dict[str, Any], name: str) -> str:
    from .whatsapp_cloud import graph, platform_settings
    result = graph("POST", f"{credentials['phone_number_id']}/messages", version=platform_settings()["graph_version"],
                   token=credentials["access_token"], body=template_payload(template, phone, name))
    messages = result.get("messages")
    identifier = messages[0].get("id") if isinstance(messages, list) and messages and isinstance(messages[0], dict) else None
    if not isinstance(identifier, str) or not identifier:
        raise RuntimeError("Recibo da Meta ausente.")
    return identifier


def parse_templates(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for item in (payload.get("data") or [])[:200]:
        if not isinstance(item, dict) or item.get("status") != "APPROVED":
            continue
        components = item.get("components") if isinstance(item.get("components"), list) else []
        if any(isinstance(c, dict) and c.get("type") == "HEADER" and c.get("format") not in {None, "TEXT"} for c in components):
            continue  # media headers need a file per send; not used for re-engagement
        body = next((str(c.get("text") or "") for c in components if isinstance(c, dict) and c.get("type") == "BODY"), "")
        if any(isinstance(c, dict) and c.get("type") == "HEADER" and "{{" in str(c.get("text") or "") for c in components):
            continue
        params = len(set(re.findall(r"\{\{\s*(\d+)\s*\}\}", body)))
        if params > 1 or not _TEMPLATE_NAME.fullmatch(str(item.get("name") or "")) or not _LANGUAGE.fullmatch(str(item.get("language") or "")):
            continue  # Kiara fills only {{1}} (the first name)
        items.append({"name": item["name"], "language": item["language"], "category": str(item.get("category") or "").lower(),
                      "body": body[:1024], "params": params})
    return items


SUGGESTED_TEMPLATES = {
    "retomada": {"name": "kiara_retomada", "category": "MARKETING",
                 "text": "Oi {{1}}! Passando para saber se ainda posso te ajudar com o que conversamos. É só responder esta mensagem.",
                 "example": "Ana"},
    "lembrete": {"name": "kiara_lembrete", "category": "UTILITY",
                 "text": "Oi {{1}}, seu atendimento continua aberto com a gente. Responda esta mensagem para seguirmos de onde paramos.",
                 "example": "Ana"},
}


# ---------------------------------------------------------------- usage records

async def record(connection, org, kind: str, *, message_id: str | None = None, category: str = "", pricing_type: str = "",
                 billable: bool = False, amount: int = 1) -> None:
    """Best effort (savepoint): before migration 0040 or on any error the message flow is never affected."""
    if amount <= 0:
        return
    try:
        async with connection.transaction():
            if kind == "message":
                await connection.execute(
                    """INSERT INTO whatsapp_cost_events(organization_id,kind,message_id,category,pricing_type,billable)
                       VALUES(%s,'message',%s,%s,%s,%s) ON CONFLICT (organization_id,message_id) WHERE kind='message' AND message_id IS NOT NULL
                       DO UPDATE SET category=EXCLUDED.category,pricing_type=EXCLUDED.pricing_type,billable=EXCLUDED.billable""",
                    (org, message_id[:250] if message_id else None, category[:40], pricing_type[:40], billable))
            else:
                await connection.execute(
                    "INSERT INTO whatsapp_cost_events(organization_id,kind,message_id,category,amount) VALUES(%s,%s,%s,%s,%s)",
                    (org, kind, message_id[:250] if message_id else None, category[:40], min(int(amount), 1000)))
    except Exception:  # noqa: BLE001
        logger.debug("whatsapp_costs.record_skipped", exc_info=True)


def status_events(payload: dict[str, Any], phone_number_id: str) -> list[dict[str, Any]]:
    """Pricing Meta reports in the status events (sent/delivered/read) of the client's own messages."""
    events = []
    for entry in (payload.get("entry") or [])[:50]:
        for change in ((entry or {}).get("changes") or [])[:50]:
            value = (change or {}).get("value") or {}
            if change.get("field") != "messages" or str((value.get("metadata") or {}).get("phone_number_id", "")) != phone_number_id:
                continue
            for status in (value.get("statuses") or [])[:200]:
                pricing = status.get("pricing") if isinstance(status, dict) and isinstance(status.get("pricing"), dict) else None
                if not pricing or not isinstance(status.get("id"), str):
                    continue
                events.append({"message_id": status["id"][:250], "category": str(pricing.get("category") or "")[:40],
                               "pricing_type": str(pricing.get("type") or "")[:40], "billable": pricing.get("billable") is True})
    return events


def month_start(now: datetime | None = None) -> datetime:
    now = (now or datetime.now(UTC)).astimezone(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Month numbers from the grouped events: real cost, what was free and the estimated saving."""
    table = rates()
    counts = {"paid": 0, "free_service": 0, "free_entry_point": 0, "merged": 0, "window_followups": 0, "templates": 0}
    by_category: dict[str, dict[str, Any]] = {}
    cost = saved = 0.0
    for row in rows:
        amount = int(row.get("n") or 0)
        kind, category, pricing_type = row.get("kind"), str(row.get("category") or "service"), str(row.get("pricing_type") or "")
        if kind == "message":
            slot = by_category.setdefault(category, {"messages": 0, "paid": 0, "cost": 0.0})
            slot["messages"] += amount
            if row.get("billable"):
                counts["paid"] += amount
                slot["paid"] += amount
                slot["cost"] += amount * rate_for(category)
                cost += amount * rate_for(category)
            elif pricing_type == "free_customer_service":
                counts["free_service"] += amount
                saved += amount * table["service"]
            elif pricing_type == "free_entry_point":
                counts["free_entry_point"] += amount
                saved += amount * rate_for(category)
        elif kind == "merged":
            counts["merged"] += amount
            saved += amount * table["service"]
        elif kind == "window_followup":
            counts["window_followups"] += amount
            saved += amount * max(0.0, table["marketing"] - table["service"])
        elif kind == "template":
            counts["templates"] += amount
    without = cost + saved
    return {**counts, "cost": round(cost, 2), "saved": round(saved, 2), "without_kiara": round(without, 2),
            "saved_percent": round(100 * saved / without) if without > 0 else 0,
            "free_service_limit": FREE_SERVICE_PER_MONTH, "free_service_left": max(0, FREE_SERVICE_PER_MONTH - counts["free_service"] - by_category.get("service", {}).get("paid", 0)),
            "by_category": {key: {**value, "cost": round(value["cost"], 2)} for key, value in by_category.items()},
            "rates": table, "currency": "BRL"}


# ---------------------------------------------------------------- API

class SuggestedTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(pattern=r"^(retomada|lembrete)$")


class WhatsAppCostService:
    def __init__(self, postgres: PostgresRepository | None, integrations=None, graph_call=None):
        self.postgres, self.integrations = postgres, integrations
        self._graph = graph_call

    def graph(self, *args, **kwargs):
        if self._graph is not None:
            return self._graph(*args, **kwargs)
        from .whatsapp_cloud import graph
        return graph(*args, **kwargs)

    async def _credentials(self, organization_id: str) -> dict[str, str]:
        credentials = await self.integrations.credentials_for(organization_id, PROVIDER) if self.integrations else None
        if not credentials:
            raise ApiError(409, "whatsapp_official_required", "Conecte o WhatsApp oficial da Meta primeiro.")
        return credentials

    async def costs(self, context: RequestContext) -> dict[str, Any]:
        if self.postgres is None:
            raise ApiError(503, "database_not_configured", "Banco de dados não configurado.")
        org = _uuid("organization", context.organization_id)
        start = month_start()
        try:
            async with self.postgres._transaction(context.organization_id) as connection:
                rows = await (await connection.execute(
                    """SELECT kind,category,pricing_type,billable,sum(amount) AS n FROM whatsapp_cost_events
                       WHERE organization_id=%s AND created_at >= %s GROUP BY 1,2,3,4""", (org, start))).fetchall()
                windows = await (await connection.execute(
                    """SELECT count(*) FILTER (WHERE last_in > now() - interval '24 hours') AS open,
                              count(*) FILTER (WHERE last_in > now() - interval '24 hours' AND last_in <= now() - interval '20 hours') AS closing
                       FROM (SELECT t.id, max(m.sent_at) AS last_in FROM conversation_threads t
                             JOIN messages m ON m.organization_id=t.organization_id AND m.thread_id=t.id AND m.direction='inbound'
                             WHERE t.organization_id=%s AND t.channel='whatsapp' AND m.sent_at > now() - interval '24 hours'
                             GROUP BY t.id) recent""", (org,))).fetchone()
        except Exception:  # noqa: BLE001 - before migration 0040: empty month
            rows, windows = [], None
        result = summarize([dict(row) for row in rows])
        result["open_windows"] = int((windows or {}).get("open") or 0)
        result["closing_windows"] = int((windows or {}).get("closing") or 0)
        result["month"] = start.strftime("%Y-%m")
        return result

    async def templates(self, context: RequestContext) -> dict[str, Any]:
        from .whatsapp_cloud import GraphError, platform_settings
        credentials = await self._credentials(context.organization_id)
        try:
            payload = await asyncio.to_thread(self.graph, "GET", f"{credentials['waba_id']}/message_templates",
                                              version=platform_settings()["graph_version"], token=credentials["access_token"],
                                              params={"fields": "name,language,category,status,components", "limit": 200})
        except GraphError as error:
            raise ApiError(502, "whatsapp_templates_failed", f"A Meta não devolveu os modelos: {error}") from None
        return {"items": parse_templates(payload)}

    async def create_suggested(self, context: RequestContext, body: SuggestedTemplate) -> dict[str, Any]:
        """Submits a ready-made template to Meta's review (usually minutes). Only owner/admin."""
        from .whatsapp_cloud import GraphError, platform_settings
        if context.role not in {"owner", "admin"}:
            raise ApiError(403, "insufficient_permission", "Somente owner ou admin criam modelos.")
        credentials = await self._credentials(context.organization_id)
        suggestion = SUGGESTED_TEMPLATES[body.kind]
        try:
            result = await asyncio.to_thread(self.graph, "POST", f"{credentials['waba_id']}/message_templates",
                                             version=platform_settings()["graph_version"], token=credentials["access_token"],
                                             body={"name": suggestion["name"], "language": "pt_BR", "category": suggestion["category"],
                                                   "components": [{"type": "BODY", "text": suggestion["text"],
                                                                   "example": {"body_text": [[suggestion["example"]]]}}]})
        except GraphError as error:
            raise ApiError(422, "whatsapp_template_refused", f"A Meta não aceitou o modelo: {error}") from None
        return {"name": suggestion["name"], "status": str(result.get("status") or "PENDING")}


def create_whatsapp_costs_router(service: WhatsAppCostService) -> APIRouter:
    router = APIRouter(prefix="/v1/whatsapp-official", tags=["whatsapp-official"])

    @router.get("/costs")
    async def costs(response: Response, context: Annotated[RequestContext, Depends(authenticated_context)]):
        response.headers["Cache-Control"] = "no-store, private"
        return await service.costs(context)

    @router.get("/templates")
    async def templates(response: Response, context: Annotated[RequestContext, Depends(authenticated_context)]):
        response.headers["Cache-Control"] = "no-store, private"
        return await service.templates(context)

    @router.post("/templates/suggested")
    async def suggested(body: SuggestedTemplate, response: Response, context: Annotated[RequestContext, Depends(authenticated_context)]):
        response.headers["Cache-Control"] = "no-store, private"
        return await service.create_suggested(context, body)

    return router
