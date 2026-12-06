"""KIARA Marketing: the module for marketing agencies.

An agency sells recurring work to many clients. This keeps its client portfolio (monthly fee, status, renewal date,
what it manages) and the deliveries it owes each client (posts, reels, campaigns, reports) with due date and approval
status, and sums up what the owner checks every morning: recurring revenue, late deliveries, clients at risk and
contracts about to renew. Stored in marketing_clients and marketing_deliverables (migration 0041).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .adapters.postgres import PostgresRepository, _iso, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

ClientStatus = Literal["onboarding", "active", "at_risk", "paused", "churned"]
DeliverableKind = Literal["post", "reels", "stories", "campaign", "ads", "blog", "email", "report", "other"]
DeliverableStatus = Literal["todo", "production", "review", "approved", "published"]

# Clients the agency still bills and serves (paused and churned ones leave the revenue).
BILLED_STATUSES = {"onboarding", "active", "at_risk"}
DONE_STATUSES = {"approved", "published"}
RENEWAL_WINDOW_DAYS = 30
WRITE_ROLES = {"owner", "admin", "operator"}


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

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Informe o que será entregue.")
        return value.strip()

    @field_validator("channel", "owner", "notes")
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
        "notes": row["notes"], "created_at": _iso(row["created_at"]), "updated_at": _iso(row["updated_at"]),
    }


def _deliverable_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]), "client_id": str(row["client_id"]), "title": row["title"], "kind": row["kind"],
        "channel": row["channel"], "due_date": row["due_date"].isoformat() if row["due_date"] else None,
        "status": row["status"], "owner": row["owner"], "notes": row["notes"],
        "created_at": _iso(row["created_at"]), "updated_at": _iso(row["updated_at"]),
    }


CLIENT_COLUMNS = ("name", "segment", "contact_name", "contact_phone", "contact_email", "monthly_fee_cents", "status",
                  "services", "renewal_date", "goals", "notes")
DELIVERABLE_COLUMNS = ("client_id", "title", "kind", "channel", "due_date", "status", "owner", "notes")


class MarketingRepository:
    def __init__(self, postgres: PostgresRepository) -> None:
        self._postgres = postgres

    async def snapshot(self, organization_id: str) -> dict[str, Any]:
        async with self._postgres._transaction(organization_id) as connection:
            org = _uuid("organization", organization_id)
            clients = await (await connection.execute(
                "SELECT * FROM marketing_clients WHERE organization_id=%s ORDER BY lower(name) LIMIT 1000", (org,))).fetchall()
            items = await (await connection.execute(
                """SELECT * FROM marketing_deliverables WHERE organization_id=%s
                   ORDER BY due_date NULLS LAST, created_at LIMIT 2000""", (org,))).fetchall()
        return {"clients": [_client_row(row) for row in clients], "deliverables": [_deliverable_row(row) for row in items]}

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
        values = [getattr(data, column) for column in DELIVERABLE_COLUMNS]
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            exists = await (await connection.execute(
                "SELECT 1 FROM marketing_clients WHERE organization_id=%s AND id=%s", (org, data.client_id))).fetchone()
            if not exists:
                raise ApiError(422, "client_not_found", "Escolha um cliente da sua carteira.")
            if deliverable_id is None:
                row = await (await connection.execute(
                    f"INSERT INTO marketing_deliverables(organization_id,{','.join(DELIVERABLE_COLUMNS)}) "
                    f"VALUES (%s,{','.join(['%s'] * len(DELIVERABLE_COLUMNS))}) RETURNING *", (org, *values))).fetchone()
            else:
                row = await (await connection.execute(
                    f"UPDATE marketing_deliverables SET {','.join(f'{column}=%s' for column in DELIVERABLE_COLUMNS)},updated_at=now() "
                    "WHERE organization_id=%s AND id=%s RETURNING *", (*values, org, _parse_id(deliverable_id)))).fetchone()
        if not row:
            raise ApiError(404, "deliverable_not_found", "Entrega não encontrada.")
        return _deliverable_row(row)

    async def delete(self, organization_id: str, table: Literal["marketing_clients", "marketing_deliverables"], item_id: str) -> bool:
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                f"DELETE FROM {table} WHERE organization_id=%s AND id=%s RETURNING id",
                (_uuid("organization", organization_id), _parse_id(item_id)))).fetchone()
        return bool(row)


def _parse_id(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as error:
        raise ApiError(404, "not_found", "Item não encontrado.") from error


def create_marketing_router(repository: MarketingRepository | None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing", tags=["marketing"])

    def repo() -> MarketingRepository:
        if repository is None:
            raise ApiError(503, "marketing_unavailable", "O KIARA Marketing está indisponível no momento.")
        return repository

    def can_write(context: RequestContext) -> None:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "insufficient_role", "Acesso restrito a quem administra a agência.")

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

    @router.post("/deliverables")
    async def create_deliverable(body: DeliverableInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"deliverable": await repo().save_deliverable(context.organization_id, None, body)}

    @router.put("/deliverables/{deliverable_id}")
    async def update_deliverable(deliverable_id: str, body: DeliverableInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return {"deliverable": await repo().save_deliverable(context.organization_id, deliverable_id, body)}

    @router.delete("/deliverables/{deliverable_id}")
    async def delete_deliverable(deliverable_id: str, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        if not await repo().delete(context.organization_id, "marketing_deliverables", deliverable_id):
            raise ApiError(404, "deliverable_not_found", "Entrega não encontrada.")
        return {"deliverable_deleted": True}

    return router
