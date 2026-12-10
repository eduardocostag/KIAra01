"""Kiara Closer: after the SDR qualifies a lead, Kiara takes the negotiation to the decision.

Turned on per workspace (WhatsApp → Follow-ups → Kiara Closer), in the same approval or automatic mode as the SDR.
When a lead is ready to buy, instead of only calling a person, the Closer:
  - keeps a deal sheet: need, budget, who decides, deadline, objections and what is still missing;
  - answers objections with what the company wrote (Minha empresa, knowledge, "o que ajuda a fechar");
  - sends the proposal through a secret link (/proposta/<token>) and knows when the lead opened it;
  - follows up when the proposal was opened and the lead went quiet;
  - calls the owner to confirm the sale as soon as the customer decides (closing, price and discount are never
    promised beyond what the company wrote).
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

Ask = Callable[[list[dict[str, str]]], Awaitable[str]]
Context = Annotated[RequestContext, Depends(authenticated_context)]
TOKEN = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
NOT_FOUND = "Esta proposta não existe ou foi removida."
WRITERS = {"owner", "admin", "operator"}
FOLLOWUP_AFTER_VIEW = timedelta(hours=3)   # opened the proposal and went quiet: Kiara comes back after this
SHEET_KEYS = ("need", "budget", "decision_maker", "deadline")
LOSS_REASONS = {"preco": "Preço", "prazo": "Prazo", "concorrente": "Escolheu outra empresa", "sem_resposta": "Parou de responder",
                "sem_necessidade": "Não precisa agora", "outro": "Outro motivo"}
_PERCENT = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*%")
SHEET_LABELS = {"need": "Necessidade", "budget": "Orçamento", "decision_maker": "Quem decide", "deadline": "Prazo"}


def _clip(value: Any, size: int) -> str:
    return " ".join(str(value or "").split())[:size].strip()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def site_url() -> str:
    site = os.getenv("KIARA_WEB_URL", "").strip().rstrip("/")
    return site if site.startswith("https://") else "https://kiaraleads.com.br"


def proposal_url(token: str) -> str:
    return f"{site_url()}/proposta/{token}"


# ---------------------------------------------------------------- the deal sheet

def sheet_prompt(company: str, name: str, conversation: str, current: dict[str, Any]) -> list[dict[str, str]]:
    system = (
        "Você é a closer (fechamento de vendas) da empresa descrita abaixo. Leia a conversa de WhatsApp com o lead e "
        "atualize a ficha da negociação, sem inventar nada que não esteja escrito. Responda SOMENTE um JSON com: "
        '"need" (o que o cliente precisa, até 200), "budget" (quanto pode pagar ou como quer pagar, até 120), '
        '"decision_maker" (quem decide, até 120), "deadline" (para quando, até 120), '
        '"objections" (lista de objeções ditas, curtas), "missing" (o que ainda falta saber entre necessidade, '
        'orçamento, quem decide e prazo), "summary" (situação da negociação em 1 a 2 frases), '
        '"next_step" (o próximo passo concreto para fechar, até 160). Campo sem informação fica vazio.\n'
        f"Sobre a empresa: {company[:6000]}"
    )
    known = "\n".join(f"{SHEET_LABELS.get(key, key)}: {value}" for key, value in current.items()
                      if key in SHEET_LABELS and value)
    user = f"Lead: {name or 'Cliente'}\n" + (f"Ficha atual:\n{known}\n" if known else "") + f"Conversa:\n{conversation}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def shape_sheet(data: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    current = current or {}
    sheet = {key: _clip(data.get(key), 200) or _clip(current.get(key), 200) for key in SHEET_KEYS}
    objections = [_clip(item, 160) for item in (data.get("objections") or []) if isinstance(item, str) and _clip(item, 160)]
    sheet["objections"] = list(dict.fromkeys(objections + [item for item in current.get("objections") or [] if isinstance(item, str)]))[:8]
    sheet["missing"] = [SHEET_LABELS[key] for key in SHEET_KEYS if not sheet[key]]
    sheet["summary"] = _clip(data.get("summary"), 400) or _clip(current.get("summary"), 400)
    sheet["next_step"] = _clip(data.get("next_step"), 160) or _clip(current.get("next_step"), 160)
    if isinstance(current.get("loss"), dict):
        sheet["loss"] = current["loss"]
    return sheet


def loss_entry(reason: Any, detail: Any = "", source: str = "kiara") -> dict[str, Any] | None:
    key = str(reason or "").strip().lower()
    if key not in LOSS_REASONS:
        return None
    return {"reason": key, "label": LOSS_REASONS[key], "detail": _clip(detail, 200), "source": source,
            "at": datetime.now(UTC).isoformat()}


async def record_loss(connection, org, entry_id, loss: dict[str, Any]) -> None:
    await connection.execute(
        """INSERT INTO deal_sheets(organization_id,pipeline_entry_id,sheet) VALUES(%s,%s,%s)
           ON CONFLICT (organization_id,pipeline_entry_id) DO UPDATE
             SET sheet=deal_sheets.sheet || EXCLUDED.sheet,updated_at=now()""", (org, entry_id, Jsonb({"loss": loss})))


def negotiation_rules(discount_max: int, alone: bool) -> str:
    if discount_max <= 0:
        return ("Desconto: você não pode oferecer desconto. Se o cliente pedir, diga que vai verificar com a equipe e "
                'preencha "approval" com o pedido dele.')
    if alone:
        return (f"Desconto: só se o cliente pedir ou achar caro, você pode oferecer até {discount_max}% (nunca de cara, "
                f"nunca acima disso). Pedido acima de {discount_max}% ou outra condição fora do escrito: diga que vai "
                'verificar com a equipe e preencha "approval" com o pedido.')
    return ("Desconto: não ofereça você mesma. Se o cliente pedir desconto ou condição fora do escrito, diga que vai "
            f'verificar com a equipe e preencha "approval" com o pedido (a equipe pode dar até {discount_max}%).')


def discount_over(text: str, allowed: int, known: str) -> str:
    """A percentage in the message above the limit (and not written by the company): the message waits for the owner."""
    for match in _PERCENT.findall(text or ""):
        value = float(match.replace(",", "."))
        if value > allowed and match not in (known or ""):
            return f"oferece {match}% e o limite é {allowed}%"
    return ""


def sheet_lines(sheet: dict[str, Any]) -> str:
    lines = [f"{SHEET_LABELS[key]}: {sheet[key]}" for key in SHEET_KEYS if sheet.get(key)]
    if sheet.get("objections"):
        lines.append("Objeções já ditas: " + "; ".join(sheet["objections"]))
    if sheet.get("missing"):
        lines.append("Ainda falta saber: " + ", ".join(sheet["missing"]))
    return "\n".join(lines)


# ---------------------------------------------------------------- the Closer's message

def closer_prompt(company: str, name: str, conversation: str, *, notes: str, sheet: dict[str, Any], proposal: str,
                  followup: str = "", extra: str = "", rules: str = "") -> list[dict[str, str]]:
    goal = followup or "Responda a última mensagem do cliente levando a negociação para a decisão."
    system = (
        "Você é a closer da empresa descrita abaixo: conversa pelo WhatsApp com um lead que já está pronto para comprar e "
        f"leva a negociação até a decisão, como a melhor vendedora da equipe. {goal}\n"
        "Como fechar: responda primeiro o que o cliente disse. Se faltar algo da ficha (necessidade, orçamento, quem decide, "
        "prazo), descubra com naturalidade, uma pergunta por vez. Objeção: reconheça, responda com fatos da empresa "
        "(garantia, casos, condições escritas abaixo) e volte para o próximo passo. Quando o cliente pedir valores ou "
        "estiver pronto, ofereça a proposta (marque \"proposal\": true; o link entra sozinho no fim da mensagem). Feche com "
        "um próximo passo claro e uma pergunta simples de decisão quando fizer sentido.\n"
        "Limites: use só preços, condições, descontos e prazos escritos sobre a empresa; nunca invente desconto, brinde, "
        "garantia ou prazo e nunca prometa algo que só a equipe pode confirmar. Sem pressão falsa (\"última vaga\", "
        "\"só hoje\") a menos que esteja escrito. Se o cliente decidir comprar, agradeça, diga que a equipe já vai "
        "confirmar e marque \"decided\": true.\n"
        "Como escrever: português do Brasil, 1 a 3 frases curtas, tom de uma pessoa real no WhatsApp, sem markdown.\n"
        + (rules + "\n" if rules else "")
        + 'Responda SOMENTE um JSON: {"reply": "texto", "proposal": true|false, "decided": true|false, '
        '"approval": "pedido do cliente que precisa da equipe (desconto, condição), ou vazio", '
        '"pending": "pergunta que você não soube responder, ou vazio", "handoff": true|false, "reason": "motivo"}. '
        "handoff=true (reply vazio) só se o cliente pedir uma pessoa, reclamar ou pedir algo fora do que está escrito.\n"
        f"Sobre a empresa: {company[:7000]}"
        + (f"\nO que ajuda a fechar (escrito pela empresa): {notes[:2500]}" if notes.strip() else "")
        + (f"\nFicha da negociação:\n{sheet_lines(sheet)}" if sheet else "")
        + f"\nProposta: {proposal}"
        + extra
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": f"Lead: {name or 'Cliente'}\nConversa:\n{conversation}"}]


def proposal_state(row: dict[str, Any] | None) -> str:
    if not row:
        return "ainda não enviada."
    if row.get("first_viewed_at"):
        return f"enviada e aberta {row.get('views') or 1} vez(es); o cliente já viu os valores."
    return "enviada, ainda não aberta."


# ---------------------------------------------------------------- service

async def _default_ask(conversation: list[dict[str, str]]) -> str:
    from .outreach_ai import default_ask

    return await default_ask(conversation)


class CloserService:
    def __init__(self, postgres: PostgresRepository, ask: Ask = _default_ask) -> None:
        self._postgres, self._ask = postgres, ask

    # ---- used by the SDR tick, inside its transaction

    @staticmethod
    async def entry_for(connection, org, consumer_id) -> dict[str, Any] | None:
        row = await (await connection.execute(
            "SELECT id,stage FROM pipeline_entries WHERE organization_id=%s AND consumer_id=%s", (org, consumer_id))).fetchone()
        return dict(row) if row else None

    @staticmethod
    async def sheet_of(connection, org, entry_id) -> dict[str, Any]:
        row = await (await connection.execute(
            "SELECT sheet FROM deal_sheets WHERE organization_id=%s AND pipeline_entry_id=%s", (org, entry_id))).fetchone()
        return dict(row["sheet"]) if row else {}

    async def refresh_sheet(self, connection, org, entry_id, ask: Ask, company: str, name: str, conversation: str) -> dict[str, Any]:
        from .sdr import parse_json

        current = await self.sheet_of(connection, org, entry_id)
        try:
            data = parse_json(await ask(sheet_prompt(company, name, conversation, current)))
        except Exception:  # noqa: BLE001 - the deal goes on with the sheet it had
            return current
        sheet = shape_sheet(data, current)
        await connection.execute(
            """INSERT INTO deal_sheets(organization_id,pipeline_entry_id,sheet,analyzed_at) VALUES(%s,%s,%s,now())
               ON CONFLICT (organization_id,pipeline_entry_id) DO UPDATE SET sheet=EXCLUDED.sheet,analyzed_at=now(),updated_at=now()""",
            (org, entry_id, Jsonb(sheet)))
        return sheet

    @staticmethod
    async def proposal_of(connection, org, entry_id) -> dict[str, Any] | None:
        row = await (await connection.execute(
            """SELECT id,token,content,views,first_viewed_at,last_viewed_at,sent_at,updated_at FROM proposals
               WHERE organization_id=%s AND pipeline_entry_id=%s""", (org, entry_id))).fetchone()
        return dict(row) if row else None

    async def ensure_proposal(self, connection, org, entry_id, ask: Ask, note: str = "") -> dict[str, Any]:
        """The lead's proposal link: made once from the company's own services and prices, reused afterwards."""
        existing = await self.proposal_of(connection, org, entry_id)
        if existing:
            return existing
        content = await build_proposal(connection, org, entry_id, ask, note)
        return await save_proposal(connection, org, entry_id, content)


async def build_proposal(connection, org, entry_id, ask: Ask, note: str = "") -> dict[str, Any]:
    from .knowledge import knowledge_context
    from .outreach_ai import account_sender, lead_facts, proposal_prompt, shape_proposal
    from .sdr import parse_json
    from .service_setup import stored_setup

    row = await (await connection.execute(
        """SELECT c.display_name,c.attributes FROM pipeline_entries p JOIN consumers c
             ON c.organization_id=p.organization_id AND c.id=p.consumer_id WHERE p.organization_id=%s AND p.id=%s""",
        (org, entry_id))).fetchone()
    if row is None:
        raise ApiError(404, "pipeline_entry_not_found", "Lead não encontrado no funil.")
    profile = dict(await (await connection.execute(
        "SELECT business_name,sender_name,offer,tone,service FROM sales_profiles WHERE organization_id=%s", (org,))).fetchone() or {})
    if not (profile.get("sender_name") or "").strip():
        profile["sender_name"] = await account_sender(connection, org)
    knowledge = await knowledge_context(connection, org, 3000)
    sheet = await CloserService.sheet_of(connection, org, entry_id)
    setup = stored_setup(profile.get("service"))
    attributes = row["attributes"] or {}
    lead = (row["display_name"] or "Cliente").strip()[:160]
    notes = attributes.get("notes") if isinstance(attributes.get("notes"), str) else ""
    notes = "\n".join(part for part in (notes, sheet_lines(sheet)) if part)
    try:
        data = parse_json(await ask(proposal_prompt(profile, setup, knowledge, lead_facts(lead, attributes), notes, note)))
    except Exception:  # noqa: BLE001 - without the model, the proposal still comes from the company's own list
        data = {}
    content = shape_proposal(data, setup, lead, profile)
    if not content["intro"] and not setup.services:
        raise ApiError(502, "proposal_unavailable", "A Kiara não conseguiu montar a proposta agora. Tente de novo.")
    return content


async def save_proposal(connection, org, entry_id, content: dict[str, Any]) -> dict[str, Any]:
    token = secrets.token_urlsafe(24)
    row = await (await connection.execute(
        """INSERT INTO proposals(organization_id,pipeline_entry_id,token,content) VALUES(%s,%s,%s,%s)
           ON CONFLICT (organization_id,pipeline_entry_id) DO UPDATE SET content=EXCLUDED.content,updated_at=now()
           RETURNING id,token,content,views,first_viewed_at,last_viewed_at,sent_at,updated_at""",
        (org, entry_id, token, Jsonb(content)))).fetchone()
    await connection.execute(
        "INSERT INTO proposal_links(token_hash,organization_id,proposal_id) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
        (token_hash(row["token"]), org, row["id"]))
    return dict(row)


def followup_for_view(proposal: dict[str, Any] | None, last_inbound: datetime | None, last_outbound: datetime | None,
                      now: datetime) -> bool:
    """Opened the proposal after Kiara's last message, said nothing since, and a few hours went by."""
    if not proposal or not proposal.get("last_viewed_at"):
        return False
    viewed = proposal["last_viewed_at"]
    if last_outbound and viewed < last_outbound:
        return False
    if last_inbound and last_inbound > viewed:
        return False
    return now - viewed >= FOLLOWUP_AFTER_VIEW


# ---------------------------------------------------------------- screens and the public page

class ProposalLinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pipeline_entry_id: str = Field(min_length=1, max_length=128)
    proposal: dict[str, Any]


class Deals:
    def __init__(self, postgres: PostgresRepository) -> None:
        self._postgres = postgres

    async def view(self, context: RequestContext, entry: str) -> dict[str, Any]:
        org, entry_id = _uuid("organization", context.organization_id), _uuid("pipeline", entry)
        async with self._postgres._transaction(context.organization_id) as connection:
            sheet = await CloserService.sheet_of(connection, org, entry_id)
            proposal = await CloserService.proposal_of(connection, org, entry_id)
        from .sales_forecast import SalesForecast
        forecast = await SalesForecast(self._postgres).deal(context, entry)
        return {"sheet": sheet or None, "proposal": _proposal_view(proposal),
                "chance": {key: forecast[key] for key in ("chance", "reasons", "value_cents", "value_source", "expected_cents")}
                          if forecast else None}

    async def link(self, context: RequestContext, body: ProposalLinkInput) -> dict[str, Any]:
        """The seller's own proposal (from the proposal window) saved behind a tracked link."""
        if context.role not in WRITERS:
            raise ApiError(403, "forbidden", "Seu acesso não permite enviar propostas.")
        content = _shape_edited(body.proposal)
        org, entry_id = _uuid("organization", context.organization_id), _uuid("pipeline", body.pipeline_entry_id)
        async with self._postgres._transaction(context.organization_id) as connection:
            exists = await (await connection.execute(
                "SELECT 1 FROM pipeline_entries WHERE organization_id=%s AND id=%s", (org, entry_id))).fetchone()
            if not exists:
                raise ApiError(404, "pipeline_entry_not_found", "Lead não encontrado no funil.")
            row = await save_proposal(connection, org, entry_id, content)
            await connection.execute("UPDATE proposals SET sent_at=now() WHERE organization_id=%s AND id=%s", (org, row["id"]))
        return _proposal_view(row)

    async def _resolve(self, token: str) -> tuple[str, Any]:
        if not TOKEN.match(token or ""):
            raise ApiError(404, "proposal_not_found", NOT_FOUND)
        async with await self._postgres._connect(row_factory=dict_row) as connection:
            row = await (await connection.execute(
                "SELECT organization_id,proposal_id FROM proposal_links WHERE token_hash=%s", (token_hash(token),))).fetchone()
        if not row:
            raise ApiError(404, "proposal_not_found", NOT_FOUND)
        return str(row["organization_id"]), row["proposal_id"]

    async def public_view(self, token: str) -> dict[str, Any]:
        organization_id, proposal_id = await self._resolve(token)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "SELECT token,content FROM proposals WHERE organization_id=%s AND id=%s",
                (_uuid("organization", organization_id), proposal_id))).fetchone()
        if not row or row["token"] != token:
            raise ApiError(404, "proposal_not_found", NOT_FOUND)
        return row["content"]

    async def public_seen(self, token: str) -> dict[str, Any]:
        """Counted from the page's own script (link previews never run it). The first view tells the seller; every
        view tells the Closer, who follows up a few hours later if the lead went quiet."""
        organization_id, proposal_id = await self._resolve(token)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """UPDATE proposals SET views=views+1,last_viewed_at=now(),first_viewed_at=coalesce(first_viewed_at,now())
                   WHERE organization_id=%s AND id=%s AND token=%s RETURNING views,content""", (org, proposal_id, token))).fetchone()
            if not row:
                raise ApiError(404, "proposal_not_found", NOT_FOUND)
            if row["views"] in {1, 3}:
                lead = _clip((row["content"] or {}).get("lead"), 120) or "O lead"
                title = f"{lead} abriu a proposta" if row["views"] == 1 else f"{lead} abriu a proposta de novo (3ª vez)"
                await connection.execute(
                    """INSERT INTO action_requests(organization_id,source,node_id,kind,title,payload,status)
                       VALUES(%s,'kiara',%s,'notice',%s,%s,'pending')""",
                    (org, f"proposal:{proposal_id}:{row['views']}", title[:200],
                     Jsonb({"text": "Sinal forte de compra: bom momento para falar com o lead."})))
        return {"seen": True}


def _proposal_view(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    iso = lambda value: value.isoformat() if value else None
    return {"url": proposal_url(row["token"]), "views": row["views"], "first_viewed_at": iso(row.get("first_viewed_at")),
            "last_viewed_at": iso(row.get("last_viewed_at")), "sent_at": iso(row.get("sent_at")),
            "title": _clip((row.get("content") or {}).get("title"), 80)}


def _shape_edited(data: dict[str, Any]) -> dict[str, Any]:
    items = []
    for raw in data.get("items") or []:
        if isinstance(raw, dict) and _clip(raw.get("name"), 120):
            items.append({"name": _clip(raw.get("name"), 120), "description": _clip(raw.get("description"), 300),
                          "price": _clip(raw.get("price"), 60)})
        if len(items) >= 8:
            break
    content = {"title": _clip(data.get("title"), 80), "intro": str(data.get("intro") or "").strip()[:900], "items": items,
               "conditions": _clip(data.get("conditions"), 500), "closing": _clip(data.get("closing"), 300),
               "lead": _clip(data.get("lead"), 160), "company": _clip(data.get("company"), 160), "sender": _clip(data.get("sender"), 160)}
    if not content["title"] or not (content["intro"] or items):
        raise ApiError(422, "proposal_invalid", "A proposta precisa de título e de pelo menos um item ou texto.")
    return content


def create_closer_router(service: Deals) -> APIRouter:
    router = APIRouter(tags=["closer"])

    @router.get("/v1/deals/{pipeline_entry_id}")
    async def deal(pipeline_entry_id: str, context: Context) -> dict[str, Any]:
        return await service.view(context, pipeline_entry_id)

    @router.post("/v1/sales/proposal/link")
    async def link(body: ProposalLinkInput, context: Context) -> dict[str, Any]:
        return await service.link(context, body)

    @router.get("/v1/public/proposals/{token}")
    async def view(token: str) -> dict[str, Any]:
        return await service.public_view(token)

    @router.post("/v1/public/proposals/{token}/seen")
    async def seen(token: str) -> dict[str, Any]:
        return await service.public_seen(token)

    return router
