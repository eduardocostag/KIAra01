from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg
from psycopg.rows import dict_row, tuple_row

from ..http.errors import ApiError


def _uuid(kind: str, external_id: str) -> UUID:
    try:
        return UUID(external_id)
    except ValueError:
        return uuid5(NAMESPACE_URL, f"kiara:{kind}:{external_id}")


def _iso(value: Any) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value is not None else None


def _psycopg_url(value: str) -> str:
    parts = urlsplit(value)
    query = urlencode([(key, item) for key, item in parse_qsl(parts.query) if key != "supa"])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


# --- Connection pool -------------------------------------------------------------------------------------------
# Before 2026-11-18 every query opened a new connection (TLS + login to Supabase's pooler, 3-5 per chat message);
# a traffic peak used up the pooler's client slots in about a second and the rest got errors. Now each server
# instance keeps a small pool of connections that requests take turns on. With Supabase's pooler the API talks
# to the "transaction" port (6543), where many clients share a few real database connections; nothing in the
# code needs a connection of its own (no session SET, LISTEN, named cursors or session locks).
# 5 per instance: a 500-request peak spun up ~29 instances (2026-11-18), and the small plan's pooler admits
# about 200 clients; each request holds a connection only for milliseconds, so 5 is plenty per instance.
POOL_MAX = max(1, int(os.getenv("KIARA_DB_POOL_MAX", "5") or 5))
POOL_WAIT_SECONDS = float(os.getenv("KIARA_DB_POOL_WAIT_SECONDS", "10") or 10)
BUSY_MESSAGE = "Muita gente usando a Kiara neste momento. Tente de novo em alguns segundos."
_POOLS: dict[str, tuple[Any, Any]] = {}  # url -> (event loop, pool)
_ENSURED_ORGANIZATIONS: set[UUID] = set()


def pooled_url(url: str) -> str:
    """Supabase's pooler on its session port (5432) becomes the transaction port (6543): in session mode each
    client holds a whole database connection, so a few busy instances would exhaust the small database.
    KIARA_DB_SESSION_POOLER=1 keeps the session port."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host.endswith("pooler.supabase.com") and parts.port in (None, 5432) and os.getenv("KIARA_DB_SESSION_POOLER") != "1":
        netloc = parts.netloc.rsplit(":", 1)[0] if parts.port else parts.netloc
        return urlunsplit((parts.scheme, f"{netloc}:6543", parts.path, parts.query, parts.fragment))
    return url


def connection_mode(url: str) -> str:
    """How the API reaches the database, for diagnostics (no secrets)."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host.endswith("pooler.supabase.com"):
        return "supabase-transaction-pooler" if parts.port == 6543 else "supabase-session-pooler"
    return "direct" if host else "unknown"


async def _pool_for(url: str) -> Any:
    """One pool per database URL and event loop (each server instance runs one loop; tests run several)."""
    from psycopg_pool import AsyncConnectionPool

    loop = asyncio.get_running_loop()
    entry = _POOLS.get(url)
    pool = entry[1] if entry and entry[0] is loop else None
    if pool is None:
        transaction_pooler = connection_mode(url) == "supabase-transaction-pooler"
        pool = AsyncConnectionPool(
            conninfo=url,
            min_size=1,
            max_size=POOL_MAX,
            timeout=POOL_WAIT_SECONDS,
            max_idle=60,
            # Prepared statements do not survive a transaction pooler (each transaction may use another backend).
            kwargs={"connect_timeout": 5, "prepare_threshold": None if transaction_pooler else 5},
            check=AsyncConnectionPool.check_connection,
            open=False,
            name="kiara",
        )
        _POOLS[url] = (loop, pool)
        await pool.open(wait=False)
        # Internal log only (no host or password): confirms how production reaches the database.
        print(json.dumps({"event": "kiara_db_pool", "mode": connection_mode(url), "max_size": POOL_MAX}), flush=True)
    return pool


class _Lease:
    """`async with await repo._connect() as connection`: a pooled connection, committed (or rolled back on error)
    and handed back to the pool at the end, the same contract an AsyncConnection had when it was closed."""

    def __init__(self, url: str, row_factory: Any) -> None:
        self._url = url
        self._row_factory = row_factory
        self._pool: Any = None
        self._connection: Any = None

    async def __aenter__(self) -> Any:
        from psycopg_pool import PoolTimeout

        self._pool = await _pool_for(self._url)
        try:
            self._connection = await self._pool.getconn()
        except PoolTimeout:
            # Every connection busy for POOL_WAIT_SECONDS: a friendly "try again" instead of an error page.
            raise ApiError(503, "database_busy", BUSY_MESSAGE) from None
        self._connection.row_factory = self._row_factory if self._row_factory is not None else tuple_row
        return self._connection

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        connection = self._connection
        try:
            if not connection.closed:
                if connection.autocommit:
                    await connection.set_autocommit(False)  # e.g. migrations; the pool expects the default
                elif exc_type is None:
                    await connection.commit()
                else:
                    await connection.rollback()
        except Exception:  # a broken connection is closed; the pool replaces it
            await connection.close()
            if exc_type is None:
                raise
        finally:
            await self._pool.putconn(connection)


class PostgresRepository:
    """Persistent, tenant-scoped repository backed by Supabase PostgreSQL."""

    def __init__(self, database_url: str) -> None:
        self._database_url = pooled_url(_psycopg_url(database_url))

    async def _connect(self, *, row_factory: Any = dict_row) -> Any:
        """A pooled connection (see _Lease); waits up to POOL_WAIT_SECONDS when all are busy, then answers 503."""
        return _Lease(self._database_url, row_factory)

    @asynccontextmanager
    async def _transaction(self, organization_id: str) -> AsyncIterator[psycopg.AsyncConnection]:
        organization_uuid = _uuid("organization", organization_id)
        # The workspace row is created once; afterwards this instance skips that write on every transaction.
        ensured = organization_uuid in _ENSURED_ORGANIZATIONS
        async with await self._connect() as connection, connection.transaction():
            await connection.execute(
                "SELECT set_config('app.organization_id', %s, true)",
                (str(organization_uuid),),
            )
            if not ensured:
                await connection.execute(
                    """INSERT INTO organizations (id, slug, name)
                       VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
                    (organization_uuid, f"workspace-{organization_uuid}", "Kiara Workspace"),
                )
            yield connection
        if not ensured:
            if len(_ENSURED_ORGANIZATIONS) > 50_000:
                _ENSURED_ORGANIZATIONS.clear()
            _ENSURED_ORGANIZATIONS.add(organization_uuid)

    async def ready(self) -> bool:
        try:
            async with await self._connect() as connection:
                row = await (await connection.execute("SELECT to_regclass('public.organizations')")).fetchone()
                return bool(row and (row.get("to_regclass") if isinstance(row, dict) else row[0]))
        except psycopg.Error:
            return False

    async def list_threads(self, organization_id: str) -> list[dict[str, Any]]:
        async with self._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                """SELECT t.id, t.channel, t.status, t.updated_at, t.last_message_at, t.automation_enabled,t.handoff,
                          c.id consumer_id,c.attributes,c.display_name, c.instagram_username, t.metadata->'triage' triage,
                          (SELECT count(*) FROM messages m WHERE m.organization_id=t.organization_id
                           AND m.thread_id=t.id AND m.direction='inbound' AND (t.last_read_at IS NULL OR m.sent_at>t.last_read_at)) unread_count
                   FROM conversation_threads t JOIN consumers c
                     ON c.organization_id=t.organization_id AND c.id=t.consumer_id
                   WHERE t.organization_id=%s ORDER BY COALESCE(t.last_message_at, t.updated_at) DESC, t.id DESC LIMIT 100""",
                (_uuid("organization", organization_id),),
            )).fetchall()
        return [self._thread_summary(row) for row in rows]

    async def get_thread(self, organization_id: str, thread_id: str) -> dict[str, Any] | None:
        organization_uuid, thread_uuid = _uuid("organization", organization_id), _uuid("thread", thread_id)
        async with self._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """SELECT t.id, t.channel, t.status, t.updated_at,t.last_message_at,t.automation_enabled,t.handoff,
                          c.id consumer_id,c.attributes,c.display_name, c.instagram_username, t.metadata->'triage' triage,
                          (SELECT count(*) FROM messages m WHERE m.organization_id=t.organization_id
                           AND m.thread_id=t.id AND m.direction='inbound' AND (t.last_read_at IS NULL OR m.sent_at>t.last_read_at)) unread_count
                   FROM conversation_threads t JOIN consumers c
                     ON c.organization_id=t.organization_id AND c.id=t.consumer_id
                   WHERE t.organization_id=%s AND t.id=%s""",
                (organization_uuid, thread_uuid),
            )).fetchone()
            if row is None:
                return None
            messages = await (await connection.execute(
                "SELECT * FROM (SELECT id,direction,body text,sent_at created_at,'sent'::text status FROM messages WHERE organization_id=%s AND thread_id=%s ORDER BY sent_at DESC,id DESC LIMIT 100) recent ORDER BY created_at,id",
                (organization_uuid, thread_uuid),
            )).fetchall()
            pending = await (await connection.execute(
                "SELECT 'outbox:'||id::text id,'outbound'::text direction,body text,status,created_at FROM commercial_outbox WHERE organization_id=%s AND thread_id=%s AND status!='sent' ORDER BY created_at DESC,id DESC LIMIT 100",
                (organization_uuid, thread_uuid),
            )).fetchall()
            messages = sorted([*messages, *pending], key=lambda item: (item["created_at"], str(item["id"])))
            drafts = await (await connection.execute(
                "SELECT id, thread_id, body text, status, version, content_hash, created_at, updated_at FROM message_drafts WHERE organization_id=%s AND thread_id=%s ORDER BY created_at, id",
                (organization_uuid, thread_uuid),
            )).fetchall()
            qualification = await (await connection.execute(
                "SELECT id, thread_id, score, temperature, recommendation,reasons,confidence, created_at FROM qualifications WHERE organization_id=%s AND thread_id=%s ORDER BY created_at DESC LIMIT 1",
                (organization_uuid, thread_uuid),
            )).fetchone()
        result = self._thread_summary(row)
        result["messages"] = [self._serialize(item) for item in messages]
        result["drafts"] = [self._serialize(item) for item in drafts]
        result["qualification"] = self._serialize(qualification) if qualification else None
        return result

    async def create_draft(self, *, organization_id: str, thread_id: str, text: str,
                           idempotency_key: str, request_fingerprint: str) -> dict[str, Any]:
        organization_uuid, thread_uuid = _uuid("organization", organization_id), _uuid("thread", thread_id)
        async with self._transaction(organization_id) as connection:
            replay = await self._replay(connection, organization_uuid, "create_draft", idempotency_key, request_fingerprint)
            if replay is not None:
                return replay
            exists = await (await connection.execute(
                "SELECT 1 FROM conversation_threads WHERE organization_id=%s AND id=%s",
                (organization_uuid, thread_uuid),
            )).fetchone()
            if not exists:
                raise ApiError(404, "thread_not_found", "Conversa não encontrada.")
            system_user = _uuid("user", f"system-draft:{organization_id}")
            await connection.execute("SELECT set_config('app.user_id', %s, true)", (str(system_user),))
            await connection.execute(
                "SELECT kiara.ensure_current_user('kiara', %s)",
                (f"system-draft:{organization_id}",),
            )
            row = await (await connection.execute(
                """INSERT INTO message_drafts
                   (organization_id, thread_id, body, content_hash, created_by)
                   VALUES (%s,%s,%s,%s,%s) RETURNING id, thread_id, body text, status,
                   version, content_hash, created_at, updated_at""",
                (organization_uuid, thread_uuid, text, hashlib.sha256(text.encode()).hexdigest(),
                 system_user),
            )).fetchone()
            result = self._serialize(row)
            await self._remember(connection, organization_uuid, "create_draft", idempotency_key, request_fingerprint, result)
            return result

    async def approve_draft(self, *, organization_id: str, draft_id: str, expected_version: int,
                            actor_user_id: str, actor_membership_id: str, idempotency_key: str,
                            request_fingerprint: str) -> dict[str, Any]:
        organization_uuid, draft_uuid = _uuid("organization", organization_id), _uuid("draft", draft_id)
        user_uuid = _uuid("user", actor_user_id)
        async with self._transaction(organization_id) as connection:
            await connection.execute("SELECT set_config('app.user_id', %s, true)", (str(user_uuid),))
            replay = await self._replay(connection, organization_uuid, "approve_draft", idempotency_key, request_fingerprint)
            if replay is not None:
                return replay
            await connection.execute("SELECT kiara.ensure_current_user('supabase', %s)", (actor_user_id,))
            await connection.execute(
                """INSERT INTO memberships (organization_id,id,user_id,role,status)
                   VALUES (%s,%s,%s,'operator','active') ON CONFLICT (organization_id,user_id) DO NOTHING""",
                (organization_uuid, _uuid("membership", actor_membership_id), user_uuid),
            )
            current = await (await connection.execute(
                "SELECT * FROM message_drafts WHERE organization_id=%s AND id=%s FOR UPDATE",
                (organization_uuid, draft_uuid),
            )).fetchone()
            if current is None:
                raise ApiError(404, "draft_not_found", "Rascunho não encontrado.")
            if current["version"] != expected_version:
                raise ApiError(412, "precondition_failed", "O rascunho foi alterado; recarregue antes de aprovar.")
            if current["status"] != "draft":
                raise ApiError(409, "draft_not_approvable", "O rascunho não pode ser aprovado.")
            await connection.execute(
                "INSERT INTO approvals (organization_id,draft_id,draft_version,content_hash,decision,decided_by) VALUES (%s,%s,%s,%s,'approved',%s)",
                (organization_uuid, draft_uuid, expected_version, current["content_hash"], user_uuid),
            )
            row = await (await connection.execute(
                """UPDATE message_drafts SET status='approved', version=version+1, updated_at=now()
                   WHERE organization_id=%s AND id=%s RETURNING id,thread_id,body text,status,version,content_hash,created_at,updated_at""",
                (organization_uuid, draft_uuid),
            )).fetchone()
            result = self._serialize(row)
            await self._remember(connection, organization_uuid, "approve_draft", idempotency_key, request_fingerprint, result)
            return result

    async def qualify_thread(self, *, organization_id: str, thread_id: str, force_refresh: bool,
                             idempotency_key: str, request_fingerprint: str) -> dict[str, Any]:
        organization_uuid, thread_uuid = _uuid("organization", organization_id), _uuid("thread", thread_id)
        async with self._transaction(organization_id) as connection:
            replay = await self._replay(connection, organization_uuid, "qualify_thread", idempotency_key, request_fingerprint)
            if replay is not None:
                return replay
            row = None if force_refresh else await (await connection.execute(
                "SELECT id,thread_id,score,temperature,recommendation,reasons,confidence,created_at FROM qualifications WHERE organization_id=%s AND thread_id=%s ORDER BY created_at DESC LIMIT 1",
                (organization_uuid, thread_uuid),
            )).fetchone()
            if row is not None and not row.get("reasons"):
                row = None
            if row is None:
                exists = await (await connection.execute("SELECT consumer_id FROM conversation_threads WHERE organization_id=%s AND id=%s", (organization_uuid, thread_uuid))).fetchone()
                if not exists:
                    raise ApiError(404, "thread_not_found", "Conversa não encontrada.")
                from ..unified_inbox import refresh_qualification
                await refresh_qualification(connection, organization_uuid, thread_uuid, exists["consumer_id"])
                try:
                    row = await (await connection.execute(
                        """SELECT id,thread_id,score,temperature,recommendation,reasons,confidence,created_at
                           FROM qualifications WHERE organization_id=%s AND thread_id=%s ORDER BY created_at DESC LIMIT 1""",
                        (organization_uuid, thread_uuid),
                    )).fetchone()
                except psycopg.errors.ForeignKeyViolation as exc:
                    raise ApiError(404, "thread_not_found", "Conversa não encontrada.") from exc
            result = self._serialize(row)
            await self._remember(connection, organization_uuid, "qualify_thread", idempotency_key, request_fingerprint, result)
            return result

    async def list_entries(self, organization_id: str) -> list[dict[str, Any]]:
        organization_uuid = _uuid("organization", organization_id)
        async with self._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                """SELECT p.id,p.stage,p.next_action,p.next_action_at,p.version,p.updated_at,c.id consumer_id,
                          c.display_name,c.instagram_username,c.attributes,
                          COALESCE((SELECT jsonb_agg(item ORDER BY item->>'created_at' DESC) FROM
                            (SELECT jsonb_build_object('id',a.id,'channel',a.channel,'status',a.status,'body',a.body,
                              'next_follow_up_at',a.next_follow_up_at,'created_at',a.created_at) item
                             FROM outreach_activities a WHERE a.organization_id=p.organization_id
                               AND a.pipeline_entry_id=p.id ORDER BY a.created_at DESC LIMIT 20) recent), '[]'::jsonb) activities
                   FROM pipeline_entries p JOIN consumers c
                   ON c.organization_id=p.organization_id AND c.id=p.consumer_id
                   WHERE p.organization_id=%s AND c.lifecycle_status='active'
                     AND c.consent_status NOT IN ('revoked','opted_out')
                   ORDER BY p.updated_at DESC""", (organization_uuid,)
            )).fetchall()
        return [self._pipeline(row) for row in rows]

    async def update_entry(self, organization_id: str, entry_id: str, idempotency_key: str,
                           expected_version: int, changes: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
        organization_uuid, entry_uuid = _uuid("organization", organization_id), _uuid("pipeline", entry_id)
        fingerprint = hashlib.sha256(json.dumps(changes, sort_keys=True).encode()).hexdigest()
        async with self._transaction(organization_id) as connection:
            replay = await self._replay(connection, organization_uuid, "pipeline_update", idempotency_key, fingerprint, conflict_as_none=True)
            if replay is not None:
                return "updated", replay
            current = await (await connection.execute(
                "SELECT version,consumer_id FROM pipeline_entries WHERE organization_id=%s AND id=%s FOR UPDATE", (organization_uuid, entry_uuid)
            )).fetchone()
            if current is None:
                return "missing", None
            notes_only = set(changes) <= {"notes", "no_whatsapp"}
            if current["version"] != expected_version and not notes_only:
                return "conflict", None
            if "notes" in changes or "no_whatsapp" in changes:
                consumer_row = await (await connection.execute(
                    "SELECT attributes FROM consumers WHERE organization_id=%s AND id=%s FOR UPDATE",
                    (organization_uuid, current["consumer_id"]),
                )).fetchone()
                attributes = dict((consumer_row or {}).get("attributes") or {})
                if "notes" in changes:
                    notes = changes["notes"]
                    if isinstance(notes, str) and notes.strip():
                        attributes["notes"] = notes.strip()
                    else:
                        attributes.pop("notes", None)
                if changes.get("no_whatsapp"):
                    attributes["no_whatsapp"] = True
                elif "no_whatsapp" in changes:
                    attributes.pop("no_whatsapp", None)
                await connection.execute(
                    "UPDATE consumers SET attributes=%s,updated_at=now() WHERE organization_id=%s AND id=%s",
                    (json.dumps(attributes), organization_uuid, current["consumer_id"]),
                )
            assignments, values = [], []
            for column in ("stage", "next_action"):
                if column in changes:
                    assignments.append(f"{column}=%s")
                    values.append(changes[column])
            assignments.extend(["version=version+1", "updated_at=now()"])
            values.extend([organization_uuid, entry_uuid])
            row = await (await connection.execute(
                f"UPDATE pipeline_entries SET {', '.join(assignments)} WHERE organization_id=%s AND id=%s RETURNING id,stage,next_action,version,updated_at,consumer_id",
                values,
            )).fetchone()
            if changes.get("loss_reason"):
                from ..closer import loss_entry, record_loss
                if loss := loss_entry(changes["loss_reason"], changes.get("loss_detail") or "", source="person"):
                    await record_loss(connection, organization_uuid, entry_uuid, loss)
            consumer = await (await connection.execute(
                "SELECT display_name,instagram_username,attributes FROM consumers WHERE organization_id=%s AND id=%s",
                (organization_uuid, row["consumer_id"]),
            )).fetchone()
            row.update(consumer)
            result = self._pipeline(row)
            await self._remember(connection, organization_uuid, "pipeline_update", idempotency_key, fingerprint, result)
            return "updated", result

    async def _replay(self, connection: psycopg.AsyncConnection, organization_uuid: UUID,
                      operation: str, key: str, fingerprint: str, conflict_as_none: bool = False) -> dict[str, Any] | None:
        row = await (await connection.execute(
            "SELECT payload FROM jobs WHERE organization_id=%s AND idempotency_key=%s", (organization_uuid, f"{operation}:{key}")
        )).fetchone()
        if row is None:
            return None
        if row["payload"].get("fingerprint") != fingerprint:
            if conflict_as_none:
                raise ApiError(409, "idempotency_conflict", "Chave de idempotência já utilizada.")
            raise ApiError(409, "idempotency_conflict", "A Idempotency-Key já foi usada com outra requisição.")
        return row["payload"]["response"]

    async def _remember(self, connection: psycopg.AsyncConnection, organization_uuid: UUID,
                        operation: str, key: str, fingerprint: str, response: dict[str, Any]) -> None:
        await connection.execute(
            "INSERT INTO jobs (organization_id,kind,state,payload,idempotency_key) VALUES (%s,%s,'succeeded',%s,%s)",
            (organization_uuid, operation, json.dumps({"fingerprint": fingerprint, "response": response}), f"{operation}:{key}"),
        )

    @staticmethod
    def _serialize(row: dict[str, Any]) -> dict[str, Any]:
        return {key: (_iso(value) if hasattr(value, "isoformat") else str(value) if isinstance(value, UUID) else value) for key, value in row.items()}

    def _thread_summary(self, row: dict[str, Any]) -> dict[str, Any]:
        attributes = row.get("attributes") or {}
        qualification = attributes.get("qualification")
        return {"id": str(row["id"]), "channel": row["channel"], "consumer": {
            "id": str(row["consumer_id"]), "display_name": row["display_name"] or "Contato",
            "instagram_username": row["instagram_username"] or "",
            "phone": attributes.get("phone") or (attributes.get("whatsapp") or {}).get("phone")
        }, "status": row["status"], "unread_count": row["unread_count"],
            "updated_at": _iso(row["updated_at"]), "version": 1,
            # When the conversation really happened (the inbox orders and shows this, not the sync time).
            "last_message_at": _iso(row.get("last_message_at") or row["updated_at"]),
            "automation_enabled": row.get("automation_enabled", False), "handoff": row.get("handoff", False),
            "qualification": qualification, "triage": row.get("triage") if isinstance(row.get("triage"), dict) else {}}

    def _pipeline(self, row: dict[str, Any]) -> dict[str, Any]:
        hunter = (row.get("attributes") or {}).get("hunter") or {}
        notes = (row.get("attributes") or {}).get("notes")
        consumer = {"id": str(row["consumer_id"]),
                    "display_name": row["display_name"] or "Contato sem nome",
                    "instagram_username": row["instagram_username"] or None}
        # Instagram found on the company's site or Maps panel; shown only (never used to merge contacts:
        # branches of one business can share a profile).
        found = re.fullmatch(r"https://www\.instagram\.com/([A-Za-z0-9_.]{1,30})/", str(hunter.get("instagram_url") or ""))
        if not consumer["instagram_username"] and found:
            consumer["instagram_username"] = found.group(1)
        if isinstance(notes, str):
            consumer["notes"] = notes
        if (row.get("attributes") or {}).get("no_whatsapp") is True:
            consumer["no_whatsapp"] = True
        for key in ("phone", "email", "whatsapp_url", "source_url", "source", "website_status",
                    "website_url", "research_query", "search_id", "location", "address",
                    "website_evidence", "criterion_status", "enrichment", "provider"):
            if isinstance(hunter.get(key), str):
                consumer[key] = hunter[key]
        for key in ("match_reasons", "website_quality_signals"):
            if isinstance(hunter.get(key), list):
                consumer[key] = [str(item) for item in hunter[key] if isinstance(item, str)][:20]
        if isinstance(hunter.get("website_quality_score"), (int, float)):
            consumer["website_quality_score"] = hunter["website_quality_score"]
        for key in ("rating", "user_rating_count"):
            if isinstance(hunter.get(key), (int, float)) and not isinstance(hunter.get(key), bool):
                consumer[key] = hunter[key]
        met = (row.get("attributes") or {}).get("presencial")
        if isinstance(met, dict) and not hunter:
            # Met face to face (Kiara Presencial): the card's details fill the same fields the CRM shows.
            consumer["source"] = "presencial"
            for key in ("phone", "email", "website_url"):
                if isinstance(met.get(key), str) and met[key]:
                    consumer[key] = met[key]
            if isinstance(met.get("event"), str) and met["event"]:
                consumer["research_query"] = f"Conheceu em: {met['event']}"
            if isinstance(met.get("address"), str) and met["address"]:
                consumer["address"] = met["address"]
            elif isinstance(met.get("city"), str) and met["city"]:
                consumer["address"] = met["city"]
            if isinstance(met.get("maps_url"), str) and met["maps_url"]:
                consumer["source_url"] = met["maps_url"]
            if met.get("website_status") in {"present", "not_listed"}:
                consumer["website_status"] = met["website_status"]
            for key in ("rating", "user_rating_count"):
                if isinstance(met.get(key), (int, float)) and not isinstance(met.get(key), bool):
                    consumer[key] = met[key]
            if isinstance(met.get("instagram"), str) and met["instagram"] and not consumer.get("instagram_username"):
                consumer["instagram_username"] = met["instagram"]
        company = (row.get("attributes") or {}).get("company")
        if isinstance(company, dict):
            consumer["company"] = company
        from ..company_data import lead_fit

        consumer["fit"] = lead_fit(consumer)
        if hunter:
            from ..hunter_research import (
                is_editorial_or_post,
                lead_requirement_gaps,
                normalize_result,
                result_niche_matches,
            )

            source_result = normalize_result({"source": hunter.get("source"), "title": row["display_name"] or "",
                "url": hunter.get("source_url") or "", "summary": hunter.get("niche_evidence_text") or hunter.get("profile_bio") or "",
                "public_data": hunter})
            search = {"query": hunter.get("research_query") or "", "location": hunter.get("location")}
            gaps = lead_requirement_gaps(source_result, search)
            if is_editorial_or_post(source_result):
                gaps.append("business_identity")
            if not result_niche_matches(source_result, search):
                gaps.append("niche_match")
            consumer["prospecting_status"] = "review_required" if gaps else "public_contact"
            consumer["quality_gaps"] = list(dict.fromkeys(gaps))
            if len(consumer["display_name"]) > 140 or "business_identity" in gaps:
                from urllib.parse import urlsplit

                host = urlsplit(hunter.get("source_url") or "").hostname
                consumer["display_name"] = f"Contato a revisar · {host}" if host else "Contato a revisar"
        return {"id": str(row["id"]), "consumer": consumer,
            "qualification": (row.get("attributes") or {}).get("qualification"),
            "stage": row["stage"], "next_action": row["next_action"],
            "next_action_at": _iso(row.get("next_action_at")), "activities": row.get("activities") or [],
            "version": row["version"], "updated_at": _iso(row["updated_at"])}
