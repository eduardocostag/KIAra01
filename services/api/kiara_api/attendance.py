"""Kiara Atendimento: WhatsApp service flows built in the visual editor, run per conversation.

Customer messages reach the engine two ways:
  * official WhatsApp (Meta Cloud API): right from the webhook, so the answer goes out in seconds;
  * WhatsApp linked by QR Code (OpenWA on the Kiara server): after each sync of the worker tick.
The worker tick (every minute) also catches anything missed and the "no answer" timeouts.
Replies go out through the unified inbox (same anti-ban rules, outbox and history as every other reply).
While a workspace has an active flow, the flow owns its conversations: the SDR stops drafting replies there.
"""
from __future__ import annotations

import asyncio
import hmac
import logging
import os
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import attendance_engine as engine
from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

logger = logging.getLogger(__name__)

PENDING_WINDOW_MINUTES = 30   # older customer messages are history, never answered by a flow
LEASE_SECONDS = 120
QUIET_SECONDS = 5.0           # wait this long without new messages before answering (people write in bursts)
MEDIA_GRACE_SECONDS = 25      # a voice note or photo just stored is still being understood by its webhook
MEDIA_PLACEHOLDERS = {"[áudio]", "[imagem]"}
TICK_BUDGET_SECONDS = 40
MAX_THREADS_PER_PASS = 15
EDITORS = {"owner", "admin", "operator"}
ACTIVATORS = {"owner", "admin"}


# ---------------------------------------------------------------- payloads

class FlowNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,60}$")
    type: str
    x: float = Field(ge=-100_000, le=100_000)
    y: float = Field(ge=-100_000, le=100_000)
    config: dict[str, Any] = Field(default_factory=dict)

    @field_validator("type")
    @classmethod
    def known(cls, value: str) -> str:
        if value not in engine.KINDS:
            raise ValueError("Bloco desconhecido.")
        return value


class FlowEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,60}$")
    to: str = Field(pattern=r"^[A-Za-z0-9_-]{1,60}$")
    port: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,60}$")
    from_: str = Field(alias="from", pattern=r"^[A-Za-z0-9_-]{1,60}$")


class FlowDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: list[FlowNode] = Field(max_length=120)
    edges: list[FlowEdge] = Field(max_length=300)

    def as_dict(self) -> dict[str, Any]:
        return {"nodes": [node.model_dump() for node in self.nodes],
                "edges": [{"id": edge.id, "from": edge.from_, "to": edge.to, **({"port": edge.port} if edge.port else {})} for edge in self.edges]}


class FlowSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    definition: FlowDefinition
    enabled: bool = False


class Queue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)


class Hours(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5], max_length=7)
    start: str = Field(default="08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(default="18:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    queues: list[Queue] = Field(default_factory=list, max_length=20)
    hours: Hours = Field(default_factory=Hours)


class SimulatedLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direction: Literal["inbound", "outbound"]
    body: str = Field(max_length=4000)


class Simulation(BaseModel):
    """A test conversation kept by the browser: nothing is stored and nothing reaches WhatsApp."""
    model_config = ConfigDict(extra="forbid")
    definition: FlowDefinition
    state: dict[str, Any] | None = None
    text: str = Field(default="", max_length=2000)
    timeout: bool = False
    history: list[SimulatedLine] = Field(default_factory=list, max_length=60)
    name: str = Field(default="Cliente teste", max_length=80)


DEFAULT_SETTINGS = {"queues": [{"id": "n1", "name": "Suporte N1", "description": "Primeiro atendimento e dúvidas simples"},
                               {"id": "n2", "name": "Suporte N2", "description": "Problemas técnicos que o N1 não resolveu"},
                               {"id": "comercial", "name": "Comercial", "description": "Orçamentos, planos e vendas"},
                               {"id": "financeiro", "name": "Financeiro", "description": "Boletos, pagamentos e notas"}],
                    "hours": {"days": [1, 2, 3, 4, 5], "start": "08:00", "end": "18:00"}}


async def default_ask(conversation: list[dict[str, str]]) -> str:
    from .chat import complete_conversation
    text, _model = await complete_conversation(conversation, fast=True, max_tokens=900)
    return text


# ---------------------------------------------------------------- service

class AttendanceService:
    def __init__(self, postgres: PostgresRepository | None, inbox=None, ask: engine.Ask | None = default_ask):
        self.postgres, self.inbox, self.ask = postgres, inbox, ask

    def _db(self) -> PostgresRepository:
        if self.postgres is None:
            raise ApiError(503, "database_not_configured", "Banco de dados não configurado.")
        return self.postgres

    # -- flows
    @staticmethod
    def _flow_view(row: dict[str, Any]) -> dict[str, Any]:
        definition = row["definition"] or {}
        return {"id": str(row["id"]), "name": row["name"], "enabled": row["enabled"], "version": row["version"],
                "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
                "definition": definition, "blocks": len(definition.get("nodes") or [])}

    async def list_flows(self, organization_id: str) -> list[dict[str, Any]]:
        async with self._db()._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                "SELECT * FROM attendance_flows WHERE organization_id=%s ORDER BY enabled DESC, updated_at DESC LIMIT 100",
                (_uuid("organization", organization_id),))).fetchall()
        return [self._flow_view(row) for row in rows]

    async def get_flow(self, organization_id: str, flow_id: str) -> dict[str, Any]:
        async with self._db()._transaction(organization_id) as connection:
            row = await (await connection.execute("SELECT * FROM attendance_flows WHERE organization_id=%s AND id=%s",
                                                  (_uuid("organization", organization_id), _uuid("flow", flow_id)))).fetchone()
        if not row:
            raise ApiError(404, "flow_not_found", "Fluxo não encontrado.")
        return self._flow_view(row)

    async def save_flow(self, context: RequestContext, flow_id: str | None, payload: FlowSave) -> dict[str, Any]:
        if context.role not in EDITORS:
            raise ApiError(403, "attendance_forbidden", "Seu perfil só pode ver os fluxos.")
        definition = payload.definition.as_dict()
        if payload.enabled:
            if context.role not in ACTIVATORS:
                raise ApiError(403, "attendance_activation_forbidden", "Só o dono ou um administrador ativa um fluxo.")
            found = engine.problems(definition)
            if found:
                raise ApiError(422, "flow_incomplete", " ".join(found[:3]))
            if not await self.official(context.organization_id):
                raise ApiError(409, "whatsapp_official_required",
                               "Para ligar um fluxo, conecte o WhatsApp oficial da Meta (WhatsApp → Conexão). "
                               "Respostas automáticas pelo QR Code podem bloquear o número.")
        org = _uuid("organization", context.organization_id)
        async with self._db()._transaction(context.organization_id) as connection:
            if flow_id is None:
                row = await (await connection.execute(
                    """INSERT INTO attendance_flows(organization_id,name,definition,enabled,enabled_at,created_by)
                       VALUES(%s,%s,%s,%s,CASE WHEN %s THEN now() END,%s) RETURNING *""",
                    (org, payload.name.strip(), Jsonb(definition), payload.enabled, payload.enabled, _uuid("user", context.user_id)))).fetchone()
            else:
                row = await (await connection.execute(
                    """UPDATE attendance_flows SET name=%s,definition=%s,enabled=%s,
                         enabled_at=CASE WHEN %s AND NOT enabled THEN now() WHEN %s THEN enabled_at END,
                         version=version+1,updated_at=now() WHERE organization_id=%s AND id=%s RETURNING *""",
                    (payload.name.strip(), Jsonb(definition), payload.enabled, payload.enabled, payload.enabled,
                     org, _uuid("flow", flow_id)))).fetchone()
                if not row:
                    raise ApiError(404, "flow_not_found", "Fluxo não encontrado.")
            await self._watch(connection, org)
        return self._flow_view(row)

    async def delete_flow(self, context: RequestContext, flow_id: str) -> None:
        if context.role not in ACTIVATORS:
            raise ApiError(403, "attendance_forbidden", "Só o dono ou um administrador apaga um fluxo.")
        org = _uuid("organization", context.organization_id)
        async with self._db()._transaction(context.organization_id) as connection:
            await connection.execute("DELETE FROM attendance_flows WHERE organization_id=%s AND id=%s", (org, _uuid("flow", flow_id)))
            await self._watch(connection, org)

    @staticmethod
    async def _watch(connection, org) -> None:
        """Keep the worker's index of workspaces with an active flow in step with the flows."""
        await connection.execute(
            """INSERT INTO attendance_watch(organization_id,enabled,updated_at)
               VALUES(%s,EXISTS(SELECT 1 FROM attendance_flows WHERE organization_id=%s AND enabled),now())
               ON CONFLICT(organization_id) DO UPDATE SET enabled=EXCLUDED.enabled,updated_at=now()""", (org, org))

    # -- settings
    async def _settings(self, connection, org) -> dict[str, Any]:
        row = await (await connection.execute("SELECT config FROM attendance_settings WHERE organization_id=%s", (org,))).fetchone()
        return {**DEFAULT_SETTINGS, **(row["config"] if row else {})}

    async def get_settings(self, organization_id: str) -> dict[str, Any]:
        async with self._db()._transaction(organization_id) as connection:
            return await self._settings(connection, _uuid("organization", organization_id))

    async def save_settings(self, context: RequestContext, payload: Settings) -> dict[str, Any]:
        if context.role not in ACTIVATORS:
            raise ApiError(403, "attendance_forbidden", "Só o dono ou um administrador altera filas e horários.")
        config = payload.model_dump()
        async with self._db()._transaction(context.organization_id) as connection:
            await connection.execute(
                """INSERT INTO attendance_settings(organization_id,config) VALUES(%s,%s)
                   ON CONFLICT(organization_id) DO UPDATE SET config=EXCLUDED.config,updated_at=now()""",
                (_uuid("organization", context.organization_id), Jsonb(config)))
        return config

    # -- monitoring
    async def overview(self, organization_id: str) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._db()._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                """SELECT s.thread_id,s.status,s.queue,s.state,s.updated_at,f.name AS flow_name,c.display_name
                   FROM attendance_sessions s JOIN conversation_threads t ON t.organization_id=s.organization_id AND t.id=s.thread_id
                   JOIN consumers c ON c.organization_id=t.organization_id AND c.id=t.consumer_id
                   LEFT JOIN attendance_flows f ON f.organization_id=s.organization_id AND f.id=s.flow_id
                   WHERE s.organization_id=%s AND s.status<>'idle' AND s.updated_at > now() - interval '7 days'
                   ORDER BY s.updated_at DESC LIMIT 40""", (org,))).fetchall()
        counts = {"waiting": 0, "handoff": 0, "done": 0}
        queues: dict[str, int] = {}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
            if row["status"] == "handoff":
                queues[row["queue"] or ""] = queues.get(row["queue"] or "", 0) + 1
        return {"counts": counts, "queues": queues, "items": [
            {"thread_id": str(row["thread_id"]), "name": row["display_name"], "status": row["status"], "queue": row["queue"] or "",
             "flow": row["flow_name"] or "", "protocol": (row["state"] or {}).get("protocol", ""),
             "data": {key: value for key, value in ((row["state"] or {}).get("vars") or {}).items() if key != "mensagem"},
             "updated_at": row["updated_at"].isoformat()} for row in rows]}

    # -- simulator
    async def simulate(self, context: RequestContext, body: Simulation) -> dict[str, Any]:
        settings, knowledge = DEFAULT_SETTINGS, ""
        if self.postgres is not None:
            org = _uuid("organization", context.organization_id)
            async with self.postgres._transaction(context.organization_id) as connection:
                settings = await self._settings(connection, org)
                knowledge = await self._knowledge(connection, org)
                actions = await self._actions(connection, org)
        else:
            actions = []
        flow = {"id": "simulacao", "name": "Simulação", "definition": body.definition.as_dict()}
        found = engine.problems(flow["definition"])
        if found:
            raise ApiError(422, "flow_incomplete", " ".join(found[:3]))
        history = [line.model_dump() for line in body.history][-30:]
        from .service_actions import schedule_agenda
        agenda = await schedule_agenda(context.organization_id, actions) if self.postgres is not None else None
        env = engine.Env(ask=self.ask, knowledge=knowledge, settings=settings, contact={"name": body.name, "phone": "+55 11 99999-0000"}, actions=actions,
                         agenda=agenda,
                         history=history + ([{"direction": "inbound", "body": body.text}] if body.text else []))
        state = {**(body.state or {}), "flow_id": "simulacao"} if body.state else None
        if body.timeout:
            state, effects = await engine.on_timeout([flow], state or {}, env)
        else:
            if not body.text.strip():
                raise ApiError(422, "empty_message", "Escreva uma mensagem como cliente.")
            state, effects = await engine.on_message([flow], state, body.text, env)
        return {"state": state, "effects": simulated(effects)}

    # -- running on real conversations
    @staticmethod
    async def _actions(connection, org) -> list[str]:
        """What the client lets Kiara register (Configurações), or the niche default."""
        try:
            from .service_actions import enabled_actions
            from .service_setup import read_setup
            return enabled_actions(await read_setup(connection, org))
        except Exception:  # noqa: BLE001 - without the setup, Kiara only answers
            return []

    @staticmethod
    async def _knowledge(connection, org) -> str:
        try:
            from .knowledge import knowledge_context
            return await knowledge_context(connection, org, 9000)
        except Exception:  # noqa: BLE001 - flows still run without the business knowledge
            return ""

    @staticmethod
    async def _enabled_flows(connection, org) -> list[dict[str, Any]]:
        rows = await (await connection.execute(
            "SELECT id,name,definition,enabled_at FROM attendance_flows WHERE organization_id=%s AND enabled ORDER BY updated_at",
            (org,))).fetchall()
        return [dict(row) for row in rows]

    async def active(self, organization_id: str) -> bool:
        """Whether this workspace has a flow turned on (the SDR then leaves the conversations to it)."""
        if self.postgres is None:
            return False
        try:
            async with self.postgres._transaction(organization_id) as connection:
                row = await (await connection.execute("SELECT 1 FROM attendance_flows WHERE organization_id=%s AND enabled LIMIT 1",
                                                      (_uuid("organization", organization_id),))).fetchone()
        except Exception:  # noqa: BLE001 - before migration 0039 there are no flows
            return False
        return bool(row) and await self.official(organization_id)

    async def official(self, organization_id: str) -> bool:
        """Flows answer only through Meta's official API: automatic answers on a QR Code number risk a ban."""
        integrations = getattr(self.inbox, "integrations", None)
        if integrations is None:
            return False
        try:
            return bool(await integrations.credentials_for(organization_id, "whatsapp_cloud"))
        except Exception:  # noqa: BLE001
            return False

    async def sdr_scope(self, organization_id: str) -> tuple[bool, set[str]]:
        """What the SDR must leave to the flows: (all conversations?, the conversations a flow is handling now).
        A flow that starts on any message owns every conversation; keyword flows only the ones that entered them
        (waiting for an answer, or finished in the last 30 minutes so the SDR does not answer on top of the flow)."""
        if self.postgres is None:
            return False, set()
        org = _uuid("organization", organization_id)
        try:
            async with self.postgres._transaction(organization_id) as connection:
                flows = await self._enabled_flows(connection, org)
                rows = await (await connection.execute(
                    """SELECT thread_id FROM attendance_sessions WHERE organization_id=%s AND flow_id IS NOT NULL
                       AND (status='waiting' OR (status IN ('done','handoff') AND updated_at > now() - interval '30 minutes'))""",
                    (org,))).fetchall()
        except Exception:  # noqa: BLE001 - before migration 0039 the SDR works as before
            return False, set()
        owns_all = any(((engine.start_node(flow["definition"]) or {}).get("config") or {}).get("match") != "keywords" for flow in flows)
        return owns_all, {str(row["thread_id"]) for row in rows}

    async def handle_threads(self, organization_id: str, thread_ids: list[str], budget: float = 20) -> int:
        """Answer the given conversations now (official WhatsApp webhook). Whatever does not fit waits for the tick.

        People write in bursts ("oi", then the question a second later). Kiara waits a few quiet seconds first: if
        another message arrives meanwhile, the webhook of that newer message answers everything together. While
        another answer is being written for the same conversation, this one waits for it instead of leaving the
        new message for the next minute."""
        if self.postgres is None or not thread_ids or not await self.active(organization_id):
            return 0
        deadline, handled = time.monotonic() + budget, 0
        threads = list(dict.fromkeys(thread_ids))
        try:
            before = await self._latest_inbound(organization_id, threads)
        except Exception:  # noqa: BLE001 - without the mark, answer right away as before
            before = {}
        quiet = min(QUIET_SECONDS, deadline - time.monotonic() - 8)
        if before and quiet > 0:
            await asyncio.sleep(quiet)
        try:
            after = await self._latest_inbound(organization_id, threads) if before else {}
        except Exception:  # noqa: BLE001
            after = {}
        for thread_id in threads:
            if time.monotonic() > deadline:
                break
            mark, latest = before.get(thread_id), after.get(thread_id)
            if mark and latest and latest["at"] > mark["at"]:
                continue  # the customer kept writing: the newer message's webhook answers all of it
            if latest and latest["body"] in MEDIA_PLACEHOLDERS and latest["age"] < MEDIA_GRACE_SECONDS:
                continue  # a voice note or photo is still being understood by its own webhook (the tick follows)
            try:
                while True:
                    done = await asyncio.wait_for(self._process_thread(organization_id, thread_id), timeout=max(3.0, deadline - time.monotonic()))
                    if done or time.monotonic() > deadline - 6 or not await self._busy(organization_id, thread_id):
                        break
                    await asyncio.sleep(1.5)  # another answer for this conversation is being written right now
                handled += int(done)
            except Exception:  # noqa: BLE001 - one conversation never blocks the others; the tick retries
                logger.warning("attendance.thread_failed", exc_info=True)
        return handled

    async def _latest_inbound(self, organization_id: str, thread_ids: list[str]) -> dict[str, dict[str, Any]]:
        org = _uuid("organization", organization_id)
        async with self._db()._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                """SELECT DISTINCT ON (thread_id) thread_id,created_at,body,EXTRACT(EPOCH FROM now()-created_at) AS age
                   FROM messages WHERE organization_id=%s AND thread_id = ANY(%s) AND direction='inbound'
                   ORDER BY thread_id,created_at DESC""", (org, [_uuid("thread", item) for item in thread_ids]))).fetchall()
        return {str(row["thread_id"]): {"at": row["created_at"], "body": row["body"], "age": float(row["age"] or 0)} for row in rows}

    async def _busy(self, organization_id: str, thread_id: str) -> bool:
        async with self._db()._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "SELECT lease_until > now() AS busy FROM attendance_sessions WHERE organization_id=%s AND thread_id=%s",
                (_uuid("organization", organization_id), _uuid("thread", thread_id)))).fetchone()
        return bool(row and row["busy"])

    async def process_organization(self, organization_id: str, budget: float = TICK_BUDGET_SECONDS, *, settle: bool = False) -> dict[str, int]:
        """Conversations with an unanswered customer message, and those whose "no answer" time ran out.

        settle (the minute worker behind the official webhook): skip a conversation whose customer is still writing
        or whose voice note is still being understood; the webhook answers it, or the next minute does."""
        settle_seconds = QUIET_SECONDS + 10 if settle else 0
        summary = {"handled": 0, "timeouts": 0}
        if self.postgres is None or not await self.active(organization_id):
            return summary
        org = _uuid("organization", organization_id)
        async with self.postgres._transaction(organization_id) as connection:
            pending = await (await connection.execute(
                """SELECT t.id FROM conversation_threads t
                   LEFT JOIN attendance_sessions s ON s.organization_id=t.organization_id AND s.thread_id=t.id
                   WHERE t.organization_id=%s AND t.channel='whatsapp' AND t.status<>'blocked'
                     AND t.last_message_at > now() - make_interval(mins => %s)
                     AND EXISTS (SELECT 1 FROM messages m WHERE m.organization_id=t.organization_id AND m.thread_id=t.id
                                 AND m.direction='inbound' AND m.sent_at > now() - make_interval(mins => %s)
                                 AND m.created_at > COALESCE(s.handled_at, '-infinity'::timestamptz))
                     -- still being written (burst) or understood (voice note): the webhook is answering it
                     AND (%s = 0 OR NOT EXISTS (SELECT 1 FROM messages r WHERE r.organization_id=t.organization_id AND r.thread_id=t.id
                                     AND r.direction='inbound' AND (r.created_at > now() - make_interval(secs => %s)
                                       OR (r.body = ANY(%s) AND r.created_at > now() - make_interval(secs => %s)))))
                   ORDER BY t.last_message_at LIMIT %s""",
                (org, PENDING_WINDOW_MINUTES, PENDING_WINDOW_MINUTES, settle_seconds, settle_seconds, sorted(MEDIA_PLACEHOLDERS),
                 MEDIA_GRACE_SECONDS, MAX_THREADS_PER_PASS))).fetchall()
            expired = await (await connection.execute(
                """SELECT thread_id FROM attendance_sessions WHERE organization_id=%s AND status='waiting'
                   AND timeout_at IS NOT NULL AND timeout_at < now() LIMIT %s""", (org, MAX_THREADS_PER_PASS))).fetchall()
        deadline = time.monotonic() + budget
        for row in pending:
            if time.monotonic() > deadline:
                break
            try:
                summary["handled"] += int(await self._process_thread(organization_id, str(row["id"])))
            except Exception:  # noqa: BLE001
                logger.warning("attendance.thread_failed", exc_info=True)
        for row in expired:
            if time.monotonic() > deadline:
                break
            try:
                summary["timeouts"] += int(await self._process_thread(organization_id, str(row["thread_id"]), timeout=True))
            except Exception:  # noqa: BLE001
                logger.warning("attendance.timeout_failed", exc_info=True)
        return summary

    async def tick(self) -> dict[str, Any]:
        """Worker: every workspace with an active flow (cross-tenant index), within the time budget."""
        if self.postgres is None:
            return {"organizations": 0}
        try:
            async with await self.postgres._connect() as connection, connection.transaction():
                # Least recently served first: when the budget ends before the list, the rest go first next minute.
                rows = await (await connection.execute(
                    "SELECT organization_id FROM attendance_watch WHERE enabled ORDER BY updated_at LIMIT 500")).fetchall()
        except Exception:  # noqa: BLE001 - before migration 0039
            return {"organizations": 0}
        deadline, totals = time.monotonic() + TICK_BUDGET_SECONDS, {"organizations": 0, "handled": 0, "timeouts": 0}
        served = []
        for row in rows:
            remaining = deadline - time.monotonic()
            if remaining < 3:
                break
            try:
                result = await self.process_organization(str(row["organization_id"]), budget=remaining, settle=True)
            except Exception:  # noqa: BLE001 - one workspace never stops the others
                logger.warning("attendance.organization_failed", exc_info=True)
                result = {"handled": 0, "timeouts": 0}
            served.append(row["organization_id"])
            totals["organizations"] += 1
            totals["handled"] += result["handled"]
            totals["timeouts"] += result["timeouts"]
        if served:
            try:
                async with await self.postgres._connect() as connection, connection.transaction():
                    await connection.execute("UPDATE attendance_watch SET updated_at=now() WHERE organization_id = ANY(%s)", (served,))
            except Exception:  # noqa: BLE001 - only the rotation order is lost
                pass
        return totals

    async def _process_thread(self, organization_id: str, thread_id: str, *, timeout: bool = False) -> bool:
        org, thread_uuid = _uuid("organization", organization_id), _uuid("thread", thread_id)
        db = self._db()
        async with db._transaction(organization_id) as connection:
            thread = await (await connection.execute(
                """SELECT t.id,t.channel,t.status,t.handoff,t.provider_thread_id,c.id AS consumer_id,c.display_name,c.consent_status
                   FROM conversation_threads t JOIN consumers c ON c.organization_id=t.organization_id AND c.id=t.consumer_id
                   WHERE t.organization_id=%s AND t.id=%s""", (org, thread_uuid))).fetchone()
            if not thread or thread["channel"] != "whatsapp" or thread["status"] == "blocked" or thread["consent_status"] in {"opted_out", "revoked"}:
                return False
            await connection.execute(
                "INSERT INTO attendance_sessions(organization_id,thread_id) VALUES(%s,%s) ON CONFLICT DO NOTHING", (org, thread_uuid))
            session = await (await connection.execute(
                f"""UPDATE attendance_sessions SET lease_until=now()+interval '{LEASE_SECONDS} seconds'
                    WHERE organization_id=%s AND thread_id=%s AND (lease_until IS NULL OR lease_until<now()) RETURNING *""",
                (org, thread_uuid))).fetchone()
            if not session:
                return False  # the webhook or another tick is answering this conversation right now
            flows = await self._enabled_flows(connection, org)
            # Only messages stored after the flow was turned on, not yet answered, and recent: never old history.
            # Answered is tracked by when Kiara stored the message (microseconds), not by WhatsApp's clock: Meta
            # sends whole seconds, so two messages in the same second would otherwise look already answered.
            enabled_from = min((flow["enabled_at"] for flow in flows if flow.get("enabled_at")), default=None)
            floor = max((item for item in (session["handled_at"], enabled_from) if item is not None), default=datetime.min.replace(tzinfo=UTC))
            # ...and written by the customer after the flow went on (history imported later is never answered).
            recent = max(datetime.now(UTC) - timedelta(minutes=PENDING_WINDOW_MINUTES), (enabled_from - timedelta(seconds=2)) if enabled_from else datetime.min.replace(tzinfo=UTC))
            pending = await (await connection.execute(
                """SELECT body,created_at FROM messages WHERE organization_id=%s AND thread_id=%s AND direction='inbound'
                   AND created_at > %s AND sent_at > %s ORDER BY created_at,sent_at,id LIMIT 5""", (org, thread_uuid, floor, recent))).fetchall()
            history = list(reversed(await (await connection.execute(
                "SELECT direction,body FROM messages WHERE organization_id=%s AND thread_id=%s ORDER BY sent_at DESC,id DESC LIMIT 16",
                (org, thread_uuid))).fetchall()))
            settings = await self._settings(connection, org)
            knowledge = await self._knowledge(connection, org) if flows else ""
            actions = await self._actions(connection, org) if flows else []
        state = dict(session["state"] or {})
        human = bool(thread["handoff"])  # a person is attending (transfer, or an operator replied from the inbox)
        if not human and session["status"] == "handoff":
            state = {}  # the attendant gave the conversation back to the automation: next message starts fresh
        if human and state.get("status") == "waiting":
            # A person took over from the inbox mid-flow: that flow run ends, so giving it back starts clean.
            state.update(status="done", node=None, timeout_at=None)
        effects: list[dict[str, Any]] = []
        handled_at = session["handled_at"]
        contact = {"name": thread["display_name"] or "", "phone": "+" + str(thread["provider_thread_id"] or "")}
        from .service_actions import schedule_agenda
        agenda = await schedule_agenda(organization_id, actions) if actions and pending else None
        env = engine.Env(ask=self.ask, knowledge=knowledge, settings=settings, contact=contact, actions=actions, agenda=agenda,
                         history=[{"direction": row["direction"], "body": row["body"]} for row in history])
        opted_out = False
        try:
            if flows and pending and not human:
                from .sdr import wants_out
                if any(wants_out(message["body"]) for message in pending):
                    opted_out = True
                    handled_at = pending[-1]["created_at"]
                else:
                    handled_at = pending[-1]["created_at"]
                    for text in engine.group_burst(flows, state or None, [message["body"] for message in pending]):
                        state, produced = await engine.on_message(flows, state or None, text, env)
                        effects += produced
            elif flows and timeout and not human and state.get("status") == "waiting":
                state, effects = await engine.on_timeout(flows, state, env)
            elif pending:
                handled_at = pending[-1]["created_at"]
            await self._apply(organization_id, thread, effects, opted_out)
        finally:
            status = state.get("status") if state.get("status") in {"idle", "waiting", "done", "handoff"} else "idle"
            timeout_at = state.get("timeout_at")
            async with db._transaction(organization_id) as connection:
                await connection.execute(
                    """UPDATE attendance_sessions SET state=%s,status=%s,flow_id=%s,queue=%s,timeout_at=%s,handled_at=%s,
                         lease_until=NULL,updated_at=now() WHERE organization_id=%s AND thread_id=%s""",
                    (Jsonb(state), "done" if opted_out else status, _flow_uuid(state.get("flow_id")), (state.get("queue") or None),
                     datetime.fromisoformat(timeout_at) if timeout_at and status == "waiting" else None, handled_at, org, thread_uuid))
        return bool(effects) or opted_out

    async def _register(self, organization_id: str, thread: dict[str, Any], effects: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Bookings, orders and tickets the customer confirmed: saved with a protocol, which goes in the reply after it."""
        if not any(effect["type"] == "request" for effect in effects):
            return effects
        from .service_actions import record_request, with_protocol
        result, protocol, registered = [], None, None
        for effect in effects:
            if effect["type"] == "request":
                registered = effect
                try:
                    async with self._db()._transaction(organization_id) as connection:
                        protocol = await record_request(connection, _uuid("organization", organization_id), thread_id=thread["id"],
                                                        consumer_id=thread["consumer_id"], customer=thread["display_name"] or "",
                                                        request=effect)
                except Exception:  # noqa: BLE001 - the reply still goes; the team sees the conversation
                    logger.warning("attendance.request_failed", exc_info=True)
                continue
            if protocol and effect["type"] == "send" and not effect.get("menu"):
                effect = {**effect, "text": with_protocol(effect["text"], protocol, registered)}
                protocol = None
            result.append(effect)
        return result

    async def _apply(self, organization_id: str, thread: dict[str, Any], effects: list[dict[str, Any]], opted_out: bool) -> None:
        org = _uuid("organization", organization_id)
        name = thread["display_name"] or "Cliente"
        if opted_out:
            async with self._db()._transaction(organization_id) as connection:
                await connection.execute("UPDATE consumers SET consent_status='opted_out' WHERE organization_id=%s AND id=%s", (org, thread["consumer_id"]))
                await connection.execute("UPDATE conversation_threads SET status='blocked',automation_enabled=false WHERE organization_id=%s AND id=%s", (org, thread["id"]))
                await _notice(connection, org, f"att:optout:{thread['id']}", f"{name} pediu para não receber mais mensagens",
                              f"{name} pediu para parar. O atendimento automático não escreve mais para esse contato.")
            return
        effects = await self._register(organization_id, thread, effects)
        await self._send(organization_id, thread, [effect for effect in effects if effect["type"] == "send"])
        others = [effect for effect in effects if effect["type"] in {"transfer", "crm", "notify"}]
        if not others:
            return
        async with self._db()._transaction(organization_id) as connection:
            for effect in others:
                if effect["type"] == "transfer":
                    await connection.execute(
                        """UPDATE conversation_threads SET handoff=true,automation_enabled=false,
                             metadata=COALESCE(metadata,'{}'::jsonb) || jsonb_build_object('queue', %s::text),updated_at=now()
                           WHERE organization_id=%s AND id=%s""", (effect["queue"], org, thread["id"]))
                    queue = effect["queue"] or "equipe"
                    await _notice(connection, org, f"att:handoff:{thread['id']}", f"Atendimento para {queue}: {name}",
                                  f"{name} foi transferido para {queue}. {effect.get('summary') or ''}".strip())
                elif effect["type"] == "crm":
                    if effect.get("stage"):
                        await connection.execute(
                            """UPDATE pipeline_entries SET stage=%s,next_action=COALESCE(NULLIF(%s,''),next_action),version=version+1,updated_at=now()
                               WHERE organization_id=%s AND consumer_id=%s""", (effect["stage"], effect.get("note") or "", org, thread["consumer_id"]))
                    elif effect.get("note"):
                        await connection.execute(
                            "UPDATE pipeline_entries SET next_action=%s,version=version+1,updated_at=now() WHERE organization_id=%s AND consumer_id=%s",
                            (effect["note"][:300], org, thread["consumer_id"]))
                else:
                    await _notice(connection, org, f"att:notify:{thread['id']}", f"Atendimento: {name}", effect["text"])

    async def _send(self, organization_id: str, thread: dict[str, Any], sends: list[dict[str, Any]]) -> None:
        """Everything the flow said in this step goes as one WhatsApp message (menus as buttons on the official number)."""
        if not sends or self.inbox is None:
            return
        from .unified_inbox import InboxReply
        menu = sends[-1].get("menu")
        text = "\n\n".join(item["text"] for item in sends if item.get("text")).strip()[:4000]
        if not text:
            return
        if menu:
            before = "\n\n".join(item["text"] for item in sends[:-1] if item.get("text")).strip()
            menu = {"body": ((before + "\n\n") if before else "") + menu["body"], "options": menu["options"]}
        key = f"att-{thread['id']}-{int(time.time() * 1000)}"
        try:
            result = await self.inbox.reply(organization_id, str(thread["id"]), InboxReply(text=text, idempotency_key=key[:160]),
                                            by_kiara=True, menu=menu, answering=True)
        except ApiError as error:
            logger.warning("attendance.send_refused %s", error.code)
            return
        merged = sum(1 for item in sends if item.get("text")) - 1
        if merged > 0 and result.get("status") == "sent" and self.postgres is not None:
            from .whatsapp_costs import record
            async with self.postgres._transaction(organization_id) as connection:  # each bubble saved is a message Meta does not bill
                await record(connection, _uuid("organization", organization_id), "merged", amount=merged)


def simulated(effects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """In the simulator nothing is saved: a registration shows as what the team would receive."""
    from .service_actions import ACTIONS, summary
    shown = []
    for effect in effects:
        if effect["type"] == "request":
            shown.append({"type": "notify", "text": f"{ACTIONS[effect['kind']]['notice']}: {summary(effect['kind'], effect['data'])} "
                                                    "(na conversa real, o cliente recebe o número de protocolo)"})
        else:
            shown.append(effect)
    return shown


def _flow_uuid(value: Any):
    try:
        return _uuid("flow", str(value)) if value and value != "simulacao" else None
    except Exception:  # noqa: BLE001
        return None


async def _notice(connection, org, node: str, title: str, text: str) -> None:
    await connection.execute(
        """INSERT INTO action_requests(organization_id,source,node_id,kind,title,payload,status)
           VALUES(%s,'kiara',%s,'notice',%s,%s,'pending')""", (org, node[:80], title[:200], Jsonb({"text": text[:2000]})))


# ---------------------------------------------------------------- routes

Member = Annotated[RequestContext, Depends(authenticated_context)]


def create_attendance_router(service: AttendanceService) -> APIRouter:
    router = APIRouter(prefix="/v1/attendance", tags=["attendance"])

    @router.get("/flows")
    async def flows(context: Member) -> dict[str, Any]:
        return {"items": await service.list_flows(context.organization_id)}

    @router.post("/flows", status_code=201)
    async def create(payload: FlowSave, context: Member) -> dict[str, Any]:
        return await service.save_flow(context, None, payload)

    @router.get("/flows/{flow_id}")
    async def read(flow_id: str, context: Member) -> dict[str, Any]:
        return await service.get_flow(context.organization_id, flow_id)

    @router.put("/flows/{flow_id}")
    async def save(flow_id: str, payload: FlowSave, context: Member) -> dict[str, Any]:
        return await service.save_flow(context, flow_id, payload)

    @router.delete("/flows/{flow_id}", status_code=204)
    async def delete(flow_id: str, context: Member) -> None:
        await service.delete_flow(context, flow_id)

    @router.get("/settings")
    async def settings(context: Member) -> dict[str, Any]:
        return await service.get_settings(context.organization_id)

    @router.put("/settings")
    async def save_settings(payload: Settings, context: Member) -> dict[str, Any]:
        return await service.save_settings(context, payload)

    @router.get("/overview")
    async def overview(context: Member) -> dict[str, Any]:
        return await service.overview(context.organization_id)

    @router.post("/simulate")
    async def simulate(payload: Simulation, context: Member) -> dict[str, Any]:
        return await service.simulate(context, payload)

    @router.post("/internal/tick")
    async def tick(request: Request) -> dict[str, Any]:
        expected = os.getenv("KIARA_WORKER_TOKEN") or os.getenv("CRON_SECRET")
        supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not expected or not supplied or not hmac.compare_digest(supplied, expected):
            raise ApiError(401, "worker_unauthorized", "Worker não autorizado.")
        return await service.tick()

    return router
