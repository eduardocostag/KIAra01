"""KIARA WhatsApp → Campanhas: one Meta-approved template sent to a group of contacts, with a report.

Who can receive (Meta's rules and good practice, so the number keeps a good quality rating):
- only contacts who already wrote to the business on WhatsApp (an inbound message in the inbox);
- never someone who opted out, is blocked or deleted, re-checked right before each send;
- at most one campaign per contact every 7 days, and up to 1,000 people per campaign.

Sending runs in small batches: the first one right after the client approves, the rest on the minute worker
(KIARA_WORKER_TOKEN tick). Three failures in a row with no success pause the campaign with Meta's reason, so a
problem (a paused template, a spam limit) never burns the whole list. Meta's status webhooks move each person
to delivered / read / failed; "replied" is any message from that person after the send. Replies land in the
same inbox, where Kiara (or the team) answers as usual.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .whatsapp_costs import PROVIDER, rate_for

logger = logging.getLogger(__name__)

MAX_RECIPIENTS = 1000
COOLDOWN_DAYS = 7
BATCH = 40
FAILURES_TO_PAUSE = 3
STAGES = ("new", "contacted", "qualified", "opportunity", "won", "lost")
STAGE_LABELS = {"new": "Novos", "contacted": "Em contato", "qualified": "Qualificados", "opportunity": "Oportunidades",
                "won": "Clientes", "lost": "Perdidos"}
Stage = Literal["new", "contacted", "qualified", "opportunity", "won", "lost"]

AUDIENCE = f"""
SELECT DISTINCT ON (c.id) c.id AS consumer_id, t.id AS thread_id, t.provider_thread_id AS phone,
       coalesce(c.display_name, '') AS name
  FROM conversation_threads t
  JOIN consumers c ON c.organization_id = t.organization_id AND c.id = t.consumer_id
  LEFT JOIN pipeline_entries p ON p.organization_id = c.organization_id AND p.consumer_id = c.id
 WHERE t.organization_id = %(org)s AND t.channel = 'whatsapp' AND t.status <> 'blocked'
   AND c.consent_status NOT IN ('opted_out', 'revoked') AND c.lifecycle_status = 'active'
   AND coalesce(p.stage, 'new') = ANY(%(stages)s)
   AND t.provider_thread_id ~ '^[0-9]{{8,15}}$'
   AND EXISTS (SELECT 1 FROM messages m WHERE m.organization_id = t.organization_id AND m.thread_id = t.id
                AND m.direction = 'inbound')
   AND NOT EXISTS (SELECT 1 FROM whatsapp_broadcast_recipients r
                    WHERE r.organization_id = t.organization_id AND r.consumer_id = c.id AND r.status <> 'skipped'
                      AND r.created_at > now() - interval '{COOLDOWN_DAYS} days')
 ORDER BY c.id, t.last_message_at DESC NULLS LAST
"""

REPORT = """
SELECT b.id, b.name, b.template, b.audience, b.status, b.reason, b.created_at,
       count(r.consumer_id) AS total,
       count(*) FILTER (WHERE r.status IN ('sent', 'delivered', 'read')) AS sent,
       count(*) FILTER (WHERE r.status IN ('delivered', 'read')) AS delivered,
       count(*) FILTER (WHERE r.status = 'read') AS read,
       count(*) FILTER (WHERE r.status = 'failed') AS failed,
       count(*) FILTER (WHERE r.status IN ('pending', 'sending')) AS pending,
       count(*) FILTER (WHERE r.sent_at IS NOT NULL AND EXISTS (
           SELECT 1 FROM messages m WHERE m.organization_id = r.organization_id AND m.thread_id = r.thread_id
              AND m.direction = 'inbound' AND m.sent_at > r.sent_at)) AS replied
  FROM whatsapp_broadcasts b
  LEFT JOIN whatsapp_broadcast_recipients r ON r.organization_id = b.organization_id AND r.broadcast_id = b.id
 WHERE b.organization_id = %s {extra}
 GROUP BY b.organization_id, b.id
 ORDER BY b.created_at DESC
 LIMIT 30
"""


class Audience(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stages: list[Stage] = Field(min_length=1, max_length=6)


class PreviewRequest(Audience):
    category: Literal["marketing", "utility", "authentication"] = "marketing"


class TemplateChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=512)
    language: str = Field(min_length=2, max_length=10)


class BroadcastCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    template: TemplateChoice
    audience: Audience


def status_updates(payload: dict[str, Any], phone_number_id: str) -> list[dict[str, str]]:
    """Every sent / delivered / read / failed status Meta reports for the client's own messages."""
    updates = []
    for entry in (payload.get("entry") or [])[:50]:
        for change in ((entry or {}).get("changes") or [])[:50]:
            value = (change or {}).get("value") or {}
            if change.get("field") != "messages" or str((value.get("metadata") or {}).get("phone_number_id", "")) != phone_number_id:
                continue
            for status in (value.get("statuses") or [])[:200]:
                if not isinstance(status, dict) or not isinstance(status.get("id"), str):
                    continue
                state = str(status.get("status") or "")
                if state not in {"delivered", "read", "failed"}:
                    continue
                errors = status.get("errors") if isinstance(status.get("errors"), list) else []
                reason = str((errors[0] or {}).get("title") or "") if errors and isinstance(errors[0], dict) else ""
                updates.append({"message_id": status["id"][:250], "status": state, "error": reason[:300]})
    return updates


async def apply_status_updates(connection, org, updates: list[dict[str, str]]) -> None:
    """Moves each person forward only (sent → delivered → read); failed only before it was read."""
    if not updates:
        return
    try:
        async with connection.transaction():
            for update in updates:
                allowed = {"delivered": ["sending", "sent"], "read": ["sending", "sent", "delivered"],
                           "failed": ["sending", "sent", "delivered"]}[update["status"]]
                await connection.execute(
                    """UPDATE whatsapp_broadcast_recipients SET status=%s, error=%s, updated_at=now()
                        WHERE organization_id=%s AND message_id=%s AND status = ANY(%s)""",
                    (update["status"], update["error"], org, update["message_id"], allowed))
    except Exception:
        logger.debug("whatsapp_broadcast.status_skipped", exc_info=True)


def _send(credentials: dict[str, str], phone: str, template: dict[str, Any], name: str) -> str:
    from .whatsapp_costs import send_template
    return send_template(credentials, phone, template, name)


def _iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _summary(row: dict[str, Any]) -> dict[str, Any]:
    template = row["template"] or {}
    total = int(row["total"] or 0)
    return {"id": str(row["id"]), "name": row["name"], "status": row["status"], "reason": row["reason"],
            "created_at": _iso(row["created_at"]),
            "template": {"name": template.get("name", ""), "body": template.get("body", ""), "category": template.get("category", "")},
            "stages": [STAGE_LABELS.get(stage, stage) for stage in (row["audience"] or {}).get("stages", [])],
            "total": total, "sent": int(row["sent"] or 0), "delivered": int(row["delivered"] or 0), "read": int(row["read"] or 0),
            "replied": int(row["replied"] or 0), "failed": int(row["failed"] or 0), "pending": int(row["pending"] or 0),
            "cost": round(int(row["sent"] or 0) * rate_for(str(template.get("category") or "marketing")), 2)}


class BroadcastService:
    def __init__(self, postgres: PostgresRepository | None, integrations=None, *, templates=None, send=None):
        self.postgres, self.integrations = postgres, integrations
        self._templates = templates  # async (context) -> list of approved templates; tests pass a fake
        self._send = send or _send

    def _db(self) -> PostgresRepository:
        if self.postgres is None:
            raise ApiError(503, "database_not_configured", "Banco de dados não configurado.")
        return self.postgres

    async def _credentials(self, organization_id: str) -> dict[str, str] | None:
        return await self.integrations.credentials_for(organization_id, PROVIDER) if self.integrations else None

    async def _approved(self, context: RequestContext) -> list[dict[str, Any]]:
        if self._templates is not None:
            return await self._templates(context)
        from .whatsapp_costs import WhatsAppCostService
        return (await WhatsAppCostService(self.postgres, self.integrations).templates(context))["items"]

    @staticmethod
    def _editor(context: RequestContext) -> None:
        if context.role not in {"owner", "admin"}:
            raise ApiError(403, "insufficient_permission", "Somente owner ou admin enviam campanhas.")

    async def preview(self, context: RequestContext, audience: Audience, category: str = "marketing") -> dict[str, Any]:
        org = _uuid("organization", context.organization_id)
        async with self._db()._transaction(context.organization_id) as connection:
            rows = await (await connection.execute(AUDIENCE + " LIMIT %(limit)s",
                                                   {"org": org, "stages": list(audience.stages), "limit": MAX_RECIPIENTS + 1})).fetchall()
        count = min(len(rows), MAX_RECIPIENTS)
        return {"count": count, "over_limit": len(rows) > MAX_RECIPIENTS, "limit": MAX_RECIPIENTS,
                "sample": [str(row["name"] or "").split(" ")[0] for row in rows[:5] if row["name"]],
                "cost": round(count * rate_for(category), 2), "cooldown_days": COOLDOWN_DAYS}

    async def list(self, organization_id: str) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._db()._transaction(organization_id) as connection:
            rows = await (await connection.execute(REPORT.format(extra=""), (org,))).fetchall()
        return {"items": [_summary(dict(row)) for row in rows], "stages": STAGE_LABELS,
                "limit": MAX_RECIPIENTS, "cooldown_days": COOLDOWN_DAYS}

    async def get(self, organization_id: str, broadcast_id: UUID) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._db()._transaction(organization_id) as connection:
            row = await (await connection.execute(REPORT.format(extra="AND b.id = %s"), (org, broadcast_id))).fetchone()
            if not row:
                raise ApiError(404, "broadcast_not_found", "Campanha não encontrada.")
            people = await (await connection.execute(
                """SELECT r.name, r.phone, r.status, r.error, r.sent_at, r.thread_id,
                          EXISTS (SELECT 1 FROM messages m WHERE m.organization_id = r.organization_id AND m.thread_id = r.thread_id
                                   AND m.direction = 'inbound' AND r.sent_at IS NOT NULL AND m.sent_at > r.sent_at) AS replied
                     FROM whatsapp_broadcast_recipients r WHERE r.organization_id=%s AND r.broadcast_id=%s
                    ORDER BY r.sent_at DESC NULLS LAST, r.name LIMIT 1000""", (org, broadcast_id))).fetchall()
        return {**_summary(dict(row)), "recipients": [
            {"name": person["name"] or "Sem nome", "phone_end": person["phone"][-4:], "status": person["status"],
             "error": person["error"], "replied": bool(person["replied"]), "thread_id": str(person["thread_id"])}
            for person in people]}

    async def create(self, context: RequestContext, body: BroadcastCreate) -> dict[str, Any]:
        self._editor(context)
        if not await self._credentials(context.organization_id):
            raise ApiError(409, "whatsapp_official_required", "Conecte o WhatsApp oficial da Meta primeiro.")
        template = next((item for item in await self._approved(context)
                         if item["name"] == body.template.name and item["language"] == body.template.language), None)
        if template is None:
            raise ApiError(422, "template_not_approved", "Esse modelo não está aprovado pela Meta. Escolha outro.")
        org = _uuid("organization", context.organization_id)
        async with self._db()._transaction(context.organization_id) as connection:
            people = await (await connection.execute(AUDIENCE + " LIMIT %(limit)s",
                                                     {"org": org, "stages": list(body.audience.stages), "limit": MAX_RECIPIENTS})).fetchall()
            if not people:
                raise ApiError(422, "broadcast_empty", "Ninguém desse grupo pode receber agora. Escolha outras etapas.")
            created = await (await connection.execute(
                """INSERT INTO whatsapp_broadcasts(organization_id,name,template,audience,created_by)
                   VALUES (%s,%s,%s,%s,%s) RETURNING id""",
                (org, body.name.strip(), _json(template), _json({"stages": list(body.audience.stages)}),
                 _uuid_or_none(context.user_id)))).fetchone()
            broadcast_id = created["id"]
            for person in people:
                await connection.execute(
                    """INSERT INTO whatsapp_broadcast_recipients(organization_id,broadcast_id,consumer_id,thread_id,phone,name)
                       VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (org, broadcast_id, person["consumer_id"], person["thread_id"], person["phone"], str(person["name"] or "")[:120]))
            await connection.execute(
                "INSERT INTO whatsapp_broadcast_watch(organization_id) VALUES (%s) ON CONFLICT (organization_id) DO UPDATE SET updated_at=now()",
                (org,))
        await self.process_organization(context.organization_id, budget=18)  # the first batch right away
        return await self.get(context.organization_id, broadcast_id)

    async def set_status(self, context: RequestContext, broadcast_id: UUID, action: Literal["cancel", "resume"]) -> dict[str, Any]:
        self._editor(context)
        org = _uuid("organization", context.organization_id)
        async with self._db()._transaction(context.organization_id) as connection:
            if action == "cancel":
                row = await (await connection.execute(
                    """UPDATE whatsapp_broadcasts SET status='cancelled', updated_at=now()
                        WHERE organization_id=%s AND id=%s AND status IN ('sending','paused') RETURNING id""", (org, broadcast_id))).fetchone()
                if row:
                    await connection.execute(
                        """UPDATE whatsapp_broadcast_recipients SET status='skipped', updated_at=now()
                            WHERE organization_id=%s AND broadcast_id=%s AND status='pending'""", (org, broadcast_id))
            else:
                row = await (await connection.execute(
                    """UPDATE whatsapp_broadcasts SET status='sending', reason='', updated_at=now()
                        WHERE organization_id=%s AND id=%s AND status='paused' RETURNING id""", (org, broadcast_id))).fetchone()
                if row:
                    await connection.execute(
                        "INSERT INTO whatsapp_broadcast_watch(organization_id) VALUES (%s) ON CONFLICT (organization_id) DO UPDATE SET updated_at=now()",
                        (org,))
            if not row:
                raise ApiError(409, "broadcast_not_changeable", "Esta campanha não pode mais ser alterada.")
        return await self.get(context.organization_id, broadcast_id)

    async def _pause(self, organization_id: str, broadcast_id: Any, reason: str) -> None:
        org = _uuid("organization", organization_id)
        async with self._db()._transaction(organization_id) as connection:
            await connection.execute(
                """UPDATE whatsapp_broadcasts SET status='paused', reason=%s, updated_at=now()
                    WHERE organization_id=%s AND id=%s AND status='sending'""", (reason[:300], org, broadcast_id))

    async def process_organization(self, organization_id: str, *, budget: float = 30.0) -> dict[str, int]:
        """Sends the next batches of this workspace's campaigns until the time budget ends."""
        deadline = time.monotonic() + budget
        org = _uuid("organization", organization_id)
        totals = {"sent": 0, "failed": 0, "skipped": 0}
        credentials = await self._credentials(organization_id)
        db = self._db()
        while time.monotonic() < deadline - 2:
            async with db._transaction(organization_id) as connection:
                broadcast = await (await connection.execute(
                    """SELECT id, template FROM whatsapp_broadcasts WHERE organization_id=%s AND status='sending'
                        ORDER BY created_at LIMIT 1""", (org,))).fetchone()
                if broadcast is None:
                    await connection.execute("DELETE FROM whatsapp_broadcast_watch WHERE organization_id=%s", (org,))
                    break
                if not credentials:
                    await connection.execute(
                        """UPDATE whatsapp_broadcasts SET status='paused', reason=%s, updated_at=now()
                            WHERE organization_id=%s AND status='sending'""",
                        ("O WhatsApp oficial está desconectado. Conecte de novo e continue a campanha.", org))
                    break
                # Re-checked right before sending: whoever opted out or was blocked since the campaign started is skipped.
                await connection.execute(
                    """UPDATE whatsapp_broadcast_recipients r SET status='skipped', error='Pediu para não receber mensagens', updated_at=now()
                         FROM consumers c, conversation_threads t
                        WHERE r.organization_id=%s AND r.broadcast_id=%s AND r.status='pending'
                          AND c.organization_id=r.organization_id AND c.id=r.consumer_id
                          AND t.organization_id=r.organization_id AND t.id=r.thread_id
                          AND (c.consent_status IN ('opted_out','revoked') OR c.lifecycle_status<>'active' OR t.status='blocked')""",
                    (org, broadcast["id"]))
                batch = await (await connection.execute(
                    """UPDATE whatsapp_broadcast_recipients SET status='sending', updated_at=now()
                        WHERE (organization_id, broadcast_id, consumer_id) IN (
                              SELECT organization_id, broadcast_id, consumer_id FROM whatsapp_broadcast_recipients
                               WHERE organization_id=%s AND broadcast_id=%s AND status='pending'
                               ORDER BY created_at LIMIT %s FOR UPDATE SKIP LOCKED)
                        RETURNING consumer_id, thread_id, phone, name""", (org, broadcast["id"], BATCH))).fetchall()
                if not batch:
                    await connection.execute(
                        """UPDATE whatsapp_broadcasts SET status='done', updated_at=now()
                            WHERE organization_id=%s AND id=%s AND NOT EXISTS (
                                  SELECT 1 FROM whatsapp_broadcast_recipients WHERE organization_id=%s AND broadcast_id=%s
                                     AND status IN ('pending','sending'))""", (org, broadcast["id"], org, broadcast["id"]))
                    continue
            template = broadcast["template"]
            failures, paused = 0, False
            for index, person in enumerate(batch):
                if paused or time.monotonic() > deadline:
                    await self._release(organization_id, broadcast["id"], [row["consumer_id"] for row in batch[index:]])
                    break
                try:
                    receipt = await asyncio.to_thread(self._send, credentials, person["phone"], template, person["name"])
                except Exception as error:  # noqa: BLE001 - Meta's reason is kept for the report
                    failures += 1
                    totals["failed"] += 1
                    await self._result(organization_id, broadcast["id"], person, None, str(error)[:300], template)
                    if failures >= FAILURES_TO_PAUSE:
                        paused = True
                        await self._pause(organization_id, broadcast["id"],
                                          f"Pausada depois de {failures} falhas seguidas da Meta: {str(error)[:200]}")
                    continue
                failures = 0
                totals["sent"] += 1
                await self._result(organization_id, broadcast["id"], person, receipt, "", template)
            if paused:
                break
        return totals

    async def _release(self, organization_id: str, broadcast_id: Any, consumers: list[Any]) -> None:
        if not consumers:
            return
        org = _uuid("organization", organization_id)
        async with self._db()._transaction(organization_id) as connection:
            await connection.execute(
                """UPDATE whatsapp_broadcast_recipients SET status='pending', updated_at=now()
                    WHERE organization_id=%s AND broadcast_id=%s AND consumer_id = ANY(%s) AND status='sending'""",
                (org, broadcast_id, consumers))

    async def _result(self, organization_id: str, broadcast_id: Any, person: dict[str, Any], receipt: str | None,
                      error: str, template: dict[str, Any]) -> None:
        from .unified_inbox import ingest_message
        from .whatsapp_costs import record, render
        org = _uuid("organization", organization_id)
        async with self._db()._transaction(organization_id) as connection:
            await connection.execute(
                """UPDATE whatsapp_broadcast_recipients SET status=%s, message_id=%s, error=%s,
                          sent_at=CASE WHEN %s THEN now() ELSE sent_at END, updated_at=now()
                    WHERE organization_id=%s AND broadcast_id=%s AND consumer_id=%s""",
                ("sent" if receipt else "failed", receipt, error, bool(receipt), org, broadcast_id, person["consumer_id"]))
            if receipt:  # the message shows in the conversation, like any other one the business sent
                await record(connection, org, "template", message_id=receipt, category=str(template.get("category") or ""))
                await ingest_message(connection, organization_id, channel="whatsapp", identity=person["phone"], external_id=receipt,
                                     text=render(template, person["name"]) or template.get("name", ""),
                                     occurred_at=datetime.now(UTC), direction="outbound")

    async def tick(self, budget: float = 35.0) -> dict[str, int]:
        """Minute worker: every workspace with a campaign still sending (cross-tenant index), oldest served first."""
        if self.postgres is None:
            return {"organizations": 0}
        try:
            async with await self.postgres._connect() as connection, connection.transaction():
                rows = await (await connection.execute(
                    "SELECT organization_id FROM whatsapp_broadcast_watch ORDER BY updated_at LIMIT 200")).fetchall()
        except Exception:  # noqa: BLE001 - before migration 0065
            return {"organizations": 0}
        deadline = time.monotonic() + budget
        totals = {"organizations": 0, "sent": 0, "failed": 0}
        for row in rows:
            remaining = deadline - time.monotonic()
            if remaining < 4:
                break
            organization_id = str(row["organization_id"])
            try:
                result = await self.process_organization(organization_id, budget=min(remaining, 20))
            except Exception:
                logger.warning("whatsapp_broadcast.organization_failed", exc_info=True)
                result = {"sent": 0, "failed": 0}
            totals["organizations"] += 1
            totals["sent"] += result["sent"]
            totals["failed"] += result["failed"]
            try:
                async with await self.postgres._connect() as connection, connection.transaction():
                    await connection.execute("UPDATE whatsapp_broadcast_watch SET updated_at=now() WHERE organization_id=%s",
                                             (row["organization_id"],))
            except Exception:
                logger.debug("whatsapp_broadcast.rotation_skipped", exc_info=True)
        return totals


def _json(value: Any):
    from psycopg.types.json import Jsonb
    return Jsonb(value)


def _uuid_or_none(value: Any) -> UUID | None:
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


Member = Annotated[RequestContext, Depends(authenticated_context)]


def create_broadcast_router(service: BroadcastService) -> APIRouter:
    router = APIRouter(prefix="/v1/whatsapp-web/broadcasts", tags=["whatsapp-broadcasts"])

    @router.get("")
    async def items(response: Response, context: Member) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store, private"
        return await service.list(context.organization_id)

    @router.post("/preview")
    async def preview(body: PreviewRequest, response: Response, context: Member) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store, private"
        return await service.preview(context, body, body.category)

    @router.post("", status_code=201)
    async def create(body: BroadcastCreate, response: Response, context: Member) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store, private"
        return await service.create(context, body)

    @router.get("/{broadcast_id}")
    async def read(broadcast_id: UUID, response: Response, context: Member) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store, private"
        return await service.get(context.organization_id, broadcast_id)

    @router.post("/{broadcast_id}/cancel")
    async def cancel(broadcast_id: UUID, context: Member) -> dict[str, Any]:
        return await service.set_status(context, broadcast_id, "cancel")

    @router.post("/{broadcast_id}/resume")
    async def resume(broadcast_id: UUID, context: Member) -> dict[str, Any]:
        return await service.set_status(context, broadcast_id, "resume")

    return router
