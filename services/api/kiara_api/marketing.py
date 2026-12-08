"""KIARA Marketing: the module for marketing agencies.

An agency sells recurring work to many clients. This keeps its client portfolio (monthly fee, status, renewal date,
what it manages) and the deliveries it owes each client (posts, reels, campaigns, reports) with due date and approval
status, and sums up what the owner checks every morning: recurring revenue, late deliveries, clients at risk and
contracts about to renew. Stored in marketing_clients and marketing_deliverables (migration 0041).

Approval link (migration 0042): each client gets one secret link, no login, where it sees what waits for its
approval (link to the art and the text) and approves or asks for changes. The answer moves the delivery
(approved, or back to production) and is kept in marketing_feedback for the agency.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from math import ceil
from typing import Annotated, Any, Awaitable, Callable, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .adapters.postgres import PostgresRepository, _iso, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .marketing_calendar import commemorative_dates, month_bounds, parse_plan, plan_prompt, publishing_days
from .marketing_publishing import queue_publish

ClientStatus = Literal["onboarding", "active", "at_risk", "paused", "churned"]
DeliverableKind = Literal["post", "reels", "stories", "campaign", "ads", "blog", "email", "report", "other"]
DeliverableStatus = Literal["todo", "production", "review", "approved", "published"]

# Clients the agency still bills and serves (paused and churned ones leave the revenue).
BILLED_STATUSES = {"onboarding", "active", "at_risk"}
DONE_STATUSES = {"approved", "published"}
RENEWAL_WINDOW_DAYS = 30
WRITE_ROLES = {"owner", "admin", "operator"}
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
Decision = Literal["approved", "changes"]
BRASILIA = timezone(timedelta(hours=-3))
Ask = Callable[[list[dict[str, str]]], Awaitable[str]]


async def default_ask(conversation: list[dict[str, str]]) -> str:
    from .chat import complete_conversation

    text, _model = await complete_conversation(conversation, max_tokens=6000)
    return text


def _clean(value: str) -> str:
    return value.strip()


class ClientInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=120)
    segment: str = Field(default="", max_length=80)
    contact_name: str = Field(default="", max_length=120)
    contact_phone: str = Field(default="", max_length=40)
    contact_email: str = Field(default="", max_length=200)
    monthly_fee_cents: int = Field(default=0, ge=0, le=100_000_000_000)
    status: ClientStatus = "active"
    services: list[str] = Field(default_factory=list, max_length=20)
    renewal_date: date | None = None
    goals: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=4000)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Informe o nome do cliente.")
        return value.strip()

    @field_validator("segment", "contact_name", "contact_phone", "contact_email", "goals", "notes")
    @classmethod
    def _strip(cls, value: str) -> str:
        return _clean(value)

    @field_validator("services")
    @classmethod
    def _services(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for item in value:
            item = item.strip()[:60]
            if item and item.lower() not in {existing.lower() for existing in seen}:
                seen.append(item)
        return seen


class MediaItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field(min_length=10, max_length=1000, pattern=r"^https://\S+$")
    type: Literal["image", "video"] = "image"
    name: str = Field(default="", max_length=200)


class DeliverableInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    client_id: UUID
    title: str = Field(min_length=1, max_length=200)
    kind: DeliverableKind = "post"
    channel: str = Field(default="", max_length=40)
    due_date: date | None = None
    status: DeliverableStatus = "todo"
    owner: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=4000)
    preview_url: str = Field(default="", max_length=1000)
    caption: str = Field(default="", max_length=4000)
    # Automatic publishing (marketing_publishing.py). None keeps what is stored, so a quick status change keeps the files.
    media: list[MediaItem] | None = Field(default=None, max_length=10)
    publish_at: datetime | None = None
    publish_targets: list[Literal["instagram", "facebook", "tiktok"]] | None = None
    publish_enabled: bool | None = None

    @field_validator("preview_url")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.strip()
        if value and not re.match(r"^https?://\S+$", value):
            raise ValueError("O link da arte precisa começar com https://")
        return value

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Informe o que será entregue.")
        return value.strip()

    @field_validator("channel", "owner", "notes", "caption")
    @classmethod
    def _strip(cls, value: str) -> str:
        return _clean(value)


def summarize(clients: list[dict[str, Any]], deliverables: list[dict[str, Any]], today: date) -> dict[str, Any]:
    """What the agency owner looks at first. Dates arrive as ISO strings (YYYY-MM-DD) or None."""
    billed = [client for client in clients if client["status"] in BILLED_STATUSES]
    horizon = today + timedelta(days=RENEWAL_WINDOW_DAYS)
    renewals = [client for client in billed if client.get("renewal_date")
                and today <= date.fromisoformat(client["renewal_date"]) <= horizon]
    open_items = [item for item in deliverables if item["status"] not in DONE_STATUSES]
    late = [item for item in open_items if item.get("due_date") and date.fromisoformat(item["due_date"]) < today]
    week = [item for item in open_items if item.get("due_date")
            and today <= date.fromisoformat(item["due_date"]) <= today + timedelta(days=7)]
    late_by_client: dict[str, int] = {}
    for item in late:
        late_by_client[item["client_id"]] = late_by_client.get(item["client_id"], 0) + 1
    return {
        "active_clients": len(billed),
        "monthly_revenue_cents": sum(int(client["monthly_fee_cents"]) for client in billed),
        "average_fee_cents": round(sum(int(client["monthly_fee_cents"]) for client in billed) / len(billed)) if billed else 0,
        "at_risk_clients": sum(1 for client in clients if client["status"] == "at_risk"),
        "renewals_next_30_days": len(renewals),
        "open_deliverables": len(open_items),
        "late_deliverables": len(late),
        "due_this_week": len(week),
        "waiting_approval": sum(1 for item in deliverables if item["status"] == "review"),
        "late_by_client": late_by_client,
    }


def _client_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]), "name": row["name"], "segment": row["segment"], "contact_name": row["contact_name"],
        "contact_phone": row["contact_phone"], "contact_email": row["contact_email"],
        "monthly_fee_cents": int(row["monthly_fee_cents"]), "status": row["status"], "services": list(row["services"] or []),
        "renewal_date": row["renewal_date"].isoformat() if row["renewal_date"] else None, "goals": row["goals"],
        "notes": row["notes"], "approval_token": row.get("approval_token"),
        "fb_page_id": row.get("fb_page_id") or "", "fb_page_name": row.get("fb_page_name") or "",
        "ig_user_id": row.get("ig_user_id") or "", "ig_username": row.get("ig_username") or "",
        "google_ads_customer_id": row.get("google_ads_customer_id") or "", "google_ads_name": row.get("google_ads_name") or "",
        "require_approval": bool(row.get("require_approval", True)), "autopilot": row.get("autopilot") or {},
        "plan": row.get("plan") or {},
        "created_at": _iso(row["created_at"]), "updated_at": _iso(row["updated_at"]),
    }


def _deliverable_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]), "client_id": str(row["client_id"]), "title": row["title"], "kind": row["kind"],
        "channel": row["channel"], "due_date": row["due_date"].isoformat() if row["due_date"] else None,
        "status": row["status"], "owner": row["owner"], "notes": row["notes"],
        "preview_url": row.get("preview_url") or "", "caption": row.get("caption") or "",
        "media": list(row.get("media") or []), "publish_at": _iso(row["publish_at"]) if row.get("publish_at") else None,
        "publish_targets": list(row.get("publish_targets") or []), "publish_status": row.get("publish_status") or "none",
        "publish_error": row.get("publish_error") or "",
        "published_links": {target: (state or {}).get("permalink", "") for target, state in (row.get("publish_result") or {}).items()
                            if isinstance(state, dict) and state.get("state") == "done"},
        "published_at": _iso(row["published_at"]) if row.get("published_at") else None,
        "created_at": _iso(row["created_at"]), "updated_at": _iso(row["updated_at"]),
    }


CLIENT_COLUMNS = ("name", "segment", "contact_name", "contact_phone", "contact_email", "monthly_fee_cents", "status",
                  "services", "renewal_date", "goals", "notes")
DELIVERABLE_COLUMNS = ("client_id", "title", "kind", "channel", "due_date", "status", "owner", "notes", "preview_url", "caption")


def _feedback_row(row: dict[str, Any]) -> dict[str, Any]:
    return {"id": str(row["id"]), "deliverable_id": str(row["deliverable_id"]), "decision": row["decision"],
            "comment": row["comment"], "author": row["author"], "created_at": _iso(row["created_at"])}


def check_publishing(data: "DeliverableInput", client: dict[str, Any]) -> None:
    """What must be true to schedule a post; said in the agency's words before it fails at publishing time."""
    targets = set(data.publish_targets or [])
    if not targets:
        raise ApiError(422, "publish_targets_missing", "Escolha onde publicar: Instagram, Facebook ou TikTok.")
    if data.publish_at is None:
        raise ApiError(422, "publish_at_missing", "Escolha o dia e a hora da publicação.")
    media = data.media or []
    # Accounts not linked to the Meta API are fine: at the time the post becomes "pronto para postar" (assisted).
    if "instagram" in targets:
        if not media:
            raise ApiError(422, "instagram_needs_media", "O Instagram precisa de uma foto ou vídeo anexado.")
        if data.kind == "stories" and len(media) != 1:
            raise ApiError(422, "stories_one_media", "Stories levam um arquivo só (foto ou vídeo).")
    if "tiktok" in targets and not any(getattr(entry, "type", None) == "video" or (isinstance(entry, dict) and entry.get("type") == "video")
                                       for entry in media):
        raise ApiError(422, "tiktok_needs_video", "O TikTok precisa de um vídeo anexado.")


def link_target(link: str) -> set[str]:
    """Which network a pasted post link belongs to (only real Instagram/Facebook links are kept)."""
    host = re.sub(r"^https?://(www\.|m\.)?", "", link.strip().lower()).split("/", 1)[0]
    return ({"instagram"} if host == "instagram.com" else {"facebook"} if host in ("facebook.com", "fb.com", "fb.watch")
            else {"tiktok"} if host in ("tiktok.com", "vm.tiktok.com") else set())


class PublishedInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    link: str = Field(default="", max_length=500)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def brand_from_company(profile: dict[str, Any] | None) -> dict[str, str]:
    """The brand as the company already described it in Minha empresa and Seu negócio (no form to fill twice)."""
    from .outreach_ai import PRESETS
    from .service_setup import NICHES

    profile = profile or {}
    service = profile.get("service") if isinstance(profile.get("service"), dict) else {}
    niche = NICHES.get(str(service.get("niche") or ""), {})
    segment = (str(service.get("niche_other") or "").strip() if service.get("niche") == "outro" or not niche else niche["label"])
    preset = str(profile.get("segment") or "").strip()
    segment = segment or (PRESETS[preset]["label"] if preset in PRESETS else preset)
    tone = str(profile.get("tone") or "").strip()
    return {
        "name": str(profile.get("business_name") or "").strip()[:120],
        "segment": segment[:80],
        "goals": str(profile.get("offer") or "").strip()[:2000],
        "notes": f"Tom de voz: {tone}"[:4000] if tone else "",
    }


class MarketingRepository:
    def __init__(self, postgres: PostgresRepository) -> None:
        self._postgres = postgres

    async def snapshot(self, organization_id: str) -> dict[str, Any]:
        async with self._postgres._transaction(organization_id) as connection:
            org = _uuid("organization", organization_id)
            clients = await (await connection.execute(
                "SELECT * FROM marketing_clients WHERE organization_id=%s ORDER BY created_at LIMIT 1000", (org,))).fetchall()
            if not clients:
                # The module is the company's own marketing: its brand is created on first open, named after the business.
                name = "Minha empresa"
                try:
                    async with connection.transaction():
                        profile = await (await connection.execute(
                            "SELECT business_name FROM sales_profiles WHERE organization_id=%s", (org,))).fetchone()
                        name = ((profile or {}).get("business_name") or "").strip()[:120] or name
                except Exception:  # noqa: BLE001 - no profile yet
                    pass
                clients = [await (await connection.execute(
                    """INSERT INTO marketing_clients(organization_id,name,status,require_approval) VALUES (%s,%s,'active',false)
                       RETURNING *""", (org, name))).fetchone()]
            clients[0] = await self._fill_brand(connection, org, clients[0])
            items = await (await connection.execute(
                """SELECT * FROM marketing_deliverables WHERE organization_id=%s
                   ORDER BY due_date NULLS LAST, created_at LIMIT 2000""", (org,))).fetchall()
            feedback = await (await connection.execute(
                "SELECT * FROM marketing_feedback WHERE organization_id=%s ORDER BY created_at DESC LIMIT 500", (org,))).fetchall()
        return {"clients": [_client_row(row) for row in clients], "deliverables": [_deliverable_row(row) for row in items],
                "feedback": [_feedback_row(row) for row in feedback]}

    @staticmethod
    async def _fill_brand(connection: Any, org: Any, brand: dict[str, Any]) -> dict[str, Any]:
        """Blank brand fields come from the company profile; what the client wrote is never overwritten."""
        try:
            async with connection.transaction():
                profile = await (await connection.execute(
                    "SELECT business_name,offer,tone,service,segment FROM sales_profiles WHERE organization_id=%s", (org,))).fetchone()
        except Exception:  # noqa: BLE001 - no profile yet
            return brand
        company = brand_from_company(profile)
        changes = {key: value for key, value in company.items() if value and (
            not str(brand.get(key) or "").strip() or (key == "name" and brand.get(key) == "Minha empresa"))}
        if not changes:
            return brand
        sets = ",".join(f"{key}=%s" for key in changes)  # keys come from brand_from_company, never from input
        return await (await connection.execute(
            f"UPDATE marketing_clients SET {sets},updated_at=now() WHERE organization_id=%s AND id=%s RETURNING *",
            (*changes.values(), org, brand["id"]))).fetchone() or brand

    async def create_link(self, organization_id: str, client_id: str) -> dict[str, Any]:
        """A new secret link for the client; the previous one stops working."""
        token = secrets.token_urlsafe(32)
        org, client = _uuid("organization", organization_id), _parse_id(client_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "UPDATE marketing_clients SET approval_token=%s,updated_at=now() WHERE organization_id=%s AND id=%s RETURNING *",
                (token, org, client))).fetchone()
            if not row:
                raise ApiError(404, "client_not_found", "Cliente não encontrado.")
            await connection.execute("DELETE FROM marketing_approval_links WHERE organization_id=%s AND client_id=%s", (org, client))
            await connection.execute(
                "INSERT INTO marketing_approval_links(token_hash,organization_id,client_id) VALUES (%s,%s,%s)",
                (token_hash(token), org, client))
        return _client_row(row)

    async def revoke_link(self, organization_id: str, client_id: str) -> dict[str, Any]:
        org, client = _uuid("organization", organization_id), _parse_id(client_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "UPDATE marketing_clients SET approval_token=NULL,updated_at=now() WHERE organization_id=%s AND id=%s RETURNING *",
                (org, client))).fetchone()
            if not row:
                raise ApiError(404, "client_not_found", "Cliente não encontrado.")
            await connection.execute("DELETE FROM marketing_approval_links WHERE organization_id=%s AND client_id=%s", (org, client))
        return _client_row(row)

    async def _resolve(self, token: str) -> tuple[str, UUID]:
        """The workspace and client of a link, found before entering the workspace. Unknown links look the same as revoked ones."""
        if not TOKEN_PATTERN.match(token or ""):
            raise ApiError(404, "approval_link_not_found", "Este link de aprovação não existe ou foi desativado pela agência.")
        async with await self._postgres._connect(row_factory=dict_row) as connection:
            row = await (await connection.execute(
                "SELECT organization_id,client_id FROM marketing_approval_links WHERE token_hash=%s", (token_hash(token),))).fetchone()
        if not row:
            raise ApiError(404, "approval_link_not_found", "Este link de aprovação não existe ou foi desativado pela agência.")
        return str(row["organization_id"]), row["client_id"]

    async def public_view(self, token: str) -> dict[str, Any]:
        organization_id, client_id = await self._resolve(token)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            client = await (await connection.execute(
                "SELECT name,approval_token FROM marketing_clients WHERE organization_id=%s AND id=%s", (org, client_id))).fetchone()
            if not client or client["approval_token"] != token:
                raise ApiError(404, "approval_link_not_found", "Este link de aprovação não existe ou foi desativado pela agência.")
            profile = None
            try:
                async with connection.transaction():
                    profile = await (await connection.execute(
                        "SELECT business_name FROM sales_profiles WHERE organization_id=%s", (org,))).fetchone()
            except Exception:  # noqa: BLE001 - no profile table: the page just says "sua agência"
                profile = None
            pending = await (await connection.execute(
                """SELECT * FROM marketing_deliverables WHERE organization_id=%s AND client_id=%s AND status='review'
                   ORDER BY due_date NULLS LAST, created_at LIMIT 100""", (org, client_id))).fetchall()
            ready = await (await connection.execute(
                """SELECT * FROM marketing_deliverables WHERE organization_id=%s AND client_id=%s AND publish_status='ready'
                   ORDER BY publish_at NULLS LAST LIMIT 50""", (org, client_id))).fetchall()
            answered = await (await connection.execute(
                """SELECT f.*, d.title, d.kind FROM marketing_feedback f JOIN marketing_deliverables d
                     ON d.organization_id=f.organization_id AND d.id=f.deliverable_id
                   WHERE f.organization_id=%s AND d.client_id=%s AND f.created_at > now() - interval '60 days'
                   ORDER BY f.created_at DESC LIMIT 30""", (org, client_id))).fetchall()
        return {
            "agency": (profile or {}).get("business_name") or "",
            "client": client["name"],
            "pending": [_public_item(row) for row in pending],
            "ready": [_public_item(row) for row in ready],
            "answered": [{**_feedback_row(row), "title": row["title"], "kind": row["kind"]} for row in answered],
        }

    async def public_decide(self, token: str, deliverable_id: str, decision: Decision, comment: str, author: str) -> dict[str, Any]:
        organization_id, client_id = await self._resolve(token)
        org, item = _uuid("organization", organization_id), _parse_id(deliverable_id)
        async with self._postgres._transaction(organization_id) as connection:
            client = await (await connection.execute(
                "SELECT approval_token FROM marketing_clients WHERE organization_id=%s AND id=%s", (org, client_id))).fetchone()
            if not client or client["approval_token"] != token:
                raise ApiError(404, "approval_link_not_found", "Este link de aprovação não existe ou foi desativado pela agência.")
            row = await (await connection.execute(
                """UPDATE marketing_deliverables SET status=%s,updated_at=now()
                   WHERE organization_id=%s AND id=%s AND client_id=%s AND status='review' RETURNING id""",
                ("approved" if decision == "approved" else "production", org, item, client_id))).fetchone()
            if not row:
                raise ApiError(409, "already_answered", "Esta peça já foi respondida ou não está mais esperando aprovação.")
            await connection.execute(
                "INSERT INTO marketing_feedback(organization_id,deliverable_id,decision,comment,author) VALUES (%s,%s,%s,%s,%s)",
                (org, item, decision, comment, author))
            if decision == "approved":  # scheduled posts go out on time, or right away if the time already passed
                scheduled = await (await connection.execute(
                    """UPDATE marketing_deliverables SET publish_status='scheduled' WHERE organization_id=%s AND id=%s
                       AND publish_status IN ('scheduled','waiting_approval') AND publish_at IS NOT NULL
                       RETURNING greatest(publish_at, now()) AS due""", (org, item))).fetchone()
                if scheduled:
                    await queue_publish(connection, org, item, scheduled["due"])
        return {"ok": True, "decision": decision}

    async def mark_published(self, organization_id: str, deliverable_id: str, link: str = "", client_id: UUID | None = None) -> dict[str, Any]:
        """Someone posted it by hand (assisted publishing): the calendar, the board and the reports count it as published."""
        org, item = _uuid("organization", organization_id), _parse_id(deliverable_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """SELECT publish_targets,publish_result FROM marketing_deliverables WHERE organization_id=%s AND id=%s
                   AND (%s::uuid IS NULL OR client_id=%s::uuid) AND publish_status<>'publishing'""",
                (org, item, client_id, client_id))).fetchone()
            if not row:
                raise ApiError(404, "deliverable_not_found", "Este post não foi encontrado ou está sendo publicado agora.")
            result = dict(row["publish_result"] or {})
            for target in row["publish_targets"] or []:
                if (result.get(target) or {}).get("state") != "done":
                    result[target] = {"state": "done", "permalink": link if link and target in link_target(link) else "", "manual": True}
            row = await (await connection.execute(
                """UPDATE marketing_deliverables SET publish_status='published',status='published',publish_error='',
                     publish_result=%s,published_at=coalesce(published_at,now()),updated_at=now()
                   WHERE organization_id=%s AND id=%s RETURNING *""", (Jsonb(result), org, item))).fetchone()
            await queue_publish(connection, org, item, None)
        return _deliverable_row(row)

    async def public_mark_published(self, token: str, deliverable_id: str, link: str) -> dict[str, Any]:
        organization_id, client_id = await self._resolve(token)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            client = await (await connection.execute(
                "SELECT approval_token FROM marketing_clients WHERE organization_id=%s AND id=%s", (org, client_id))).fetchone()
        if not client or client["approval_token"] != token:
            raise ApiError(404, "approval_link_not_found", "Este link de aprovação não existe ou foi desativado pela agência.")
        await self.mark_published(organization_id, deliverable_id, link, client_id)
        return {"ok": True}

    async def save_client(self, organization_id: str, client_id: str | None, data: ClientInput) -> dict[str, Any]:
        values = [getattr(data, column) for column in CLIENT_COLUMNS]
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            if client_id is None:
                row = await (await connection.execute(
                    f"INSERT INTO marketing_clients(organization_id,{','.join(CLIENT_COLUMNS)}) "
                    f"VALUES (%s,{','.join(['%s'] * len(CLIENT_COLUMNS))}) RETURNING *", (org, *values))).fetchone()
            else:
                row = await (await connection.execute(
                    f"UPDATE marketing_clients SET {','.join(f'{column}=%s' for column in CLIENT_COLUMNS)},updated_at=now() "
                    "WHERE organization_id=%s AND id=%s RETURNING *", (*values, org, _parse_id(client_id)))).fetchone()
        if not row:
            raise ApiError(404, "client_not_found", "Cliente não encontrado.")
        return _client_row(row)

    async def save_deliverable(self, organization_id: str, deliverable_id: str | None, data: DeliverableInput) -> dict[str, Any]:
        columns = list(DELIVERABLE_COLUMNS)
        values: list[Any] = [getattr(data, column) for column in DELIVERABLE_COLUMNS]
        if data.media is not None:
            columns.append("media")
            values.append(Jsonb([item.model_dump() for item in data.media]))
        if data.publish_targets is not None:
            columns.append("publish_targets")
            values.append(sorted(set(data.publish_targets)))
        if data.publish_enabled is not None:
            columns.append("publish_at")
            values.append(data.publish_at if data.publish_enabled else None)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            client = await (await connection.execute(
                "SELECT fb_page_id,ig_user_id FROM marketing_clients WHERE organization_id=%s AND id=%s", (org, data.client_id))).fetchone()
            if not client:
                raise ApiError(422, "client_not_found", "Escolha um cliente da sua carteira.")
            if data.publish_enabled:
                check_publishing(data, client)
            if deliverable_id is None:
                row = await (await connection.execute(
                    f"INSERT INTO marketing_deliverables(organization_id,{','.join(columns)}) "
                    f"VALUES (%s,{','.join(['%s'] * len(columns))}) RETURNING *", (org, *values))).fetchone()
            else:
                row = await (await connection.execute(
                    f"UPDATE marketing_deliverables SET {','.join(f'{column}=%s' for column in columns)},updated_at=now() "
                    "WHERE organization_id=%s AND id=%s RETURNING *", (*values, org, _parse_id(deliverable_id)))).fetchone()
            if not row:
                raise ApiError(404, "deliverable_not_found", "Entrega não encontrada.")
            if data.publish_enabled is not None and row["publish_status"] != "published":
                if data.publish_enabled:
                    row = await (await connection.execute(
                        """UPDATE marketing_deliverables SET publish_status='scheduled',publish_error='',
                           publish_result=CASE WHEN publish_status='failed' THEN '{}'::jsonb ELSE publish_result END
                           WHERE organization_id=%s AND id=%s RETURNING *""", (org, row["id"]))).fetchone()
                    await queue_publish(connection, org, row["id"], row["publish_at"])
                else:
                    row = await (await connection.execute(
                        """UPDATE marketing_deliverables SET publish_status='none',publish_error='' WHERE organization_id=%s AND id=%s
                           AND publish_status<>'publishing' RETURNING *""", (org, row["id"]))).fetchone() or row
                    if row["publish_status"] == "none":
                        await queue_publish(connection, org, row["id"], None)
            if row["publish_status"] == "waiting_approval" and row["status"] == "approved" and row["publish_at"]:
                # approved inside the agency (not on the link): the waiting post goes out now, or at its time
                row = await (await connection.execute(
                    """UPDATE marketing_deliverables SET publish_status='scheduled' WHERE organization_id=%s AND id=%s
                       RETURNING *, greatest(publish_at, now()) AS due""", (org, row["id"]))).fetchone()
                await queue_publish(connection, org, row["id"], row["due"])
        return _deliverable_row(row)

    async def plan_context(self, organization_id: str, client_id: str, first: date, last: date) -> dict[str, Any]:
        """The client, the agency's name and what is already planned for that client in the month."""
        org, client = _uuid("organization", organization_id), _parse_id(client_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "SELECT * FROM marketing_clients WHERE organization_id=%s AND id=%s", (org, client))).fetchone()
            if not row:
                raise ApiError(404, "client_not_found", "Cliente não encontrado.")
            existing = await (await connection.execute(
                """SELECT title,due_date FROM marketing_deliverables WHERE organization_id=%s AND client_id=%s
                   AND due_date BETWEEN %s AND %s ORDER BY due_date""", (org, client, first, last))).fetchall()
            agency = ""
            try:
                async with connection.transaction():
                    profile = await (await connection.execute(
                        "SELECT business_name FROM sales_profiles WHERE organization_id=%s", (org,))).fetchone()
                    agency = (profile or {}).get("business_name") or ""
            except Exception:  # noqa: BLE001 - no profile yet
                agency = ""
        return {"client": _client_row(row), "agency": agency,
                "taken": {item["due_date"] for item in existing},
                "existing": [f"{item['due_date'].strftime('%d/%m')} {item['title']}" for item in existing]}

    async def create_from_plan(self, organization_id: str, client_id: str, posts: list[PlanPost]) -> list[dict[str, Any]]:
        org, client = _uuid("organization", organization_id), _parse_id(client_id)
        created = []
        async with self._postgres._transaction(organization_id) as connection:
            if not await (await connection.execute(
                    "SELECT 1 FROM marketing_clients WHERE organization_id=%s AND id=%s", (org, client))).fetchone():
                raise ApiError(404, "client_not_found", "Cliente não encontrado.")
            for post in posts:
                row = await (await connection.execute(
                    """INSERT INTO marketing_deliverables(organization_id,client_id,title,kind,channel,due_date,status,notes,caption)
                       VALUES (%s,%s,%s,%s,%s,%s,'todo',%s,%s) RETURNING *""",
                    (org, client, post.title.strip(), post.kind, post.channel.strip(), post.due_date, post.idea.strip(),
                     post.caption.strip()))).fetchone()
                created.append(_deliverable_row(row))
        return created

    async def delete(self, organization_id: str, table: Literal["marketing_clients", "marketing_deliverables"], item_id: str) -> bool:
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                f"DELETE FROM {table} WHERE organization_id=%s AND id=%s RETURNING id",
                (_uuid("organization", organization_id), _parse_id(item_id)))).fetchone()
        return bool(row)


def _public_item(row: dict[str, Any]) -> dict[str, Any]:
    """What the agency's client sees: never the internal notes or who made it."""
    return {"id": str(row["id"]), "title": row["title"], "kind": row["kind"], "channel": row["channel"],
            "due_date": row["due_date"].isoformat() if row["due_date"] else None,
            "preview_url": row.get("preview_url") or "", "caption": row.get("caption") or "",
            "media": [{"url": item.get("url"), "type": item.get("type", "image")} for item in (row.get("media") or [])
                      if isinstance(item, dict) and item.get("url")],
            "publish_at": _iso(row["publish_at"]) if row.get("publish_at") else None,
            "publish_targets": list(row.get("publish_targets") or [])}


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    decision: Decision
    comment: str = Field(default="", max_length=2000)
    author: str = Field(default="", max_length=80)

    @field_validator("comment", "author")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    posts_per_week: int = Field(default=3, ge=1, le=7)
    channels: list[str] = Field(default_factory=lambda: ["Instagram"], min_length=1, max_length=5)
    focus: str = Field(default="", max_length=600)

    @field_validator("channels")
    @classmethod
    def _channels(cls, value: list[str]) -> list[str]:
        clean = list(dict.fromkeys(item.strip()[:40] for item in value if item.strip()))
        if not clean:
            raise ValueError("Escolha pelo menos um canal.")
        return clean


class PlanPost(BaseModel):
    model_config = ConfigDict(extra="ignore")

    due_date: date
    title: str = Field(min_length=1, max_length=200)
    kind: DeliverableKind = "post"
    channel: str = Field(default="", max_length=40)
    caption: str = Field(default="", max_length=4000)
    idea: str = Field(default="", max_length=4000)


class PlanAccept(BaseModel):
    model_config = ConfigDict(extra="ignore")

    posts: list[PlanPost] = Field(min_length=1, max_length=31)


def plan_cost(posts: int) -> int:
    """AI quota for one calendar: one "message" for every 5 posts written."""
    return max(1, ceil(posts / 5))


def _parse_id(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as error:
        raise ApiError(404, "not_found", "Item não encontrado.") from error


def create_marketing_router(repository: MarketingRepository | None, *, ask: Ask = default_ask, usage=None,
                            today: Callable[[], date] | None = None, brain: Callable[[str], Ask] | None = None,
                            learned: Callable[[str, str], Awaitable[str]] | None = None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing", tags=["marketing"])
    now = today or (lambda: datetime.now(BRASILIA).date())

    def repo() -> MarketingRepository:
        if repository is None:
            raise ApiError(503, "marketing_unavailable", "O KIARA Marketing está indisponível no momento.")
        return repository

    def can_write(context: RequestContext) -> None:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "insufficient_role", "Acesso restrito a quem administra o marketing da empresa.")

    @router.get("")
    async def overview(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        data = await repo().snapshot(context.organization_id)
        return {**data, "summary": summarize(data["clients"], data["deliverables"], date.today())}

    @router.post("/clients")
    async def create_client(body: ClientInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"client": await repo().save_client(context.organization_id, None, body)}

    @router.put("/clients/{client_id}")
    async def update_client(client_id: str, body: ClientInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"client": await repo().save_client(context.organization_id, client_id, body)}

    @router.delete("/clients/{client_id}")
    async def delete_client(client_id: str, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        if not await repo().delete(context.organization_id, "marketing_clients", client_id):
            raise ApiError(404, "client_not_found", "Cliente não encontrado.")
        return {"deleted": True}

    @router.post("/clients/{client_id}/approval-link")
    async def create_link(client_id: str, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"client": await repo().create_link(context.organization_id, client_id)}

    @router.delete("/clients/{client_id}/approval-link")
    async def revoke_link(client_id: str, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"client": await repo().revoke_link(context.organization_id, client_id)}

    @router.post("/clients/{client_id}/content-plan")
    async def content_plan(client_id: str, body: PlanRequest, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        """Suggested posts for the month; nothing is saved until the agency accepts them."""
        can_write(context)
        first, last = month_bounds(body.month)
        info = await repo().plan_context(context.organization_id, client_id, first, last)
        days = publishing_days(body.month, body.posts_per_week, now(), info["taken"])
        if not days:
            raise ApiError(422, "month_over", "Não sobrou nenhum dia para publicar nesse mês. Escolha o próximo mês.")
        commemorations = commemorative_dates(first.year, first.month)
        if usage:
            await usage.consume(context, "ai_messages", plan_cost(len(days)))
        lessons = await learned(context.organization_id, client_id) if learned else ""
        conversation = plan_prompt(info["client"], info["agency"], days, body.channels, body.focus, commemorations, info["existing"],
                                   lessons)
        posts = parse_plan(await (brain(context.organization_id) if brain else ask)(conversation), days, body.channels)
        if not posts:
            raise ApiError(502, "plan_unavailable", "A Kiara não conseguiu montar o calendário agora. Tente de novo em instantes.")
        return {"month": body.month, "posts": posts,
                "commemorations": [{"date": day.isoformat(), "name": name} for day, name in commemorations]}

    @router.post("/clients/{client_id}/content-plan/accept")
    async def accept_plan(client_id: str, body: PlanAccept, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"deliverables": await repo().create_from_plan(context.organization_id, client_id, body.posts)}

    @router.post("/deliverables")
    async def create_deliverable(body: DeliverableInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"deliverable": await repo().save_deliverable(context.organization_id, None, body)}

    @router.put("/deliverables/{deliverable_id}")
    async def update_deliverable(deliverable_id: str, body: DeliverableInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"deliverable": await repo().save_deliverable(context.organization_id, deliverable_id, body)}

    @router.post("/deliverables/{deliverable_id}/published")
    async def published(deliverable_id: str, body: PublishedInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"deliverable": await repo().mark_published(context.organization_id, deliverable_id, body.link)}

    @router.delete("/deliverables/{deliverable_id}")
    async def delete_deliverable(deliverable_id: str, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        if not await repo().delete(context.organization_id, "marketing_deliverables", deliverable_id):
            raise ApiError(404, "deliverable_not_found", "Entrega não encontrada.")
        return {"deliverable_deleted": True}

    return router


def create_marketing_public_router(repository: MarketingRepository | None) -> APIRouter:
    """The agency's client opens the approval link without an account: the secret in the path is the only key."""
    router = APIRouter(prefix="/v1/public/marketing", tags=["marketing-public"])

    def repo() -> MarketingRepository:
        if repository is None:
            raise ApiError(503, "marketing_unavailable", "A aprovação está indisponível no momento.")
        return repository

    @router.get("/approvals/{token}")
    async def view(token: str) -> dict[str, Any]:
        return await repo().public_view(token)

    @router.post("/approvals/{token}/deliverables/{deliverable_id}")
    async def decide(token: str, deliverable_id: str, body: DecisionInput) -> dict[str, Any]:
        if body.decision == "changes" and not body.comment:
            raise ApiError(422, "comment_required", "Conte o que precisa mudar para a agência ajustar.")
        return await repo().public_decide(token, deliverable_id, body.decision, body.comment, body.author)

    @router.post("/approvals/{token}/deliverables/{deliverable_id}/published")
    async def public_published(token: str, deliverable_id: str, body: PublishedInput) -> dict[str, Any]:
        return await repo().public_mark_published(token, deliverable_id, body.link)

    return router
