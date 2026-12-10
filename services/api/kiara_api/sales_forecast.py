"""Kiara Closer, stage 3: the chance of closing each deal, the month's forecast and the win/loss report.

The chance is a clear rule, not a guess from a model: the stage sets the base and each real signal moves it
(proposal opened, hot lead, what is still missing, objections, days without contact). Each deal shows the reasons,
so the owner can see why. Money is the lead's own value, else the proposal's total, else the average deal.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from .adapters.postgres import PostgresRepository, _uuid
from .closer import LOSS_REASONS
from .http.context import RequestContext
from .http.dependencies import authenticated_context

Context = Annotated[RequestContext, Depends(authenticated_context)]
BASE = {"new": 5, "contacted": 10, "qualified": 25, "opportunity": 45}
OPEN = tuple(BASE)
_PRICE = re.compile(r"^R\$\s*([\d.]+(?:,\d{1,2})?)$", re.IGNORECASE)


def proposal_cents(content: dict[str, Any] | None) -> int | None:
    """The proposal's total when every item has a plain price ("R$ 1.500,00")."""
    total = 0
    items = (content or {}).get("items") or []
    for item in items:
        match = _PRICE.match(str((item or {}).get("price") or "").strip())
        if not match:
            return None
        total += round(float(match.group(1).replace(".", "").replace(",", ".")) * 100)
    return total or None


def chance(stage: str, *, sheet: dict[str, Any] | None = None, proposal: dict[str, Any] | None = None,
           temperature: str = "", idle_days: int = 0) -> tuple[int, list[str]]:
    """(percent, reasons). Won = 100, lost = 0."""
    if stage == "won":
        return 100, ["Venda fechada"]
    if stage == "lost":
        return 0, ["Venda perdida"]
    score, reasons = BASE.get(stage, 5), []
    if proposal:
        if proposal.get("views"):
            bonus = 25 if proposal["views"] >= 3 else 20
            score += bonus
            reasons.append(f"Abriu a proposta {proposal['views']}×")
        elif proposal.get("sent_at"):
            score += 10
            reasons.append("Proposta enviada, ainda não aberta")
    if temperature == "hot":
        score += 10
        reasons.append("Lead quente")
    elif temperature == "cold":
        score -= 10
        reasons.append("Lead frio")
    sheet = sheet or {}
    missing = [item for item in sheet.get("missing") or [] if isinstance(item, str)][:4]
    if missing and stage in {"qualified", "opportunity"}:
        score -= 4 * len(missing)
        reasons.append("Falta saber: " + ", ".join(missing).lower())
    objections = [item for item in sheet.get("objections") or [] if isinstance(item, str)]
    if objections:
        score -= min(9, 3 * len(objections))
        reasons.append(f"{len(objections)} objeção(ões)")
    if idle_days > 14:
        score -= 20
        reasons.append(f"{idle_days} dias sem contato")
    elif idle_days > 7:
        score -= 10
        reasons.append(f"{idle_days} dias sem contato")
    return max(2, min(95, score)), reasons


_DEALS_SQL = """
SELECT p.id, p.stage, p.deal_value_cents, p.created_at, p.updated_at, c.display_name, c.attributes,
       d.sheet, pr.content AS proposal_content, pr.views, pr.sent_at,
       (SELECT max(m.sent_at) FROM conversation_threads t JOIN messages m
          ON m.organization_id=t.organization_id AND m.thread_id=t.id
        WHERE t.organization_id=p.organization_id AND t.consumer_id=p.consumer_id) AS last_message_at
FROM pipeline_entries p
JOIN consumers c ON c.organization_id=p.organization_id AND c.id=p.consumer_id
LEFT JOIN deal_sheets d ON d.organization_id=p.organization_id AND d.pipeline_entry_id=p.id
LEFT JOIN proposals pr ON pr.organization_id=p.organization_id AND pr.pipeline_entry_id=p.id
WHERE p.organization_id=%(org)s AND (p.stage = ANY(%(stages)s) OR p.id = ANY(%(ids)s))
"""


def deal_view(row: dict[str, Any], average: int, now: datetime) -> dict[str, Any]:
    attributes = row.get("attributes") or {}
    temperature = str(((attributes.get("qualification") or {}).get("temperature")) or "")
    last = max([value for value in (row.get("last_message_at"), row.get("updated_at")) if value] or [now])
    proposal = {"views": row.get("views") or 0, "sent_at": row.get("sent_at")} if row.get("proposal_content") else None
    percent, reasons = chance(row["stage"], sheet=row.get("sheet"), proposal=proposal, temperature=temperature,
                              idle_days=max(0, (now - last).days))
    value, source = row.get("deal_value_cents"), "lead"
    if value is None and (total := proposal_cents(row.get("proposal_content"))):
        value, source = total, "proposal"
    if value is None:
        value, source = average or 0, "average"
    return {"id": str(row["id"]), "name": row.get("display_name") or "Contato", "stage": row["stage"], "chance": percent,
            "reasons": reasons, "value_cents": int(value), "value_source": source,
            "expected_cents": round(int(value) * percent / 100)}


class SalesForecast:
    def __init__(self, postgres: PostgresRepository) -> None:
        self._postgres = postgres

    async def _average(self, connection, org) -> int:
        row = await (await connection.execute(
            "SELECT average_deal_cents FROM sales_profiles WHERE organization_id=%s", (org,))).fetchone()
        return int((row or {}).get("average_deal_cents") or 0)

    async def deal(self, context: RequestContext, entry_id: str) -> dict[str, Any] | None:
        org, entry = _uuid("organization", context.organization_id), _uuid("pipeline", entry_id)
        async with self._postgres._transaction(context.organization_id) as connection:
            rows = await (await connection.execute(_DEALS_SQL, {"org": org, "stages": [], "ids": [entry]})).fetchall()
            average = await self._average(connection, org)
        return deal_view(dict(rows[0]), average, datetime.now(UTC)) if rows else None

    async def report(self, context: RequestContext, days: int, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        org = _uuid("organization", context.organization_id)
        month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        async with self._postgres._transaction(context.organization_id) as connection:
            average = await self._average(connection, org)
            rows = await (await connection.execute(_DEALS_SQL, {"org": org, "stages": list(OPEN), "ids": []})).fetchall()
            closed = await (await connection.execute(
                """SELECT DISTINCT ON (e.pipeline_entry_id) e.pipeline_entry_id, e.to_stage, e.created_at, p.created_at AS started,
                          p.deal_value_cents, pr.content AS proposal_content, d.sheet
                   FROM pipeline_stage_events e
                   JOIN pipeline_entries p ON p.organization_id=e.organization_id AND p.id=e.pipeline_entry_id
                   LEFT JOIN proposals pr ON pr.organization_id=p.organization_id AND pr.pipeline_entry_id=p.id
                   LEFT JOIN deal_sheets d ON d.organization_id=p.organization_id AND d.pipeline_entry_id=p.id
                   WHERE e.organization_id=%s AND e.to_stage IN ('won','lost') AND p.stage=e.to_stage
                     AND e.created_at >= least(%s, now() - make_interval(days => %s))
                   ORDER BY e.pipeline_entry_id, e.created_at DESC""", (org, month, days))).fetchall()
            reached = await (await connection.execute(
                """SELECT to_stage, count(DISTINCT pipeline_entry_id) AS total FROM pipeline_stage_events
                   WHERE organization_id=%s AND created_at >= now() - make_interval(days => %s) GROUP BY to_stage""",
                (org, days))).fetchall()
        deals = [deal_view(dict(row), average, now) for row in rows]
        since = now.timestamp() - days * 86400

        def value(row) -> int:
            if row["deal_value_cents"] is not None:
                return int(row["deal_value_cents"])
            return proposal_cents(row["proposal_content"]) or average

        period = [row for row in closed if row["created_at"].timestamp() >= since]
        won = [row for row in period if row["to_stage"] == "won"]
        lost = [row for row in period if row["to_stage"] == "lost"]
        reasons: dict[str, int] = {}
        for row in lost:
            key = ((row.get("sheet") or {}).get("loss") or {}).get("reason") or "sem_motivo"
            reasons[key] = reasons.get(key, 0) + 1
        month_won = [row for row in closed if row["to_stage"] == "won" and row["created_at"] >= month]
        open_deals = [deal for deal in deals if deal["stage"] != "new"]
        cycle = [max(0, (row["created_at"] - row["started"]).days) for row in won]
        return {
            "days": days,
            "forecast_cents": sum(deal["expected_cents"] for deal in open_deals),
            "pipeline_cents": sum(deal["value_cents"] for deal in open_deals),
            "month_won_cents": sum(value(row) for row in month_won), "month_won": len(month_won),
            "won": len(won), "lost": len(lost), "won_cents": sum(value(row) for row in won),
            "win_rate": round(100 * len(won) / (len(won) + len(lost))) if won or lost else None,
            "average_days_to_win": round(sum(cycle) / len(cycle)) if cycle else None,
            "loss_reasons": sorted(({"reason": key, "label": LOSS_REASONS.get(key, "Sem motivo"), "total": total}
                                    for key, total in reasons.items()), key=lambda item: -item["total"]),
            "reached": {row["to_stage"]: int(row["total"]) for row in reached},
            "deals": sorted(open_deals, key=lambda deal: -deal["expected_cents"])[:8],
            "estimated": any(deal["value_source"] == "average" for deal in open_deals),
        }


def create_forecast_router(service: SalesForecast) -> APIRouter:
    router = APIRouter(tags=["closer"])

    @router.get("/v1/deals/report")
    async def report(context: Context, days: Annotated[int, Query(ge=7, le=365)] = 30) -> dict[str, Any]:
        return await service.report(context, days)

    return router
