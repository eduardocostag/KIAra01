"""What Kiara may DO for the business in a WhatsApp conversation, beyond answering: register a booking request,
take an order or open a support ticket. Each one is registered with a short protocol, the customer gets it in the
reply and the team gets a notice (Kiara never confirms a time slot, stock or a fix by herself: the team does).

Which actions Kiara may take is the client's decision, made in Configurações (sales_profiles.service.actions).
When the client did not choose yet, the niche gives the default (a clinic schedules, a store takes orders).
Records live in service_requests (migration 0056).
"""
from __future__ import annotations

import re
import secrets
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from .adapters.postgres import PostgresRepository, _iso, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

Kind = Literal["schedule", "order", "ticket"]

ACTIONS: dict[str, dict[str, Any]] = {
    "schedule": {"label": "Agendar horário", "letter": "A", "notice": "Novo pedido de agendamento",
                 "hint": "Anota o serviço, o dia e o horário que o cliente quer. A equipe confirma.",
                 "required": ["service", "when", "name"],
                 "prompt": 'schedule (pedido de agendamento): campos service (o que quer fazer), when (dia e horário que o cliente '
                           'prefere), name (nome do cliente), notes (opcional). A equipe confirma o horário: nunca diga que já está confirmado.'},
    "order": {"label": "Anotar pedido", "letter": "P", "notice": "Novo pedido",
              "hint": "Anota produtos, quantidades e se é entrega ou retirada. A equipe confirma.",
              "required": ["items", "delivery", "name"],
              "prompt": 'order (pedido): campos items (produtos e quantidades), delivery ("entrega" ou "retirada"), address (obrigatório '
                        'se for entrega), name, notes (opcional). Não confirme estoque, prazo nem valor total que não esteja no conhecimento.'},
    "ticket": {"label": "Abrir chamado", "letter": "C", "notice": "Novo chamado de suporte",
               "hint": "Registra o problema do cliente com protocolo para a equipe resolver.",
               "required": ["problem", "name"],
               "prompt": "ticket (chamado de suporte): campos problem (o que aconteceu, com os detalhes que o cliente deu), name, "
                         "notes (opcional). Não prometa prazo de solução."},
}
FIELDS = {"service", "when", "name", "notes", "items", "delivery", "address", "problem", "slot"}

# What each market usually needs. The client's own choice in Configurações always wins.
NICHE_ACTIONS: dict[str, list[str]] = {
    "odontologia": ["schedule"], "estetica": ["schedule"], "saude": ["schedule"], "imobiliaria": ["schedule"],
    "advocacia": ["schedule"], "academia": ["schedule"], "educacao": ["schedule"], "oficina": ["schedule", "ticket"],
    "contabilidade": ["ticket"], "servicos": ["schedule", "ticket"], "varejo": ["order"],
}
DUPLICATE_MINUTES = 15


def enabled_actions(setup: Any) -> list[str]:
    """The actions turned on for this workspace: the client's choice, or the niche default."""
    chosen = getattr(setup, "actions", None)
    if chosen is not None:
        return [kind for kind in ACTIONS if kind in chosen]
    return list(NICHE_ACTIONS.get(getattr(setup, "niche", "") or "", []))


# Agenda de verdade: google_calendar.CalendarService, set by main.py when the database and the vault exist.
_calendar: Any = None


def use_calendar(service: Any) -> None:
    global _calendar
    _calendar = service


async def schedule_agenda(organization_id: str, enabled: list[str]) -> dict[str, Any] | None:
    """Free slots of the client's Google Calendar for the AI ({"slots": [...], "confirm": bool}); None without it."""
    if "schedule" not in enabled or _calendar is None:
        return None
    try:
        agenda = await _calendar.agenda(organization_id)
    except Exception:  # noqa: BLE001 - without the calendar, scheduling works as before
        return None
    return agenda if agenda and agenda.get("slots") else None


def _schedule_prompt(agenda: dict[str, Any]) -> str:
    from .google_calendar import slot_label

    options = "; ".join(f"[{code}] {slot_label(code)}" for code in agenda["slots"])
    confirm = ('Depois de registrar, diga apenas que vai confirmar na agenda: a confirmação do horário vai automaticamente na mensagem.'
               if agenda.get("confirm") else "A equipe confirma o horário: nunca diga que já está confirmado.")
    return ('schedule (agendamento): campos service (o que quer fazer), when (o dia e horário escolhidos, por extenso), slot (o código '
            'entre colchetes do horário escolhido, exatamente como está na lista), name (nome do cliente), notes (opcional). '
            f"Horários livres na agenda: {options}. Ofereça 2 ou 3 desses e nunca invente outro. Se o cliente quiser um horário fora "
            f"da lista, registre sem slot e diga que a equipe confirma. {confirm}")


def actions_prompt(enabled: list[str], agenda: dict[str, Any] | None = None) -> str:
    """Instructions for the AI, only about the actions this client turned on. Empty when none. With the Google
    Calendar connected, scheduling offers only the free slots."""
    if not enabled:
        return ""
    lines = ["Ações que você pode registrar para a empresa (somente estas; qualquer outro pedido vai para a equipe):"]
    lines += [f"- {_schedule_prompt(agenda) if kind == 'schedule' and agenda else ACTIONS[kind]['prompt']}" for kind in enabled]
    lines.append('Pergunte só o que faltar, um dado por vez. Quando tiver tudo, mostre um resumo curto e peça para o cliente '
                 'confirmar. Só depois que ele confirmar, inclua no JSON o campo "request": {"kind": "...", ...campos}, e na '
                 '"reply" diga que registrou e que a equipe retorna; o número de protocolo é acrescentado automaticamente. '
                 "Nunca registre a mesma coisa duas vezes.")
    return "\n".join(lines)


def normalize_request(raw: Any, enabled: list[str]) -> dict[str, Any] | None:
    """The AI's "request", if it is an enabled action with every required field. Otherwise None (nothing registered)."""
    if not isinstance(raw, dict) or raw.get("kind") not in enabled:
        return None
    kind = raw["kind"]
    data = {key: " ".join(str(raw.get(key) or "").split())[:500] for key in FIELDS if str(raw.get(key) or "").strip()}
    if any(not data.get(field) for field in ACTIONS[kind]["required"]):
        return None
    if kind == "order" and data["delivery"].lower().startswith("entrega") and not data.get("address"):
        return None
    slot = data.pop("slot", "")
    if kind == "schedule" and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", slot.strip("[] ")):
        data["slot"] = slot.strip("[] ")
    return {"kind": kind, "data": data}


def summary(kind: str, data: dict[str, str]) -> str:
    """One line for the team's notice and the requests list."""
    if kind == "schedule":
        return f"{data.get('service', '')} · {data.get('when', '')}"
    if kind == "order":
        place = data.get("address") if data.get("delivery", "").lower().startswith("entrega") else "retirada"
        return f"{data.get('items', '')} · {place}"
    return data.get("problem", "")


async def record_request(connection, org, *, thread_id, consumer_id, customer: str, request: dict[str, Any]) -> str | None:
    """Saves the request and warns the team. Returns the protocol, or None when the same kind was just registered
    in this conversation (the AI asked twice) or it could not be saved. A savepoint keeps the caller's transaction."""
    try:
        async with connection.transaction():
            return await _record(connection, org, thread_id=thread_id, consumer_id=consumer_id, customer=customer, request=request)
    except Exception:  # noqa: BLE001 - e.g. before migration 0056: the reply still goes without a protocol
        return None


async def _record(connection, org, *, thread_id, consumer_id, customer: str, request: dict[str, Any]) -> str | None:
    kind, data = request["kind"], request["data"]
    recent = await (await connection.execute(
        """SELECT protocol FROM service_requests WHERE organization_id=%s AND thread_id=%s AND kind=%s
           AND created_at > now() - make_interval(mins => %s) LIMIT 1""", (org, thread_id, kind, DUPLICATE_MINUTES))).fetchone()
    if recent:
        return None
    action = ACTIONS[kind]
    status, title = "open", None
    if kind == "schedule" and data.get("slot") and _calendar is not None:
        try:
            booked = await _calendar.book(str(org), data["slot"], title=f"{data.get('service', 'Atendimento')} · {customer or data.get('name', '')}",
                                          details=f"Agendado pela Kiara no WhatsApp.\nCliente: {data.get('name', '')}\n{data.get('notes', '')}")
        except Exception:  # noqa: BLE001 - the team confirms by hand
            booked = None
        if booked and booked.get("ok"):
            data = {**data, "when": booked["label"], "agenda": "Confirmado na Google Agenda"}
            status, title = "done", f"Agendado na sua agenda: {customer or 'cliente'}, {booked['label']}"
            request["confirmation"] = f"Agendado: {booked['label']}. Te esperamos!"
        elif booked is not None:
            request["confirmation"] = "Esse horário acabou de ser ocupado. A equipe vai te confirmar outro horário por aqui."
    for _attempt in range(5):
        protocol = f"{action['letter']}-{secrets.randbelow(90000) + 10000}"
        row = await (await connection.execute(
            """INSERT INTO service_requests(organization_id,protocol,kind,status,thread_id,consumer_id,customer_name,data)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (organization_id,protocol) DO NOTHING RETURNING id""",
            (org, protocol, kind, status, thread_id, consumer_id, customer[:160], Jsonb(data)))).fetchone()
        if row:
            break
    else:
        return None
    await connection.execute(
        """INSERT INTO action_requests(organization_id,source,node_id,kind,title,payload,status)
           VALUES(%s,'kiara',%s,'notice',%s,%s,'pending')""",
        (org, f"req:{protocol}", (title or f"{action['notice']} de {customer or 'cliente'}")[:180] + f" ({protocol})",
         Jsonb({"text": summary(kind, data)[:1500], "protocol": protocol, "kind": kind})))
    return protocol


def with_protocol(reply: str, protocol: str | None, request: dict[str, Any] | None = None) -> str:
    """The reply plus, when something was registered, the calendar confirmation (if any) and the protocol."""
    if not protocol or not reply.strip():
        return reply
    confirmation = str((request or {}).get("confirmation") or "")
    return f"{reply.rstrip()}\n{confirmation + chr(10) if confirmation else ''}Protocolo: {protocol}"


# ---------------------------------------------------------------- the team's list

class RequestChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "done", "cancelled"]


class ServiceRequestRepository:
    def __init__(self, postgres: PostgresRepository) -> None:
        self._postgres = postgres

    async def list(self, organization_id: str, status: str) -> list[dict[str, Any]]:
        try:
            async with self._postgres._transaction(organization_id) as connection:
                rows = await (await connection.execute(
                    """SELECT id,protocol,kind,status,thread_id,customer_name,data,created_at,updated_at FROM service_requests
                       WHERE organization_id=%s AND (%s='all' OR status=%s) ORDER BY created_at DESC LIMIT 200""",
                    (_uuid("organization", organization_id), status, status))).fetchall()
        except Exception:  # noqa: BLE001 - before migration 0056
            return []
        return [{"id": str(row["id"]), "protocol": row["protocol"], "kind": row["kind"], "label": ACTIONS[row["kind"]]["label"],
                 "status": row["status"], "thread_id": str(row["thread_id"]) if row["thread_id"] else "",
                 "customer": row["customer_name"], "summary": summary(row["kind"], row["data"] or {}), "data": row["data"] or {},
                 "created_at": _iso(row["created_at"]), "updated_at": _iso(row["updated_at"])} for row in rows]

    async def enabled(self, organization_id: str) -> list[str]:
        """What this workspace turned on (or its niche suggests). Empty before the niche is set: nothing to show."""
        from .service_setup import read_setup
        async with self._postgres._transaction(organization_id) as connection:
            return enabled_actions(await read_setup(connection, _uuid("organization", organization_id)))

    async def update(self, organization_id: str, request_id: str, change: RequestChange) -> dict[str, Any]:
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "UPDATE service_requests SET status=%s,updated_at=now() WHERE organization_id=%s AND id=%s RETURNING id,status",
                (change.status, _uuid("organization", organization_id), _uuid("service_request", request_id)))).fetchone()
        if not row:
            raise ApiError(404, "request_not_found", "Registro não encontrado.")
        return {"id": str(row["id"]), "status": row["status"]}


def action_catalog() -> list[dict[str, str]]:
    return [{"id": kind, "label": item["label"], "hint": item["hint"]} for kind, item in ACTIONS.items()]


Member = Annotated[RequestContext, Depends(authenticated_context)]


def create_service_requests_router(repository: ServiceRequestRepository) -> APIRouter:
    router = APIRouter(tags=["service-requests"])

    @router.get("/v1/service-requests")
    async def list_requests(context: Member, status: Annotated[Literal["open", "done", "cancelled", "all"], Query()] = "open") -> dict[str, Any]:
        return {"items": await repository.list(context.organization_id, status)}

    @router.get("/v1/service-requests/enabled")
    async def enabled(context: Member) -> dict[str, Any]:
        return {"enabled": await repository.enabled(context.organization_id)}

    @router.patch("/v1/service-requests/{request_id}")
    async def change(request_id: str, payload: RequestChange, context: Member) -> dict[str, Any]:
        if context.role not in {"owner", "admin", "operator"}:
            raise ApiError(403, "requests_forbidden", "Seu perfil permite apenas leitura.")
        return await repository.update(context.organization_id, request_id, payload)

    return router
