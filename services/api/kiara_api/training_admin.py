"""Administração → Treinamento: what Kiara has learned, her exam and the notes she suggests (Kiara team only).

- GET  /v1/admin/training                     every note in use (shipped, Obsidian, approved), the exam and its last grades,
                                              the suggested notes waiting for approval
- POST /v1/admin/training/exam/{scenario}     one scenario answered without and with the training, graded 0-10 by an AI
                                              judge; kept in kiara_training_exams so the panel shows before and after
- POST /v1/admin/training/notes/{id}/approve  a suggested note starts being used (or /discard)
- POST /v1/admin/training/suggest             Kiara looks at why deals were lost across companies (counts only) and writes
                                              a note for the most common reason not yet suggested (also run by the
                                              learning tick, see learning.py)
"""
from __future__ import annotations

import math
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends

from . import training
from .adapters.postgres import PostgresRepository, _iso
from .http.context import RequestContext
from .http.dependencies import system_administrator_context
from .http.errors import ApiError

Ask = Callable[[list[dict[str, str]]], Awaitable[str]]
Admin = Annotated[RequestContext, Depends(system_administrator_context)]
MIN_COMPANIES = 2      # a reason becomes a lesson only when it happened in at least 2 companies
MIN_LOSSES = 3
SUGGEST_EVERY = timedelta(days=14)  # the same reason is suggested again at most every two weeks

# Why deals were lost in one company in the last 90 days: counts only, nothing about the people.
LOSS_COUNTS = """
SELECT sheet->'loss'->>'reason' AS reason, count(*) AS total FROM deal_sheets
 WHERE organization_id=%s AND sheet ? 'loss' AND updated_at > now() - interval '90 days'
 GROUP BY 1
"""


async def _default_ask(conversation: list[dict[str, str]]) -> str:
    from .outreach_ai import default_ask

    return await default_ask(conversation)


def loss_totals(per_company: list[dict[str, int]]) -> list[dict[str, Any]]:
    """{reason: losses} of each company -> reasons with their losses and companies, most common first."""
    merged: dict[str, dict[str, int]] = {}
    for counts in per_company:
        for reason, total in counts.items():
            if total <= 0:
                continue
            item = merged.setdefault(reason, {"losses": 0, "companies": 0})
            item["losses"] += total
            item["companies"] += 1
    return sorted(({"reason": reason, **values} for reason, values in merged.items()), key=lambda item: -item["losses"])


class TrainingService:
    def __init__(self, postgres: PostgresRepository | None, ask: Ask = _default_ask,
                 now: Callable[[], datetime] | None = None) -> None:
        self._postgres, self._ask = postgres, ask
        self._now = now or (lambda: datetime.now(UTC))

    def _db(self) -> PostgresRepository:
        if self._postgres is None:
            raise ApiError(503, "training_store_unavailable", "Banco de dados não configurado.")
        return self._postgres

    async def overview(self) -> dict[str, Any]:
        async with await self._db()._connect() as connection:
            stored = [dict(row) for row in await (await connection.execute(
                "SELECT id,source,path,body,status,reason,created_at FROM kiara_training_notes WHERE status<>'discarded' "
                "ORDER BY status DESC, created_at DESC LIMIT 300")).fetchall()]
            exams = [dict(row) for row in await (await connection.execute(
                """SELECT DISTINCT ON (scenario) scenario,with_grade,without_grade,with_reply,without_reply,missing,created_at
                   FROM kiara_training_exams ORDER BY scenario, created_at DESC""")).fetchall()]
        notes = [{"id": None, "source": "kiara", "status": "active", "path": note.path, "title": note.title,
                  "roles": sorted(note.roles), "body": note.body} for note in training.load()]
        suggestions = []
        for row in stored:
            note = training.parse(row["body"], row["path"])
            item = {"id": str(row["id"]), "source": row["source"], "status": row["status"], "path": row["path"],
                    "title": note.title if note else row["path"], "roles": sorted(note.roles) if note else [],
                    "body": note.body if note else row["body"], "reason": row["reason"], "created_at": _iso(row["created_at"])}
            (suggestions if row["status"] == "suggested" else notes).append(item)
        last = {row["scenario"]: row for row in exams}
        scenarios = [{"name": item["name"], "title": item["title"], "role": item["role"], "conversation": item.get("conversa", ""),
                      "last": _exam_row(last[item["name"]]) if item["name"] in last else None} for item in training.scenarios()]
        return {"notes": notes, "suggestions": suggestions, "scenarios": scenarios}

    async def exam(self, name: str) -> dict[str, Any]:
        item = next((entry for entry in training.scenarios() if entry["name"] == name), None)
        if not item:
            raise ApiError(404, "scenario_not_found", "Cenário não encontrado.")
        await training.refresh(self._postgres)
        taught = training.block(item["role"], item.get("conversa", ""))
        result: dict[str, Any] = {}
        for label, extra in (("without", ""), ("with", taught)):
            reply = (await self._ask(training.exam_answer_prompt(item, extra)) or "").strip()
            if not reply:
                raise ApiError(502, "exam_unavailable", "A IA não respondeu agora. Tente de novo em instantes.")
            grade, missing = training.exam_grade(await self._ask(training.exam_judge_prompt(item, reply)))
            result[label] = {"reply": reply[:2000], "grade": None if math.isnan(grade) else grade, "missing": missing}
        notes = len(training.pick(item["role"], item.get("conversa", "")))
        async with await self._db()._connect() as connection:
            await connection.execute(
                """INSERT INTO kiara_training_exams(scenario,with_grade,without_grade,with_reply,without_reply,missing,notes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (name, result["with"]["grade"], result["without"]["grade"], result["with"]["reply"], result["without"]["reply"],
                 result["with"]["missing"][:500], notes))
        return {"scenario": name, "title": item["title"], "notes": notes, **result}

    async def decide(self, note_id: UUID, approve: bool) -> dict[str, Any]:
        async with await self._db()._connect() as connection:
            row = await (await connection.execute(
                """UPDATE kiara_training_notes SET status=%s, updated_at=now() WHERE id=%s AND status='suggested'
                   RETURNING id""", ("active" if approve else "discarded", note_id))).fetchone()
        if not row:
            raise ApiError(404, "suggestion_not_found", "Sugestão não encontrada ou já decidida.")
        await training.refresh(self._postgres, force=True)
        return await self.overview()

    async def save_vault(self, files: dict[str, str]) -> int:
        """The Obsidian folder "Ensinar a Kiara/Treinamento" replaces the vault notes (called when the vault syncs)."""
        notes = training.vault_notes(files)
        async with await self._db()._connect() as connection, connection.transaction():
            await connection.execute("DELETE FROM kiara_training_notes WHERE source='vault'")
            for path, body in notes.items():
                await connection.execute(
                    """INSERT INTO kiara_training_notes(source,path,body,status) VALUES ('vault',%s,%s,'active')
                       ON CONFLICT (path) DO UPDATE SET body=EXCLUDED.body, status='active', source='vault', updated_at=now()""",
                    (path, body))
        await training.refresh(self._postgres, force=True)
        return len(notes)

    async def suggest(self, per_company: list[dict[str, int]]) -> dict[str, Any]:
        """One new note for the most common loss reason (≥2 companies, ≥3 losses) not suggested in the last two weeks."""
        from .closer import LOSS_REASONS

        totals = [item for item in loss_totals(per_company)
                  if item["companies"] >= MIN_COMPANIES and item["losses"] >= MIN_LOSSES and item["reason"] in LOSS_REASONS]
        if not totals:
            return {"suggested": 0, "reason": ""}
        async with await self._db()._connect() as connection:
            recent = {row["path"].split("/")[1] for row in await (await connection.execute(
                "SELECT path FROM kiara_training_notes WHERE source='learned' AND created_at > %s",
                (self._now() - SUGGEST_EVERY,))).fetchall() if row["path"].count("/") >= 2}
        choice = next((item for item in totals if item["reason"] not in recent), None)
        if not choice:
            return {"suggested": 0, "reason": ""}
        label = LOSS_REASONS[choice["reason"]]
        titles = [note.title for note in training.load()]
        body = training.suggested_note(await self._ask(training.suggestion_prompt(label, choice["losses"], choice["companies"], titles)))
        if not body:
            return {"suggested": 0, "reason": choice["reason"]}
        path = f"aprendido/{choice['reason']}/{self._now().strftime('%Y-%m-%d')}.md"
        why = f"{choice['losses']} vendas perdidas por \"{label}\" em {choice['companies']} empresas nos últimos 90 dias."
        async with await self._db()._connect() as connection:
            await connection.execute(
                """INSERT INTO kiara_training_notes(source,path,body,status,reason) VALUES ('learned',%s,%s,'suggested',%s)
                   ON CONFLICT (path) DO NOTHING""", (path, body, why))
        return {"suggested": 1, "reason": choice["reason"]}

    async def suggest_now(self) -> dict[str, Any]:
        """Same as the learning tick: read the loss counts of every company (each inside its own tenant), then suggest."""
        from .adapters.postgres import _uuid

        db = self._db()
        async with await db._connect() as connection:
            registry = await (await connection.execute(
                "SELECT organization_id FROM learning_workspaces ORDER BY last_activity_at DESC LIMIT 200")).fetchall()
        per_company = []
        for row in registry:
            organization_id = str(row["organization_id"])
            try:
                async with db._transaction(organization_id) as connection:
                    rows = await (await connection.execute(LOSS_COUNTS, (_uuid("organization", organization_id),))).fetchall()
                per_company.append({str(item["reason"]): int(item["total"]) for item in rows if item["reason"]})
            except Exception:  # noqa: BLE001, S112 - one company (no Closer tables yet) never stops the others
                continue
        return await self.suggest(per_company)


def _exam_row(row: dict[str, Any]) -> dict[str, Any]:
    return {"with_grade": float(row["with_grade"]) if row["with_grade"] is not None else None,
            "without_grade": float(row["without_grade"]) if row["without_grade"] is not None else None,
            "with_reply": row["with_reply"], "without_reply": row["without_reply"], "missing": row["missing"],
            "at": _iso(row["created_at"])}


def create_training_router(service: TrainingService) -> APIRouter:
    router = APIRouter(prefix="/v1/admin/training", tags=["training"])

    @router.get("")
    async def overview(_context: Admin) -> dict[str, Any]:
        return await service.overview()

    @router.post("/exam/{scenario}")
    async def exam(scenario: str, _context: Admin) -> dict[str, Any]:
        return await service.exam(scenario[:120])

    @router.post("/notes/{note_id}/approve")
    async def approve(note_id: UUID, _context: Admin) -> dict[str, Any]:
        return await service.decide(note_id, True)

    @router.post("/notes/{note_id}/discard")
    async def discard(note_id: UUID, _context: Admin) -> dict[str, Any]:
        return await service.decide(note_id, False)

    @router.post("/suggest")
    async def suggest(_context: Admin) -> dict[str, Any]:
        found = await service.suggest_now()
        return {**found, **await service.overview()}

    return router
