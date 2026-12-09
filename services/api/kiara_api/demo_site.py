"""Site demonstração: a one-page preview of what the lead's own site could look like, sent in the first approach.

Kiara writes the page from the lead's public data (name, activity, city, rating, contacts) and the seller sends the
secret link (/demo/<token>). Nothing is invented as fact: no prices, no testimonials, no awards, and the page says
it is a preview made by the seller. When the lead opens it, the seller gets a notice (a strong buying signal).
"""
from __future__ import annotations

import hashlib
import re
import secrets
from typing import Annotated, Any, Awaitable, Callable

from fastapi import APIRouter, Depends
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

Ask = Callable[[list[dict[str, str]]], Awaitable[str]]
TOKEN = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
NOT_FOUND = "Esta prévia não existe ou foi removida."
WRITERS = {"owner", "admin", "operator"}
Context = Annotated[RequestContext, Depends(authenticated_context)]

# The look follows the lead's trade; the words come from the model, the colors never do.
THEMES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("saude", re.compile(r"dent|odonto|cl[ií]nic|m[eé]dic|sa[uú]de|fisio|psic|nutri|laborat|farm[aá]c|vet", re.I)),
    ("beleza", re.compile(r"est[eé]tic|beleza|sal[aã]o|cabel|barb|manicure|unha|spa\b|maqui|sobrancelha|depila", re.I)),
    ("comida", re.compile(r"restaur|pizz|lanch|hamb|padar|confeit|doce|bolo|caf[eé]|bar\b|a[cç]a[ií]|sushi|marmit|food|aliment", re.I)),
    ("fitness", re.compile(r"academia|fitness|crossfit|pilates|yoga|luta|personal|nata[cç]", re.I)),
    ("auto", re.compile(r"oficina|auto|mec[aâ]nic|pneu|funilaria|lava.?jato|moto|ve[ií]cul|carro", re.I)),
    ("pet", re.compile(r"\bpet|banho e tosa|ra[cç][aã]o|canil", re.I)),
    ("profissional", re.compile(r"advoc|jur[ií]d|contab|consult|imobili|corret|engenh|arquitet|seguro", re.I)),
)


def theme_for(*texts: Any) -> str:
    joined = " ".join(str(text or "") for text in texts)
    return next((name for name, pattern in THEMES if pattern.search(joined)), "geral")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _clip(value: Any, size: int) -> str:
    return " ".join(str(value or "").split())[:size].strip()


def _digits(value: Any) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if 10 <= len(digits) <= 11:
        digits = "55" + digits
    return digits if 12 <= len(digits) <= 13 else ""


def lead_contact(name: str, attributes: dict[str, Any], phone: Any = None) -> dict[str, Any]:
    """What the page may show about the lead: only what is already public on the lead's record."""
    hunter = attributes.get("hunter") if isinstance(attributes.get("hunter"), dict) else {}
    company = attributes.get("company") if isinstance(attributes.get("company"), dict) else {}
    whatsapp = ""
    match = re.search(r"wa\.me/(\d{10,13})|phone=(\d{10,13})", str(hunter.get("whatsapp_url") or ""))
    if match:
        whatsapp = _digits(match.group(1) or match.group(2))
    phone_text = _clip(hunter.get("phone") or phone, 40)
    city = _clip(hunter.get("location") or (str(company.get("city") or "").title()), 80)
    rating = hunter.get("rating") if isinstance(hunter.get("rating"), (int, float)) and 0 < hunter["rating"] <= 5 else None
    reviews = hunter.get("user_rating_count") if isinstance(hunter.get("user_rating_count"), int) and hunter["user_rating_count"] > 0 else None
    return {
        "business": _clip(name, 120) or "Seu negócio",
        "whatsapp": whatsapp or (_digits(phone_text) if _digits(phone_text)[4:5] == "9" else ""),
        "phone": phone_text, "address": _clip(hunter.get("address"), 200), "city": city,
        "rating": round(float(rating), 1) if rating else None, "reviews": reviews,
        "theme": theme_for(name, hunter.get("research_query"), company.get("main_activity"), hunter.get("category")),
    }


def demo_prompt(contact: dict[str, Any], facts: list[str], seller: dict[str, Any], note: str) -> list[dict[str, str]]:
    system = (
        "Você escreve o texto de uma página de apresentação (site de uma página) para um pequeno negócio brasileiro. "
        "É uma prévia que uma empresa de sites/marketing vai mostrar ao dono do negócio. Escreva em português do Brasil, "
        "direto, caloroso e profissional, sem exageros.\n"
        "Regras: use só os fatos dados sobre o negócio. NÃO invente preços, depoimentos, números, prêmios, anos de mercado, "
        "nomes de pessoas nem endereço. Serviços podem ser os típicos do ramo, descritos de forma genérica. Sem emojis, sem markdown.\n"
        'Responda só com JSON: {"headline": "até 70 caracteres", "subheadline": "até 140", "about": "2 a 3 frases, até 420", '
        '"services": [{"name": "até 40", "description": "até 120"}] (3 a 6 itens), '
        '"highlights": ["até 3 diferenciais curtos, até 50 cada, só se os fatos sustentarem"], "cta": "texto do botão, até 30"}'
    )
    lines = [f"Negócio: {contact['business']}"] + facts[:12]
    if contact.get("city"):
        lines.append(f"Cidade: {contact['city']}")
    if seller.get("business_name"):
        lines.append(f"(Quem faz a prévia: {seller['business_name']}; não cite no texto)")
    if note:
        lines.append(f"Pedido de ajuste: {note}")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(lines)}]


def shape_content(data: dict[str, Any], contact: dict[str, Any], seller: str) -> dict[str, Any]:
    """The model's text cut to safe sizes, with the contacts and colors decided here."""
    services = []
    for raw in data.get("services") or []:
        if isinstance(raw, dict) and _clip(raw.get("name"), 40):
            services.append({"name": _clip(raw.get("name"), 40), "description": _clip(raw.get("description"), 120)})
        if len(services) >= 6:
            break
    highlights = [_clip(item, 50) for item in (data.get("highlights") or []) if isinstance(item, str) and _clip(item, 50)][:3]
    business = contact["business"]
    return {
        **contact,
        "headline": _clip(data.get("headline"), 70) or business,
        "subheadline": _clip(data.get("subheadline"), 140) or (f"Atendimento em {contact['city']}" if contact.get("city") else ""),
        "about": _clip(data.get("about"), 420),
        "services": services, "highlights": highlights,
        "cta": _clip(data.get("cta"), 30) or "Fale com a gente",
        "seller": _clip(seller, 120),
    }


class CreateDemo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pipeline_entry_id: str = Field(min_length=1, max_length=128)
    note: str = Field(default="", max_length=300)
    fresh: bool = False


async def _default_ask(conversation: list[dict[str, str]]) -> str:
    from .outreach_ai import default_ask

    return await default_ask(conversation)


class DemoSites:
    def __init__(self, postgres: PostgresRepository, ask: Ask = _default_ask, usage=None) -> None:
        self._postgres, self._ask, self._usage = postgres, ask, usage

    async def create(self, context: RequestContext, body: CreateDemo) -> dict[str, Any]:
        from .outreach_ai import lead_facts
        from .sdr import parse_json

        if context.role not in WRITERS:
            raise ApiError(403, "forbidden", "Seu acesso não permite criar prévias.")
        org, entry = _uuid("organization", context.organization_id), _uuid("pipeline", body.pipeline_entry_id)
        async with self._postgres._transaction(context.organization_id) as connection:
            row = await (await connection.execute(
                """SELECT c.display_name,c.attributes FROM pipeline_entries p JOIN consumers c
                     ON c.organization_id=p.organization_id AND c.id=p.consumer_id WHERE p.organization_id=%s AND p.id=%s""",
                (org, entry))).fetchone()
            if row is None:
                raise ApiError(404, "pipeline_entry_not_found", "Lead não encontrado no funil.")
            existing = await (await connection.execute(
                "SELECT token,content,views FROM demo_sites WHERE organization_id=%s AND pipeline_entry_id=%s", (org, entry))).fetchone()
            if existing and not body.note and not body.fresh:
                return {"token": existing["token"], "content": existing["content"], "views": existing["views"]}
            seller = dict(await (await connection.execute(
                "SELECT business_name FROM sales_profiles WHERE organization_id=%s", (org,))).fetchone() or {})
        attributes = row["attributes"] or {}
        contact = lead_contact(row["display_name"] or "", attributes)
        if self._usage:
            await self._usage.consume(context, "ai_messages")
        try:
            data = parse_json(await self._ask(demo_prompt(contact, lead_facts(contact["business"], attributes), seller, body.note)))
        except Exception:  # noqa: BLE001 - checked below: without text there is no page
            data = {}
        content = shape_content(data, contact, seller.get("business_name") or "")
        if not content["about"] and not content["services"]:
            raise ApiError(502, "demo_unavailable", "A Kiara não conseguiu montar a prévia agora. Tente de novo.")
        async with self._postgres._transaction(context.organization_id) as connection:
            if existing:
                token = existing["token"]
                await connection.execute(
                    "UPDATE demo_sites SET content=%s,updated_at=now() WHERE organization_id=%s AND pipeline_entry_id=%s",
                    (Jsonb(content), org, entry))
                views = existing["views"]
            else:
                token = secrets.token_urlsafe(24)
                site = await (await connection.execute(
                    """INSERT INTO demo_sites(organization_id,pipeline_entry_id,token,content) VALUES(%s,%s,%s,%s)
                       ON CONFLICT (organization_id,pipeline_entry_id) DO UPDATE SET content=EXCLUDED.content,updated_at=now()
                       RETURNING id,token,views""", (org, entry, token, Jsonb(content)))).fetchone()
                token, views = site["token"], site["views"]
                await connection.execute(
                    "INSERT INTO demo_site_links(token_hash,organization_id,site_id) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
                    (token_hash(token), org, site["id"]))
        return {"token": token, "content": content, "views": views}

    async def _resolve(self, token: str) -> tuple[str, Any]:
        if not TOKEN.match(token or ""):
            raise ApiError(404, "demo_not_found", NOT_FOUND)
        async with await self._postgres._connect(row_factory=dict_row) as connection:
            row = await (await connection.execute(
                "SELECT organization_id,site_id FROM demo_site_links WHERE token_hash=%s", (token_hash(token),))).fetchone()
        if not row:
            raise ApiError(404, "demo_not_found", NOT_FOUND)
        return str(row["organization_id"]), row["site_id"]

    async def public_view(self, token: str) -> dict[str, Any]:
        organization_id, site_id = await self._resolve(token)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "SELECT token,content FROM demo_sites WHERE organization_id=%s AND id=%s",
                (_uuid("organization", organization_id), site_id))).fetchone()
        if not row or row["token"] != token:
            raise ApiError(404, "demo_not_found", NOT_FOUND)
        return row["content"]

    async def public_seen(self, token: str) -> dict[str, Any]:
        """Counted from the page's own script (link previews never run it): the first one tells the seller."""
        organization_id, site_id = await self._resolve(token)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """UPDATE demo_sites SET views=views+1,last_viewed_at=now(),first_viewed_at=coalesce(first_viewed_at,now())
                   WHERE organization_id=%s AND id=%s AND token=%s RETURNING views,content""", (org, site_id, token))).fetchone()
            if not row:
                raise ApiError(404, "demo_not_found", NOT_FOUND)
            if row["views"] == 1:
                business = _clip((row["content"] or {}).get("business"), 120) or "O lead"
                await connection.execute(
                    """INSERT INTO action_requests(organization_id,source,node_id,kind,title,payload,status)
                       VALUES(%s,'kiara',%s,'notice',%s,%s,'pending')""",
                    (org, f"demo:{site_id}", f"{business} abriu o site demonstração"[:200],
                     Jsonb({"text": "Bom momento para falar com o lead: ele acabou de ver a prévia do site."})))
        return {"seen": True}


def create_demo_site_router(service: DemoSites) -> APIRouter:
    router = APIRouter(tags=["demo-site"])

    @router.post("/v1/sales/demo-site")
    async def create(body: CreateDemo, context: Context) -> dict[str, Any]:
        return await service.create(context, body)

    @router.get("/v1/public/demo-sites/{token}")
    async def view(token: str) -> dict[str, Any]:
        return await service.public_view(token)

    @router.post("/v1/public/demo-sites/{token}/seen")
    async def seen(token: str) -> dict[str, Any]:
        return await service.public_seen(token)

    return router
