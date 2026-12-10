"""KIARA Marketing: Meta ads that boost the posts that worked, toward the goal the owner picks (GOALS).

Kiara looks at the posts that already worked (marketing_insights.py) and suggests boosting them, shown only to people
near the business. The goal decides where people go: a WhatsApp conversation, an Instagram Direct conversation, the
company's site, or simply reaching more people nearby. The WhatsApp ad is described below; the others change the
objective, the destination and the button (GOALS). The owner sees the post, why it was
picked, the daily budget, the days and the most it will cost, and approves with one tap. Only then Kiara creates, in the
owner's own ad account and with the owner's own Meta connection (Kiara holds no Meta app and never touches money: Meta
charges the owner's card): campaign (OUTCOME_ENGAGEMENT), ad set (destination WHATSAPP, optimization CONVERSATIONS,
custom location around the business), creative from the Instagram post itself (source_instagram_media_id with the
WHATSAPP_MESSAGE call to action) and the ad.

Every hour (job kind meta_ads, per company) the worker reads each ad's numbers (spend, reach, clicks, conversations
started) and its review status. An ad whose cost per conversation passed the owner's limit, after spending enough to
judge, is paused and the owner is told. Without the pilot, Kiara never raises a budget or restarts an ad on its own. With the
pilot on (the owner set a monthly budget and switched it on), run_pilot moves money from expensive ads to cheap ones, raises a
clearly cheap ad while the month's budget has room, and swaps tired creatives for fresh posts (ads_playbook.pilot_moves).

People who write from an ad arrive in KIARA WhatsApp tagged with the ad (WhatsApp webhook "referral", see
whatsapp_cloud.py), so the panel shows conversations, CRM leads and sales per ad. Answers to the company's Meta lead
forms become CRM contacts, with a notification, so the owner (or the WhatsApp attendant) contacts them right away.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from . import ads_playbook
from .adapters.postgres import PostgresRepository, _iso, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .marketing_publishing import PROVIDER as META_PROVIDER
from .marketing_publishing import MetaClient, PublishError
from .marketing_traffic import committed_google_cents
from .whatsapp_cloud import graph as default_graph

logger = logging.getLogger(__name__)
Context = Annotated[RequestContext, Depends(authenticated_context)]
WRITE_ROLES = {"owner", "admin", "operator"}
SYNC_EVERY = timedelta(hours=1)
WHATSAPP_LINK = "https://api.whatsapp.com/send"
CONVERSATION_ACTIONS = ("onsite_conversion.messaging_conversation_started_7d", "onsite_conversion.total_messaging_connection")
ADS_PERMISSIONS = ("ads_management", "ads_read", "pages_manage_ads")
LEADS_PERMISSION = "leads_retrieval"
DEFAULTS = {"radius_km": 5.0, "daily_budget_cents": 2000, "days": 7, "max_cost_per_conversation_cents": 1500, "goal": "whatsapp",
            "monthly_budget_cents": 0, "pilot": False}
# Each goal: campaign objective, ad set optimization and destination, the button, and what counts as a result.
GOALS: dict[str, dict[str, Any]] = {
    "whatsapp": {"objective": "OUTCOME_ENGAGEMENT", "optimization": "CONVERSATIONS", "destination": "WHATSAPP",
                 "button": {"type": "WHATSAPP_MESSAGE", "value": {"link": WHATSAPP_LINK, "app_destination": "WHATSAPP"}},
                 "result": "conversations", "none": "sem nenhuma conversa no WhatsApp", "each": "conversa"},
    "instagram_direct": {"objective": "OUTCOME_ENGAGEMENT", "optimization": "CONVERSATIONS", "destination": "INSTAGRAM_DIRECT",
                         "button": {"type": "INSTAGRAM_MESSAGE", "value": {"app_destination": "INSTAGRAM_DIRECT"}},
                         "result": "conversations", "none": "sem nenhuma conversa no Direct", "each": "conversa"},
    "website": {"objective": "OUTCOME_TRAFFIC", "optimization": "LINK_CLICKS", "destination": "WEBSITE",
                "button": {"type": "LEARN_MORE"}, "result": "clicks", "none": "sem nenhuma visita ao site", "each": "visita ao site"},
    "reach": {"objective": "OUTCOME_AWARENESS", "optimization": "REACH", "destination": None, "button": None,
              "result": "reach", "none": "", "each": ""},
}
Goal = Literal["whatsapp", "instagram_direct", "website", "reach"]
MAX_DAILY_BUDGET_CENTS = 50_000  # R$ 500 a day: a bigger push is set up in Meta's own Ads Manager
SUGGESTIONS = 3
LEAD_LOOKBACK = timedelta(days=3)
BRASILIA = timezone(timedelta(hours=-3))


class AdsError(Exception):
    """Something the owner can read and fix."""


def _ads_error(error: PublishError) -> AdsError:
    text = str(error)
    if text.startswith("A Meta recusou por falta de permissão"):
        return AdsError("A Meta recusou por falta de permissão de anúncios. Na conexão da Meta, inclua ads_management, ads_read e "
                        "pages_manage_ads, e confira se a conta de anúncios e a Página estão liberadas para esse acesso.")
    return AdsError(text)


def _cents(value: Any) -> int:
    try:
        return max(0, round(float(value) * 100))
    except (TypeError, ValueError):
        return 0


def _int(value: Any) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def money(cents: int) -> str:
    return "R$ " + f"{cents / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def conversations_from(actions: Any) -> int:
    """Conversations started, from the insights' actions list (the 7-day count when Meta gives both)."""
    if not isinstance(actions, list):
        return 0
    found = {str(item.get("action_type")): _int(item.get("value")) for item in actions if isinstance(item, dict)}
    return next((found[name] for name in CONVERSATION_ACTIONS if name in found), 0)


def results_of(goal: str, numbers: dict[str, Any]) -> int:
    """What the goal counts as a result: conversations, site visits or people reached."""
    return int(numbers.get(GOALS.get(goal, GOALS["whatsapp"])["result"]) or 0)


def should_pause(spend_cents: int, results: int, limit_cents: int, goal: str = "whatsapp") -> str:
    """Why an ad must stop now ("" to keep it). Judged only after it spent twice the limit: before that it is luck.
    Reach ads have no cost per result to watch: they run their days."""
    spec = GOALS.get(goal, GOALS["whatsapp"])
    if not spec["each"] or limit_cents <= 0 or spend_cents < 2 * limit_cents:
        return ""
    if results == 0:
        return f"Gastou {money(spend_cents)} {spec['none']}."
    cost = spend_cents // results
    if cost > limit_cents:
        return f"Cada {spec['each']} saiu por {money(cost)}, acima do seu limite de {money(limit_cents)}."
    return ""


def lead_contact(field_data: Any) -> dict[str, str]:
    """Name, phone and e-mail from a lead form answer (Meta's standard field names, then anything that looks like one)."""
    answers = {str(item.get("name") or "").lower(): str((item.get("values") or [""])[0] or "")
               for item in field_data or [] if isinstance(item, dict)}
    name = answers.get("full_name") or " ".join(filter(None, (answers.get("first_name"), answers.get("last_name"))))
    phone = answers.get("phone_number") or next((value for key, value in answers.items() if "phone" in key or "telefone" in key
                                                  or "whatsapp" in key or "celular" in key), "")
    email = answers.get("email") or next((value for key, value in answers.items() if "mail" in key), "")
    digits = re.sub(r"\D", "", phone)
    if digits and len(digits) in (10, 11):
        digits = "55" + digits  # Brazilian number typed without the country code
    return {"name": name.strip()[:160], "phone": digits if 12 <= len(digits) <= 15 else "", "email": email.strip().lower()[:200],
            "answers": "; ".join(f"{key}: {value}" for key, value in answers.items()
                                 if key not in ("full_name", "first_name", "last_name", "phone_number", "email"))[:1000]}


def boost(meta: MetaClient, *, ad_account: str, page_id: str, ig_user_id: str, ig_media_id: str, title: str,
          daily_budget_cents: int, days: int, latitude: float, longitude: float, radius_km: float,
          now: datetime, goal: str = "whatsapp", website: str = "") -> dict[str, str]:
    """Create the ad for one Instagram post, toward its goal (GOALS). Everything is created paused and switched on at the end, so a
    failure half-way leaves nothing spending. Returns the ids. Raises AdsError."""
    account = f"act_{ad_account}"
    created: dict[str, str] = {}

    def post(path: str, body: dict[str, Any]) -> str:
        try:
            identifier = str(meta.call("POST", path, body=body).get("id") or "")
        except PublishError as error:
            raise _ads_error(error) from None
        if not identifier:
            raise AdsError("A Meta não confirmou a criação do anúncio.")
        return identifier

    spec = GOALS[goal]
    button = dict(spec["button"]) if spec["button"] else None
    if goal == "website":
        if not website:
            raise AdsError("Informe o site da empresa em Anúncios → Configurar.")
        button["value"] = {"link": website}
    adset_goal: dict[str, Any] = {"optimization_goal": spec["optimization"]}
    if spec["destination"]:
        adset_goal["destination_type"] = spec["destination"]
    if spec["result"] == "conversations":
        adset_goal["promoted_object"] = {"page_id": page_id}
    name = f"Kiara · {title}"[:100]
    try:
        created["campaign_id"] = post(f"{account}/campaigns", {
            "name": name, "objective": spec["objective"], "status": "PAUSED", "special_ad_categories": [],
            "buying_type": "AUCTION"})
        created["adset_id"] = post(f"{account}/adsets", {
            "name": name, "campaign_id": created["campaign_id"], "daily_budget": int(daily_budget_cents),
            "billing_event": "IMPRESSIONS", **adset_goal, "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
            "targeting": {"geo_locations": {"custom_locations": [{"latitude": round(latitude, 6), "longitude": round(longitude, 6),
                                                                  "radius": radius_km, "distance_unit": "kilometer"}]},
                          "age_min": 18},
            "start_time": now.isoformat(timespec="seconds"),
            "end_time": (now + timedelta(days=days)).isoformat(timespec="seconds"), "status": "PAUSED"})
        created["creative_id"] = post(f"{account}/adcreatives", {
            "name": name, "object_id": page_id, "instagram_user_id": ig_user_id, "source_instagram_media_id": ig_media_id,
            **({"call_to_action": button} if button else {})})
        created["ad_id"] = post(f"{account}/ads", {
            "name": name, "adset_id": created["adset_id"], "creative": {"creative_id": created["creative_id"]}, "status": "ACTIVE"})
        for key in ("adset_id", "campaign_id"):  # an update answers {"success": true}, not an id
            try:
                meta.call("POST", created[key], body={"status": "ACTIVE"})
            except PublishError as error:
                raise _ads_error(error) from None
    except AdsError:
        if created.get("campaign_id"):  # never leave half an ad behind
            try:
                meta.call("POST", created["campaign_id"], body={"status": "DELETED"})
            except PublishError:
                pass
        raise
    return created


def ad_numbers(meta: MetaClient, ad_id: str) -> dict[str, Any]:
    """Status and lifetime numbers of one ad."""
    try:
        info = meta.call("GET", ad_id, params={"fields": "effective_status,ad_review_feedback"})
        payload = meta.call("GET", f"{ad_id}/insights", params={
            "fields": "spend,impressions,reach,frequency,clicks,inline_link_clicks,actions", "date_preset": "maximum"})
        month = meta.call("GET", f"{ad_id}/insights", params={"fields": "spend", "date_preset": "this_month"})
    except PublishError as error:
        raise _ads_error(error) from None
    row = next(iter(payload.get("data") or []), {}) or {}
    month_row = next(iter(month.get("data") or []), {}) or {}
    feedback = info.get("ad_review_feedback") if isinstance(info.get("ad_review_feedback"), dict) else {}
    reasons = "; ".join(str(value) for value in (feedback.get("global") or {}).values())[:500] if feedback else ""
    return {"effective_status": str(info.get("effective_status") or ""), "rejection": reasons,
            "spend_cents": _cents(row.get("spend")), "impressions": _int(row.get("impressions")), "reach": _int(row.get("reach")),
            "clicks": _int(row.get("inline_link_clicks", row.get("clicks"))), "conversations": conversations_from(row.get("actions")),
            "frequency": _frequency(row.get("frequency")), "month_spend_cents": _cents(month_row.get("spend"))}


def _frequency(value: Any) -> float:
    try:
        return max(0.0, min(9999.0, round(float(value), 2)))
    except (TypeError, ValueError):
        return 0.0


STATUS_FROM_META = {"ACTIVE": "active", "PAUSED": "paused", "CAMPAIGN_PAUSED": "paused", "ADSET_PAUSED": "paused",
                    "PENDING_REVIEW": "review", "IN_PROCESS": "review", "PREAPPROVED": "review", "WITH_ISSUES": "active",
                    "DISAPPROVED": "failed", "DELETED": "finished", "ARCHIVED": "finished"}


class SettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ad_account_id: str = Field(default="", pattern=r"^(act_)?[0-9]{0,30}$")
    address: str = Field(default="", max_length=300)
    radius_km: float = Field(default=DEFAULTS["radius_km"], ge=1, le=80)
    daily_budget_cents: int = Field(default=DEFAULTS["daily_budget_cents"], ge=100, le=MAX_DAILY_BUDGET_CENTS)
    days: int = Field(default=DEFAULTS["days"], ge=1, le=30)
    max_cost_per_conversation_cents: int = Field(default=DEFAULTS["max_cost_per_conversation_cents"], ge=100, le=100_000)
    goal: Goal = "whatsapp"
    website: str = Field(default="", max_length=500)
    monthly_budget_cents: int = Field(default=0, ge=0, le=10_000_000)
    pilot: bool = False


class ApproveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_budget_cents: int = Field(ge=100, le=MAX_DAILY_BUDGET_CENTS)
    days: int = Field(ge=1, le=30)
    radius_km: float = Field(ge=1, le=80)
    goal: Goal | None = None


def site_link(value: str) -> str:
    """The company's site as an https link, or "" when it is not a public address."""
    text = (value or "").strip()
    if not text:
        return ""
    if not re.match(r"^https?://", text, re.IGNORECASE):
        text = "https://" + text
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or "." not in host or parts.username or parts.password or host in ("localhost",):
        return ""
    return urllib.parse.urlunsplit(("https", parts.netloc.lower(), parts.path, parts.query, ""))[:500]


Geocode = Callable[[str], tuple[float, float] | None]


def nominatim(address: str) -> tuple[float, float] | None:
    """OpenStreetMap's free geocoder (one request when the owner saves the address)."""
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": address, "format": "json", "limit": 1, "countrycodes": "br"})
    request = urllib.request.Request(url, headers={"User-Agent": "KiaraLeads/1.0 (ads location)"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            found = json.loads(response.read(200_000))
    except (OSError, ValueError):
        return None
    if isinstance(found, list) and found and isinstance(found[0], dict):
        try:
            return float(found[0]["lat"]), float(found[0]["lon"])
        except (KeyError, TypeError, ValueError):
            return None
    return None


class MetaAdsService:
    def __init__(self, postgres: PostgresRepository, integrations, insights, *, graph: Any = default_graph, push=None,
                 geocode: Geocode = nominatim, now: Callable[[], datetime] | None = None) -> None:
        self._postgres, self._integrations, self._insights = postgres, integrations, insights
        self._graph, self._push, self._geocode = graph, push, geocode
        self._now = now or (lambda: datetime.now(UTC))

    async def _meta(self, organization_id: str) -> MetaClient | None:
        if self._integrations is None:
            return None
        credentials = await self._integrations.credentials_for(organization_id, META_PROVIDER)
        if not credentials or not credentials.get("access_token"):
            return None
        return MetaClient(credentials["access_token"], credentials.get("app_secret", ""), graph=self._graph)

    async def _client(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """SELECT id,name,fb_page_id,ig_user_id,meta_ad_account_id,meta_ad_account_name,ads_settings
                   FROM marketing_clients WHERE organization_id=%s AND id=%s""", (org, client_id))).fetchone()
        if not row:
            raise ApiError(404, "client_not_found", "Marca não encontrada.")
        client = dict(row)
        client["settings"] = {**DEFAULTS, **(client.get("ads_settings") or {})}
        return client

    async def _notify(self, organization_id: str, title: str, body: str, tag: str) -> None:
        if self._push is not None:
            await self._push.notify(organization_id, title, body, "/app/marketing/anuncios", tag=tag)

    # ---------------------------------------------------------- panel

    async def status(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        client = await self._client(organization_id, client_id)
        meta = await self._meta(organization_id)
        accounts: list[dict[str, Any]] = []
        missing: list[str] = []
        problem = ""
        if meta is not None:
            def read() -> tuple[list[dict[str, Any]], list[str]]:
                granted = {str(item.get("permission")) for item in meta.call("GET", "me/permissions").get("data") or []
                           if isinstance(item, dict) and item.get("status") == "granted"}
                payload = meta.call("GET", "me/adaccounts", params={"fields": "account_id,name,currency,account_status", "limit": "50"})
                found = [{"id": str(item.get("account_id") or ""), "name": str(item.get("name") or "")[:200],
                          "currency": str(item.get("currency") or ""), "active": item.get("account_status") == 1}
                         for item in payload.get("data") or [] if isinstance(item, dict) and str(item.get("account_id") or "").isdigit()]
                return found, [name for name in (*ADS_PERMISSIONS, LEADS_PERMISSION) if granted and name not in granted]
            try:
                accounts, missing = await asyncio.to_thread(read)
            except PublishError as error:
                problem = str(_ads_error(error))
        ads = await self.list_ads(organization_id, client_id)
        settings = client["settings"]
        live = [ad for ad in ads if ad["status"] in ("active", "review", "paused", "finished")]
        spend = sum(ad["spend_cents"] for ad in live)
        conversations = sum(ad["conversations"] for ad in live)
        google = await self.google_month(organization_id, client_id)
        month = month_budget(ads, int(settings.get("monthly_budget_cents") or 0), self._now(), (google["spent_cents"], google["committed_cents"]))
        sales_value = sum(ad["sales_value_cents"] for ad in live)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            events = await (await connection.execute(
                """SELECT kind,title,detail,by_kiara,created_at FROM marketing_ads_events WHERE organization_id=%s AND client_id=%s
                   ORDER BY created_at DESC LIMIT 15""", (org, client_id))).fetchall()
        limit = int(settings.get("max_cost_per_conversation_cents") or 0)
        return {
            "meta_connected": meta is not None, "problem": problem, "missing_permissions": missing,
            "page_linked": bool(client["fb_page_id"]), "instagram_linked": bool(client["ig_user_id"]),
            "ad_account": {"id": client["meta_ad_account_id"], "name": client["meta_ad_account_name"]} if client["meta_ad_account_id"] else None,
            "ad_accounts": accounts,
            "settings": {key: settings.get(key) for key in ("radius_km", "daily_budget_cents", "days", "max_cost_per_conversation_cents",
                                                             "address", "latitude", "longitude", "goal", "website",
                                                             "monthly_budget_cents", "pilot")},
            "month": month,
            "events": [{"kind": row["kind"], "title": row["title"], "detail": row["detail"], "by_kiara": row["by_kiara"],
                        "at": _iso(row["created_at"])} for row in events],
            "learnings": ads_playbook.learnings(ads, limit),
            "plan": ads_playbook.plan(ads, settings, month, has_site=bool(settings.get("website"))),
            "totals": {"spend_cents": spend, "conversations": conversations,
                       "cost_per_conversation_cents": spend // conversations if conversations else None,
                       "clicks": sum(ad["clicks"] for ad in live if ad["goal"] == "website"),
                       "reach": sum(ad["reach"] for ad in live),
                       "leads": sum(ad["leads"] for ad in live), "sales": sum(ad["sales"] for ad in live),
                       "sales_value_cents": sales_value,
                       "return_ratio": round(sales_value / spend, 1) if spend and sales_value else None},
            "ads": ads,
            "google": google["launches"],
        }

    async def list_ads(self, organization_id: str, client_id: UUID) -> list[dict[str, Any]]:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                """SELECT a.*,
                     (SELECT count(*) FROM consumers c WHERE c.organization_id=a.organization_id AND a.ad_id<>''
                        AND c.attributes->'ad'->>'source_id'=a.ad_id) AS leads,
                     (SELECT count(*) FROM consumers c JOIN pipeline_entries p ON p.organization_id=c.organization_id AND p.consumer_id=c.id
                        WHERE c.organization_id=a.organization_id AND a.ad_id<>'' AND c.attributes->'ad'->>'source_id'=a.ad_id
                        AND p.stage='won') AS sales,
                     (SELECT coalesce(sum(p.deal_value_cents),0) FROM consumers c
                        JOIN pipeline_entries p ON p.organization_id=c.organization_id AND p.consumer_id=c.id
                        WHERE c.organization_id=a.organization_id AND a.ad_id<>'' AND c.attributes->'ad'->>'source_id'=a.ad_id
                        AND p.stage='won') AS sales_value_cents,
                     d.media AS media
                   FROM marketing_meta_ads a LEFT JOIN marketing_deliverables d ON d.organization_id=a.organization_id AND d.id=a.deliverable_id
                   WHERE a.organization_id=%s AND a.client_id=%s AND a.status<>'dismissed'
                   ORDER BY CASE a.status WHEN 'suggested' THEN 0 WHEN 'review' THEN 1 WHEN 'active' THEN 2 ELSE 3 END, a.created_at DESC
                   LIMIT 60""", (org, client_id))).fetchall()
        return [ad_row(row) for row in rows]

    async def ad_leads(self, organization_id: str, client_id: UUID) -> list[dict[str, Any]]:
        """People who came from this company's ads (a message from an ad or a lead form), newest first, with their CRM stage."""
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                """SELECT c.id,c.display_name,c.attributes->>'phone' AS phone,c.attributes->'ad'->>'kind' AS kind,
                          coalesce(c.attributes->'ad'->>'at', c.created_at::text) AS at,c.attributes->'meta_lead'->>'form' AS form,
                          a.title AS ad_title,p.stage,p.deal_value_cents
                   FROM consumers c
                   JOIN marketing_meta_ads a ON a.organization_id=c.organization_id AND a.client_id=%s AND a.ad_id<>''
                     AND a.ad_id=c.attributes->'ad'->>'source_id'
                   LEFT JOIN pipeline_entries p ON p.organization_id=c.organization_id AND p.consumer_id=c.id
                   WHERE c.organization_id=%s
                   UNION
                   SELECT c.id,c.display_name,c.attributes->>'phone',coalesce(c.attributes->'ad'->>'kind','lead_form'),
                          coalesce(c.attributes->'meta_lead'->>'created_time', c.created_at::text),c.attributes->'meta_lead'->>'form',
                          NULL,p.stage,p.deal_value_cents
                   FROM consumers c LEFT JOIN pipeline_entries p ON p.organization_id=c.organization_id AND p.consumer_id=c.id
                   WHERE c.organization_id=%s AND c.attributes ? 'meta_lead' AND NOT (c.attributes->'ad' ? 'source_id'
                     AND EXISTS (SELECT 1 FROM marketing_meta_ads m WHERE m.organization_id=c.organization_id
                                 AND m.ad_id=c.attributes->'ad'->>'source_id'))
                   ORDER BY at DESC LIMIT 100""", (client_id, org, org))).fetchall()
        return [{"id": str(row["id"]), "name": row["display_name"] or "", "phone": row["phone"] or "",
                 "source": "Formulário" + (f" “{row['form']}”" if row["form"] else "") if row["kind"] == "lead_form" or row["form"]
                 else "Mensagem pelo anúncio", "ad_title": row["ad_title"] or "", "at": str(row["at"] or ""),
                 "stage": row["stage"] or "new", "value_cents": int(row["deal_value_cents"] or 0)} for row in rows]

    async def save_settings(self, organization_id: str, client_id: UUID, body: SettingsInput) -> dict[str, Any]:
        client = await self._client(organization_id, client_id)
        account_id = body.ad_account_id.removeprefix("act_")
        account_name = client["meta_ad_account_name"] if account_id == client["meta_ad_account_id"] else ""
        meta = await self._meta(organization_id)
        if account_id and account_id != client["meta_ad_account_id"]:
            if meta is None:
                raise ApiError(422, "meta_not_connected", "Conecte a Meta primeiro (Marketing → Integrações).")
            try:
                info = await asyncio.to_thread(meta.call, "GET", f"act_{account_id}", params={"fields": "name,currency"})
            except PublishError as error:
                raise ApiError(422, "meta_ads_error", str(_ads_error(error))) from None
            if str(info.get("currency") or "BRL") != "BRL":
                raise ApiError(422, "currency_not_supported", "Por enquanto a Kiara cria anúncios só em contas em reais (BRL).")
            account_name = str(info.get("name") or "")[:200]
        settings = dict(client.get("ads_settings") or {})
        website = site_link(body.website)
        if body.website.strip() and not website:
            raise ApiError(422, "website_invalid", "Esse site não parece um endereço válido. Ex.: www.suaempresa.com.br")
        if body.goal == "website" and not website:
            raise ApiError(422, "website_required", "Para levar pessoas ao site, informe o endereço do site.")
        settings.update(radius_km=body.radius_km, daily_budget_cents=body.daily_budget_cents, days=body.days,
                        max_cost_per_conversation_cents=body.max_cost_per_conversation_cents, goal=body.goal, website=website,
                        monthly_budget_cents=body.monthly_budget_cents, pilot=body.pilot and body.monthly_budget_cents > 0)
        address = body.address.strip()
        if address and address != settings.get("address"):
            point = await asyncio.to_thread(self._geocode, address)
            if point is None:
                raise ApiError(422, "address_not_found", "Não achei esse endereço. Escreva rua, número e cidade.")
            settings.update(address=address, latitude=point[0], longitude=point[1])
        elif not settings.get("latitude") and meta is not None and client["fb_page_id"]:
            try:  # the address on the company's Facebook Page, when it has one
                location = (await asyncio.to_thread(meta.call, "GET", client["fb_page_id"],
                                                    params={"fields": "location"})).get("location") or {}
                if location.get("latitude") is not None:
                    settings.update(latitude=float(location["latitude"]), longitude=float(location["longitude"]),
                                    address=", ".join(filter(None, (location.get("street"), location.get("city")))))
            except (PublishError, TypeError, ValueError):
                pass
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute(
                """UPDATE marketing_clients SET meta_ad_account_id=%s,meta_ad_account_name=%s,ads_settings=%s,updated_at=now()
                   WHERE organization_id=%s AND id=%s""", (account_id, account_name, Jsonb(settings), org, client_id))
            if account_id:
                await queue_meta_ads(connection, org, client_id, self._now())
        return await self.status(organization_id, client_id)

    async def month_results(self, organization_id: str, client_id: UUID, first, last) -> dict[str, Any] | None:
        """WhatsApp ads that ran in the month (their numbers so far), for the report."""
        start = datetime.combine(first, datetime.min.time(), UTC)
        end = datetime.combine(last, datetime.max.time(), UTC)
        ads = [ad for ad in await self.list_ads(organization_id, client_id) if ad["starts_at"]
               and datetime.fromisoformat(ad["starts_at"]) <= end and (not ad["ends_at"] or datetime.fromisoformat(ad["ends_at"]) >= start)]
        if not ads:
            return None
        return {"ads": len(ads), "spend_cents": sum(ad["spend_cents"] for ad in ads),
                "conversations": sum(ad["conversations"] for ad in ads), "leads": sum(ad["leads"] for ad in ads),
                "sales": sum(ad["sales"] for ad in ads)}

    # ---------------------------------------------------------- suggestions

    async def suggest(self, organization_id: str, client_id: UUID) -> list[dict[str, Any]]:
        """The best recent Instagram posts not yet advertised become suggestions (at most 3 waiting at a time)."""
        client = await self._client(organization_id, client_id)
        if not client["ig_user_id"] or not client["fb_page_id"]:
            return []
        overview = await self._insights.overview(organization_id, client_id)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            used = {row["deliverable_id"] for row in await (await connection.execute(
                "SELECT deliverable_id FROM marketing_meta_ads WHERE organization_id=%s AND client_id=%s AND deliverable_id IS NOT NULL",
                (org, client_id))).fetchall()}
            waiting = (await (await connection.execute(
                """SELECT count(*) AS n FROM marketing_meta_ads WHERE organization_id=%s AND client_id=%s AND status='suggested'
                   AND NOT auto_launch""",
                (org, client_id))).fetchone())["n"]
        posts = [post for post in overview["posts"] if post["ig_media_id"] and UUID(post["id"]) not in used
                 and post["kind"] != "stories" and (post["reach"] or post["interactions"])]
        if not posts or waiting >= SUGGESTIONS:
            return []
        average = sum(post["engagement"] for post in posts) / len(posts)
        ranked = sorted(posts, key=lambda post: (post["engagement"], post["interactions"]), reverse=True)[:SUGGESTIONS - waiting]
        settings = client["settings"]
        goal = settings.get("goal") if settings.get("goal") in GOALS else "whatsapp"
        created = []
        async with self._postgres._transaction(organization_id) as connection:
            for post in ranked:
                above = round((post["engagement"] / average - 1) * 100) if average else 0
                reason = (f"Alcançou {post['reach']} pessoas e teve {post['interactions']} interações"
                          + (f", {above}% acima da média dos seus posts" if above >= 10 else "") + ". Quem já gostou de graça tende a "
                          "responder quando o post aparece para mais gente perto de você.")
                row = await (await connection.execute(
                    """INSERT INTO marketing_meta_ads(organization_id,client_id,deliverable_id,status,title,reason,ig_media_id,
                         daily_budget_cents,days,radius_km,goal) VALUES (%s,%s,%s,'suggested',%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                    (org, client_id, UUID(post["id"]), post["title"][:300], reason[:1000], post["ig_media_id"],
                     settings["daily_budget_cents"], settings["days"], settings["radius_km"], goal))).fetchone()
                created.append(str(row["id"]))
        if created:
            await self._notify(organization_id, "A Kiara sugere um anúncio",
                               f"\"{ranked[0]['title']}\" foi bem: impulsionar para mais gente perto de você?", f"ads-{created[0]}")
        return created

    # ---------------------------------------------------------- owner actions

    async def _ad(self, connection, org: UUID, ad_id: UUID) -> dict[str, Any]:
        row = await (await connection.execute(
            "SELECT * FROM marketing_meta_ads WHERE organization_id=%s AND id=%s FOR UPDATE", (org, ad_id))).fetchone()
        if not row:
            raise ApiError(404, "ad_not_found", "Anúncio não encontrado.")
        return dict(row)

    async def approve(self, context: RequestContext, ad_id: UUID, body: ApproveInput) -> dict[str, Any]:
        client_id = await self.launch(context.organization_id, ad_id, body, user_id=context.user_id)
        return await self.status(context.organization_id, client_id)

    async def launch(self, organization_id: str, ad_id: UUID, body: ApproveInput, *, user_id: str | None = None,
                     note: str = "Aprovado por você.") -> UUID:
        """Create the approved ad in the owner's account (or by the pilot, inside the approved monthly budget). Returns the client."""
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            pending = await self._ad(connection, org, ad_id)
        owner = await self._client(organization_id, pending["client_id"])
        google = await self.google_month(organization_id, pending["client_id"])
        ads = [ad for ad in await self.list_ads(organization_id, pending["client_id"]) if ad["id"] != str(ad_id)]  # not counted twice
        too_much = over_budget(ads, int(owner["settings"].get("monthly_budget_cents") or 0), body.daily_budget_cents, body.days,
                               self._now(), (google["spent_cents"], google["committed_cents"]))
        if too_much:
            raise ApiError(422, "over_monthly_budget", too_much)
        async with self._postgres._transaction(organization_id) as connection:
            ad = await self._ad(connection, org, ad_id)
            if ad["status"] not in ("suggested", "failed"):
                raise ApiError(409, "ad_not_pending", "Esse anúncio já foi aprovado.")
            await connection.execute(
                """UPDATE marketing_meta_ads SET status='creating',daily_budget_cents=%s,days=%s,radius_km=%s,goal=%s,error='',
                     approved_by=%s,approved_at=now(),updated_at=now() WHERE organization_id=%s AND id=%s""",
                (body.daily_budget_cents, body.days, body.radius_km, body.goal or ad.get("goal") or "whatsapp",
                 _uuid("user", user_id) if user_id else None, org, ad_id))
        goal = body.goal or ad.get("goal") or "whatsapp"
        client = await self._client(organization_id, ad["client_id"])
        settings = client["settings"]
        meta = await self._meta(organization_id)
        problem = ("Conecte a Meta primeiro (Marketing → Integrações)." if meta is None
                   else "Escolha a conta de anúncios em Anúncios → Configurar." if not client["meta_ad_account_id"]
                   else "Ligue a Página do Facebook e o Instagram da marca primeiro." if not (client["fb_page_id"] and client["ig_user_id"])
                   else "Informe o endereço da empresa em Anúncios → Configurar (o anúncio aparece para quem está perto)."
                   if settings.get("latitude") is None else "Esse post não está no Instagram." if not ad["ig_media_id"]
                   else "Informe o site da empresa em Anúncios → Configurar." if goal == "website" and not settings.get("website") else "")
        ids: dict[str, str] = {}
        if not problem:
            now = self._now()
            try:
                ids = await asyncio.to_thread(
                    boost, meta, ad_account=client["meta_ad_account_id"], page_id=client["fb_page_id"], ig_user_id=client["ig_user_id"],
                    ig_media_id=ad["ig_media_id"], title=ad["title"], daily_budget_cents=body.daily_budget_cents, days=body.days,
                    latitude=float(settings["latitude"]), longitude=float(settings["longitude"]), radius_km=body.radius_km, now=now,
                    goal=goal, website=str(settings.get("website") or ""))
            except AdsError as error:
                problem = str(error)
        async with self._postgres._transaction(organization_id) as connection:
            if problem:
                await connection.execute(
                    "UPDATE marketing_meta_ads SET status='failed',error=%s,updated_at=now() WHERE organization_id=%s AND id=%s",
                    (problem[:1000], org, ad_id))
                await add_event(connection, org, ad["client_id"], ad_id, "failed", f"Não deu para criar “{ad['title'][:200]}”", problem[:500])
            else:
                await connection.execute(
                    """UPDATE marketing_meta_ads SET status='review',campaign_id=%s,adset_id=%s,creative_id=%s,ad_id=%s,
                         starts_at=%s,ends_at=%s,updated_at=now() WHERE organization_id=%s AND id=%s""",
                    (ids["campaign_id"], ids["adset_id"], ids["creative_id"], ids["ad_id"], now, now + timedelta(days=body.days),
                     org, ad_id))
                await add_event(connection, org, ad["client_id"], ad_id, "created", f"Criou “{ad['title'][:200]}”",
                                f"{GOAL_LABELS.get(goal, goal)} · {money(body.daily_budget_cents)}/dia por {body.days} dia(s). {note}", by_kiara=user_id is None)
                await queue_meta_ads(connection, org, ad["client_id"], self._now() + timedelta(minutes=15))
        if problem:
            raise ApiError(422, "meta_ads_error", problem)
        return ad["client_id"]

    async def set_running(self, organization_id: str, ad_id: UUID, running: bool) -> dict[str, Any]:
        """Pause or resume, by the owner. Resuming keeps the approved budget (Kiara never changes it)."""
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            ad = await self._ad(connection, org, ad_id)
        if not ad["ad_id"] or ad["status"] not in ("active", "paused", "review"):
            raise ApiError(409, "ad_not_running", "Esse anúncio não está no ar.")
        meta = await self._meta(organization_id)
        if meta is None:
            raise ApiError(422, "meta_not_connected", "Conecte a Meta primeiro (Marketing → Integrações).")
        try:
            await asyncio.to_thread(meta.call, "POST", ad["ad_id"], body={"status": "ACTIVE" if running else "PAUSED"})
        except PublishError as error:
            raise ApiError(422, "meta_ads_error", str(_ads_error(error))) from None
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute(
                """UPDATE marketing_meta_ads SET status=%s,paused_reason=%s,updated_at=now() WHERE organization_id=%s AND id=%s""",
                ("active" if running else "paused", "" if running else "Pausado por você.", org, ad_id))
            await add_event(connection, org, ad["client_id"], ad_id, "resumed" if running else "paused",
                            f"{'Retomado' if running else 'Pausado'}: “{ad['title'][:200]}”", "Feito por você.", by_kiara=False)
        return await self.status(organization_id, ad["client_id"])

    async def dismiss(self, organization_id: str, ad_id: UUID) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            ad = await self._ad(connection, org, ad_id)
            if ad["status"] not in ("suggested", "failed"):
                raise ApiError(409, "ad_not_pending", "Só dá para descartar uma sugestão.")
            await connection.execute("UPDATE marketing_meta_ads SET status='dismissed',updated_at=now() WHERE organization_id=%s AND id=%s",
                                     (org, ad_id))
        return await self.status(organization_id, ad["client_id"])

    # ---------------------------------------------------------- worker

    async def sync_client(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        """Numbers and review status of every running ad, the automatic pause, new suggestions and lead forms."""
        client = await self._client(organization_id, client_id)
        meta = await self._meta(organization_id)
        org = _uuid("organization", organization_id)
        outcome = {"synced": 0, "paused": 0, "leads": 0, "suggested": 0, "pilot": 0}
        if meta is None:
            return outcome
        async with self._postgres._transaction(organization_id) as connection:
            running = [dict(row) for row in await (await connection.execute(
                """SELECT * FROM marketing_meta_ads WHERE organization_id=%s AND client_id=%s AND ad_id<>''
                   AND status IN ('review','active','paused')""", (org, client_id))).fetchall()]
        limit = int(client["settings"].get("max_cost_per_conversation_cents") or 0)
        now = self._now()
        for ad in running:
            try:
                numbers = await asyncio.to_thread(ad_numbers, meta, ad["ad_id"])
            except AdsError:
                continue
            status = STATUS_FROM_META.get(numbers["effective_status"], ad["status"])
            if ad["ends_at"] and now >= ad["ends_at"] and status in ("active", "paused"):
                status = "finished"
            reason, error = ad["paused_reason"], ad["error"]
            event: tuple[str, str, str] | None = None
            if status == "failed":
                error = ("A Meta reprovou o anúncio" + (f": {numbers['rejection']}" if numbers["rejection"] else ".")
                         + " Ajuste o post ou escolha outro.")[:1000]
                if ad["status"] != "failed":
                    event = ("failed", f"A Meta reprovou “{ad['title'][:200]}”", numbers["rejection"] or "Ajuste o post ou escolha outro.")
            elif status == "active":
                goal = ad.get("goal") or "whatsapp"
                why = should_pause(numbers["spend_cents"], results_of(goal, numbers), limit, goal)
                if why:
                    try:
                        await asyncio.to_thread(meta.call, "POST", ad["ad_id"], body={"status": "PAUSED"})
                        status, reason = "paused", f"A Kiara pausou: {why}"
                        event = ("paused", f"Pausou “{ad['title'][:200]}”", why)
                        outcome["paused"] += 1
                        await self._notify(organization_id, "Anúncio pausado pela Kiara", f"\"{ad['title']}\": {why}", f"ads-{ad['id']}")
                    except PublishError:
                        pass
            if status == "finished" and ad["status"] != "finished":
                event = ("finished", f"“{ad['title'][:200]}” terminou",
                         f"{money(numbers['spend_cents'])} investidos, {results_of(ad.get('goal') or 'whatsapp', numbers)} resultado(s).")
            if status == "active" and ad["status"] == "review":
                event = ("live", f"“{ad['title'][:200]}” entrou no ar", "A Meta aprovou o anúncio.")
                await self._notify(organization_id, "Seu anúncio está no ar",
                                   f"\"{ad['title']}\" foi aprovado pela Meta e já aparece para quem está perto.", f"ads-{ad['id']}")
            async with self._postgres._transaction(organization_id) as connection:
                await connection.execute(
                    """UPDATE marketing_meta_ads SET status=%s,spend_cents=%s,impressions=%s,reach=%s,clicks=%s,conversations=%s,
                         frequency=%s,month_spend_cents=%s,month_key=%s,
                         paused_reason=%s,error=%s,synced_at=now(),updated_at=now() WHERE organization_id=%s AND id=%s""",
                    (status, numbers["spend_cents"], numbers["impressions"], numbers["reach"], numbers["clicks"],
                     numbers["conversations"], numbers.get("frequency", 0), numbers.get("month_spend_cents", 0), now.strftime("%Y-%m"),
                     reason[:500], error[:1000], org, ad["id"]))
                if event:
                    await add_event(connection, org, client_id, ad["id"], *event)
            outcome["synced"] += 1
        try:
            outcome["campaign_ads"] = await self.launch_campaign_ads(organization_id, client_id)
        except Exception:  # never break the hourly numbers
            logger.exception("marketing.meta_ads.campaign_ads_failed")
        try:
            outcome["pilot"] = await self.run_pilot(organization_id, client, meta)
        except Exception:  # the pilot must never break the hourly numbers
            logger.exception("marketing.meta_ads.pilot_failed")
        try:
            outcome["leads"] = await self.import_leads(organization_id, client, meta)
        except Exception:  # noqa: BLE001 - lead forms are optional (permission not granted, no forms)
            logger.info("marketing.meta_ads.leads_unavailable")
        try:
            outcome["suggested"] = len(await self.suggest(organization_id, client_id))
        except Exception:  # noqa: BLE001 - suggestions are a bonus
            logger.info("marketing.meta_ads.suggest_unavailable")
        async with self._postgres._transaction(organization_id) as connection:
            await queue_meta_ads(connection, org, client_id, self._now() + SYNC_EVERY, after_sync=True)
        return outcome

    async def google_month(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        """The Google search campaigns Kiara created for this company: this month's spend, what they still will spend, the list."""
        org = _uuid("organization", organization_id)
        today = self._now().astimezone(BRASILIA).date()
        async with self._postgres._transaction(organization_id) as connection:
            rows = [dict(row) for row in await (await connection.execute(
                """SELECT l.*, c.cost_micros, c.clicks, c.impressions, c.conversions, c.month FROM marketing_google_launches l
                   LEFT JOIN marketing_ads_campaigns c ON c.organization_id=l.organization_id AND c.client_id=l.client_id
                     AND c.campaign_id=l.google_campaign_id AND l.google_campaign_id<>''
                   WHERE l.organization_id=%s AND l.client_id=%s ORDER BY l.created_at DESC LIMIT 20""", (org, client_id))).fetchall()]
        this_month = today.replace(day=1)
        spent = sum(int(row["cost_micros"] or 0) // 10_000 for row in rows if row.get("month") == this_month)
        launches = [{"id": str(row["id"]), "name": row["name"], "status": row["status"], "error": row["error"],
                     "daily_budget_cents": row["daily_budget_cents"], "starts_on": row["starts_on"].isoformat(),
                     "ends_on": row["ends_on"].isoformat(), "keywords": row["keywords"],
                     "spend_cents": int(row["cost_micros"] or 0) // 10_000, "clicks": int(row["clicks"] or 0),
                     "impressions": int(row["impressions"] or 0), "conversions": float(row["conversions"] or 0)} for row in rows]
        return {"spent_cents": spent, "committed_cents": committed_google_cents(rows, today), "launches": launches}

    async def launch_campaign_ads(self, organization_id: str, client_id: UUID) -> int:
        """Ads approved inside a campaign go live as soon as their post is on Instagram (no second approval)."""
        org = _uuid("organization", organization_id)
        today = self._now().astimezone(BRASILIA).date()
        async with self._postgres._transaction(organization_id) as connection:
            waiting = [dict(row) for row in await (await connection.execute(
                """SELECT a.id,a.title,a.daily_budget_cents,a.days,a.radius_km,a.goal,d.due_date,d.publish_status,
                     coalesce(d.publish_result->'instagram'->>'id','') AS ig_id, coalesce(m.plan->>'name','') AS campaign
                   FROM marketing_meta_ads a
                   LEFT JOIN marketing_deliverables d ON d.organization_id=a.organization_id AND d.id=a.deliverable_id
                   LEFT JOIN marketing_campaigns m ON m.organization_id=a.organization_id AND m.id=a.marketing_campaign_id
                   WHERE a.organization_id=%s AND a.client_id=%s AND a.auto_launch AND a.status='suggested'""",
                (org, client_id))).fetchall()]
        launched = 0
        for ad in waiting:
            if not re.fullmatch(r"[0-9]{1,40}", ad["ig_id"] or ""):
                if ad["due_date"] is None or today > ad["due_date"] + timedelta(days=2):  # the post never went out: drop the ad
                    async with self._postgres._transaction(organization_id) as connection:
                        await connection.execute("UPDATE marketing_meta_ads SET status='dismissed',updated_at=now() WHERE organization_id=%s AND id=%s",
                                                 (org, ad["id"]))
                        await add_event(connection, org, client_id, ad["id"], "failed", f"“{ad['title'][:200]}” não foi anunciado",
                                        "O post da campanha não foi publicado no Instagram, então não havia o que impulsionar.")
                continue
            async with self._postgres._transaction(organization_id) as connection:
                await connection.execute("UPDATE marketing_meta_ads SET ig_media_id=%s,updated_at=now() WHERE organization_id=%s AND id=%s",
                                         (ad["ig_id"], org, ad["id"]))
            try:
                await self.launch(organization_id, ad["id"], ApproveInput(
                    daily_budget_cents=ad["daily_budget_cents"], days=min(30, ad["days"]), radius_km=float(ad["radius_km"]),
                    goal=ad["goal"]), note=f"Aprovado na campanha “{ad['campaign'][:80]}”." if ad["campaign"] else "Aprovado na campanha.")
                launched += 1
            except ApiError:
                continue  # the failure is on the ad and in "O que a Kiara fez"
        return launched

    async def run_pilot(self, organization_id: str, client: dict[str, Any], meta: MetaClient) -> int:
        """The traffic pilot (owner switched it on and set a monthly budget): carry out ads_playbook.pilot_moves. Returns moves done."""
        settings = client["settings"]
        budget = int(settings.get("monthly_budget_cents") or 0)
        if not settings.get("pilot") or not budget:
            return 0
        now = self._now()
        ads = await self.list_ads(organization_id, client["id"])
        google = await self.google_month(organization_id, client["id"])
        moves = ads_playbook.pilot_moves(ads, int(settings.get("max_cost_per_conversation_cents") or 0),
                                         month_budget(ads, budget, now, (google["spent_cents"], google["committed_cents"])), now)
        if not moves:
            return 0
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            rows = {str(row["id"]): dict(row) for row in await (await connection.execute(
                "SELECT id,adset_id,ad_id,title,daily_budget_cents,radius_km,goal,ends_at FROM marketing_meta_ads WHERE organization_id=%s AND client_id=%s",
                (org, client["id"]))).fetchall()}
        done: list[str] = []

        async def set_daily(ad: dict[str, Any], cents: int) -> bool:
            try:
                await asyncio.to_thread(meta.call, "POST", ad["adset_id"], body={"daily_budget": int(cents)})
            except PublishError:
                return False
            async with self._postgres._transaction(organization_id) as connection:
                await connection.execute(
                    """UPDATE marketing_meta_ads SET daily_budget_cents=%s,pilot_changed_at=now(),updated_at=now()
                       WHERE organization_id=%s AND id=%s""", (cents, org, ad["id"]))
            return True

        for move in moves:
            if move["kind"] == "shift":
                worst, best = rows.get(move["from"]), rows.get(move["to"])
                if not worst or not best or not worst["adset_id"] or not best["adset_id"]:
                    continue
                if await set_daily(worst, worst["daily_budget_cents"] - move["cents"]):
                    if not await set_daily(best, best["daily_budget_cents"] + move["cents"]):
                        await set_daily(worst, worst["daily_budget_cents"])  # put it back: never leave money half-moved
                        continue
                    await self._pilot_event(organization_id, client["id"], best["id"], "budget", "Moveu verba para o anúncio mais barato", move["reason"])
                    done.append(move["reason"])
            elif move["kind"] == "raise":
                ad = rows.get(move["ad"])
                if ad and ad["adset_id"] and await set_daily(ad, ad["daily_budget_cents"] + move["cents"]):
                    await self._pilot_event(organization_id, client["id"], ad["id"], "budget", f"Aumentou “{ad['title'][:150]}”", move["reason"])
                    done.append(move["reason"])
            elif move["kind"] == "replace":
                ad = rows.get(move["ad"])
                if ad and await self._replace(organization_id, client, meta, ad, move):
                    done.append(move["reason"])
        if done:
            await self._notify(organization_id, "O piloto da Kiara ajustou seus anúncios", done[0][:180], "ads-pilot")
        return len(done)

    async def _pilot_event(self, organization_id: str, client_id: UUID, ad_id: UUID | None, kind: str, title: str, detail: str) -> None:
        async with self._postgres._transaction(organization_id) as connection:
            await add_event(connection, _uuid("organization", organization_id), client_id, ad_id, kind, title, detail)

    async def _replace(self, organization_id: str, client: dict[str, Any], meta: MetaClient, tired: dict[str, Any],
                       move: dict[str, Any]) -> bool:
        """Pause a tired ad and put its daily budget on the best post not advertised yet, for the days it had left (3 at least)."""
        org = _uuid("organization", organization_id)

        async def candidate() -> dict[str, Any] | None:
            async with self._postgres._transaction(organization_id) as connection:
                return await (await connection.execute(
                    """SELECT id FROM marketing_meta_ads WHERE organization_id=%s AND client_id=%s AND status='suggested'
                       ORDER BY created_at LIMIT 1""", (org, client["id"]))).fetchone()

        fresh = await candidate()
        if not fresh:
            await self.suggest(organization_id, client["id"])
            fresh = await candidate()
        if not fresh or not tired["ad_id"]:
            return False
        try:
            await asyncio.to_thread(meta.call, "POST", tired["ad_id"], body={"status": "PAUSED"})
        except PublishError:
            return False
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute(
                """UPDATE marketing_meta_ads SET status='paused',paused_reason=%s,pilot_changed_at=now(),updated_at=now()
                   WHERE organization_id=%s AND id=%s""", ("A Kiara trocou por um post novo (o anúncio estava cansando).", org, tired["id"]))
        now = self._now()
        days = 7 if not tired["ends_at"] else max(3, min(30, -(-int((tired["ends_at"] - now).total_seconds()) // 86_400)))
        try:
            await self.launch(organization_id, fresh["id"], ApproveInput(
                daily_budget_cents=int(tired["daily_budget_cents"]), days=days, radius_km=float(tired["radius_km"]),
                goal=tired["goal"] or "whatsapp"), note="Troca automática do piloto, com a verba do anúncio cansado.")
        except ApiError:
            return False
        await self._pilot_event(organization_id, client["id"], fresh["id"], "replaced", f"Trocou “{tired['title'][:150]}” por um post novo",
                                move["reason"])
        return True

    async def import_leads(self, organization_id: str, client: dict[str, Any], meta: MetaClient) -> int:
        """New answers of the Page's lead forms (last 3 days) become CRM contacts, once each."""
        page_id = client["fb_page_id"]
        if not page_id:
            return 0
        since = int((self._now() - LEAD_LOOKBACK).timestamp())

        def read() -> list[dict[str, Any]]:
            token = meta.page_token(page_id)
            forms = meta.call("GET", f"{page_id}/leadgen_forms", token=token, params={"fields": "id,name,status", "limit": "25"})
            found = []
            for form in forms.get("data") or []:
                if not isinstance(form, dict) or form.get("status") not in (None, "ACTIVE"):
                    continue
                payload = meta.call("GET", f"{form['id']}/leads", token=token, params={
                    "fields": "id,created_time,ad_id,field_data", "limit": "100",
                    "filtering": json.dumps([{"field": "time_created", "operator": "GREATER_THAN", "value": since}])})
                for lead in payload.get("data") or []:
                    if isinstance(lead, dict) and str(lead.get("id") or "").isdigit():
                        found.append({**lead, "form_name": str(form.get("name") or "")[:200]})
            return found

        leads = await asyncio.to_thread(read)
        org = _uuid("organization", organization_id)
        created = 0
        for lead in leads:
            contact = lead_contact(lead.get("field_data"))
            if not (contact["phone"] or contact["email"]):
                continue
            async with self._postgres._transaction(organization_id) as connection:
                fresh = await (await connection.execute(
                    "INSERT INTO marketing_meta_lead_seen(organization_id,lead_id) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING lead_id",
                    (org, str(lead["id"])))).fetchone()
                if not fresh:
                    continue
                await save_lead_contact(connection, org, contact, {
                    "form": lead["form_name"], "lead_id": str(lead["id"]), "created_time": str(lead.get("created_time") or ""),
                    "answers": contact["answers"]}, str(lead.get("ad_id") or ""))
                await add_event(connection, org, client["id"], None, "leads", f"{contact['name'] or 'Novo contato'} pediu contato",
                                f"Formulário “{lead['form_name']}”. Entrou no CRM.")
                created += 1
            await self._notify(organization_id, "Novo lead do formulário",
                               f"{contact['name'] or 'Alguém'} pediu contato pelo formulário \"{lead['form_name']}\". Responda rápido!",
                               f"lead-{lead['id']}")
        return created

    async def tick(self, worker: str = "marketing-meta-ads", budget_seconds: float = 25) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + budget_seconds
        async with await self._postgres._connect() as connection, connection.transaction():
            jobs = await (await connection.execute(
                """WITH due AS (SELECT organization_id,kind,ref_id FROM marketing_jobs
                     WHERE kind='meta_ads' AND due_at<=now() AND (lease_owner IS NULL OR lease_expires_at<now())
                     ORDER BY due_at FOR UPDATE SKIP LOCKED LIMIT 4)
                   UPDATE marketing_jobs j SET lease_owner=%s,lease_expires_at=now()+interval '5 minutes',attempts=j.attempts+1
                   FROM due WHERE j.organization_id=due.organization_id AND j.kind=due.kind AND j.ref_id=due.ref_id
                   RETURNING j.organization_id,j.ref_id""", (worker[:200],))).fetchall()
        totals = {"synced": 0, "paused": 0, "leads": 0, "suggested": 0, "pilot": 0}
        for job in jobs:
            if asyncio.get_running_loop().time() > deadline:
                break
            try:
                outcome = await self.sync_client(str(job["organization_id"]), job["ref_id"])
                totals = {key: totals[key] + outcome[key] for key in totals}
            except Exception:  # noqa: BLE001 - one company's failure must not stop the others
                async with await self._postgres._connect() as connection:
                    await connection.execute(
                        """UPDATE marketing_jobs SET lease_owner=NULL,due_at=now()+interval '1 hour'
                           WHERE organization_id=%s AND kind='meta_ads' AND ref_id=%s""", (job["organization_id"], job["ref_id"]))
        return {"meta_ads": totals}


def _month_end(now: datetime) -> datetime:
    return datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=UTC)


def committed_cents(ads: list[dict[str, Any]], now: datetime) -> int:
    """What the ads still running will spend until their end or the end of the month, at their approved daily budget."""
    end_of_month = _month_end(now)
    total = 0
    for ad in ads:
        waiting = ad["status"] == "suggested" and ad.get("auto_launch")
        if ad["status"] not in ("creating", "review", "active") and not waiting:
            continue
        ends = (datetime.fromisoformat(ad["ends_at"]) if ad.get("ends_at")
                else now + timedelta(days=int(ad["days"])) if waiting else end_of_month)
        seconds = (min(ends, end_of_month) - now).total_seconds()
        if seconds > 0:
            total += int(ad["daily_budget_cents"]) * -(-int(seconds) // 86_400)
    return total


def month_budget(ads: list[dict[str, Any]], budget_cents: int, now: datetime, google: tuple[int, int] = (0, 0)) -> dict[str, Any]:
    """google: (spent, committed) of the Google campaigns Kiara created: one monthly budget for every channel."""
    key = now.strftime("%Y-%m")
    spent = sum(ad["month_spend_cents"] for ad in ads if ad.get("month_key") == key)
    return ads_playbook.pacing(budget_cents, spent + google[0], committed_cents(ads, now) + google[1], now.date())


def over_budget(ads: list[dict[str, Any]], budget_cents: int, daily_cents: int, days: int, now: datetime,
                google: tuple[int, int] = (0, 0)) -> str:
    """Why a new ad does not fit in the month's budget ("" when it fits or there is no budget)."""
    if budget_cents <= 0:
        return ""
    month = month_budget(ads, budget_cents, now, google)
    days_this_month = min(days, month["days_left"])
    new = daily_cents * days_this_month
    left = max(0, budget_cents - month["spent_cents"] - month["committed_cents"])
    if new <= left:
        return ""
    return (f"Esse anúncio usaria {money(new)} neste mês, mas sobram {money(left)} da verba de {money(budget_cents)}. "
            "Diminua o valor por dia ou os dias, ou aumente a verba em Estratégia.")


GOAL_LABELS = {"whatsapp": "Conversas no WhatsApp", "instagram_direct": "Mensagens no Direct", "website": "Visitas ao site",
               "reach": "Mais gente vendo"}


async def add_event(connection, org: UUID, client_id: UUID, ad_id: UUID | None, kind: str, title: str, detail: str = "",
                    *, by_kiara: bool = True) -> None:
    """One line of "O que a Kiara fez" (or what the owner did), newest first on the panel."""
    await connection.execute(
        """INSERT INTO marketing_ads_events(organization_id,client_id,ad_id,kind,title,detail,by_kiara) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (org, client_id, ad_id, kind, title[:300], detail[:500], by_kiara))


def ad_row(row: dict[str, Any]) -> dict[str, Any]:
    media = [item for item in (row.get("media") or []) if isinstance(item, dict) and item.get("url")]
    conversations = int(row.get("conversations") or 0)
    spend = int(row.get("spend_cents") or 0)
    goal = row.get("goal") or "whatsapp"
    results = results_of(goal, {"conversations": conversations, "clicks": int(row.get("clicks") or 0), "reach": int(row.get("reach") or 0)})
    return {"id": str(row["id"]), "status": row["status"], "title": row["title"], "reason": row["reason"], "goal": goal,
            "results": results, "cost_per_result_cents": spend // results if results and goal != "reach" else None,
            "preview": media[0]["url"] if media else "", "preview_kind": (media[0].get("type") or "image") if media else "",
            "daily_budget_cents": row["daily_budget_cents"], "days": row["days"], "radius_km": float(row["radius_km"]),
            "spend_cents": spend, "impressions": int(row.get("impressions") or 0), "reach": int(row.get("reach") or 0),
            "clicks": int(row.get("clicks") or 0), "conversations": conversations,
            "cost_per_conversation_cents": spend // conversations if conversations else None,
            "leads": int(row.get("leads") or 0), "sales": int(row.get("sales") or 0),
            "sales_value_cents": int(row.get("sales_value_cents") or 0), "frequency": float(row.get("frequency") or 0),
            "month_spend_cents": int(row.get("month_spend_cents") or 0), "month_key": row.get("month_key") or "",
            "pilot_changed_at": _iso(row["pilot_changed_at"]) if row.get("pilot_changed_at") else None,
            "auto_launch": bool(row.get("auto_launch")),
            "marketing_campaign_id": str(row["marketing_campaign_id"]) if row.get("marketing_campaign_id") else None,
            "paused_reason": row["paused_reason"], "error": row["error"], "starts_at": _iso(row["starts_at"]) if row["starts_at"] else None,
            "ends_at": _iso(row["ends_at"]) if row["ends_at"] else None, "synced_at": _iso(row["synced_at"]) if row["synced_at"] else None}


async def save_lead_contact(connection, org: UUID, contact: dict[str, str], lead: dict[str, str], ad_id: str) -> None:
    """A lead form answer as a CRM contact (or on the existing contact with the same phone), at the start of the funnel."""
    phone = contact["phone"]
    existing = await (await connection.execute(
        """SELECT id,attributes FROM consumers WHERE organization_id=%s AND (
             (%s<>'' AND (attributes->>'phone'=%s OR attributes->'whatsapp'->>'phone'=%s OR attributes->'hunter'->>'phone'=%s))
             OR (%s<>'' AND lower(attributes->'hunter'->>'email')=%s)) LIMIT 1 FOR UPDATE""",
        (org, phone, phone, phone, phone, contact["email"], contact["email"]))).fetchone()
    attributes = dict(existing["attributes"] or {}) if existing else {}
    hunter = dict(attributes.get("hunter") or {})
    if phone:
        attributes.setdefault("phone", phone)
        attributes.setdefault("whatsapp", {"phone": phone})
        hunter.setdefault("phone", phone)
        hunter.setdefault("whatsapp_url", f"https://wa.me/{phone}")
    if contact["email"]:
        hunter.setdefault("email", contact["email"])
    hunter.setdefault("source", "meta_lead_form")
    attributes["hunter"] = hunter
    attributes["meta_lead"] = lead
    if ad_id.isdigit():
        attributes.setdefault("ad", {"source_id": ad_id, "kind": "lead_form", "at": datetime.now(UTC).isoformat()})
    if existing:
        consumer_id = existing["id"]
        await connection.execute("UPDATE consumers SET attributes=%s,updated_at=now() WHERE organization_id=%s AND id=%s",
                                 (Jsonb(attributes), org, consumer_id))
    else:
        consumer_id = (await (await connection.execute(
            """INSERT INTO consumers(organization_id,display_name,consent_status,attributes) VALUES (%s,%s,'observed_inbound',%s)
               RETURNING id""", (org, contact["name"] or phone or contact["email"], Jsonb(attributes)))).fetchone())["id"]
    await connection.execute(
        "INSERT INTO pipeline_entries(organization_id,consumer_id) VALUES (%s,%s) ON CONFLICT (organization_id,consumer_id) DO NOTHING",
        (org, consumer_id))


async def queue_meta_ads(connection, org: UUID, client_id: UUID, due: datetime, *, after_sync: bool = False) -> None:
    if after_sync:
        await connection.execute(
            """INSERT INTO marketing_jobs(organization_id,kind,ref_id,due_at) VALUES (%s,'meta_ads',%s,%s)
               ON CONFLICT (organization_id,kind,ref_id) DO UPDATE SET due_at=excluded.due_at,lease_owner=NULL,
                 lease_expires_at=NULL,attempts=0""", (org, client_id, due))
        return
    await connection.execute(
        """INSERT INTO marketing_jobs(organization_id,kind,ref_id,due_at) VALUES (%s,'meta_ads',%s,%s)
           ON CONFLICT (organization_id,kind,ref_id) DO UPDATE SET due_at=LEAST(marketing_jobs.due_at,excluded.due_at)""",
        (org, client_id, due))


def create_meta_ads_router(service: MetaAdsService | None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing", tags=["marketing"])

    def svc() -> MetaAdsService:
        if service is None:
            raise ApiError(503, "marketing_unavailable", "O KIARA Marketing está indisponível no momento.")
        return service

    def can_write(context: RequestContext) -> None:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "insufficient_role", "Acesso restrito a quem administra o marketing da empresa.")

    @router.get("/clients/{client_id}/meta-ads")
    async def status(client_id: UUID, context: Context) -> dict[str, Any]:
        return await svc().status(context.organization_id, client_id)

    @router.get("/clients/{client_id}/meta-ads/leads")
    async def leads(client_id: UUID, context: Context) -> dict[str, Any]:
        return {"leads": await svc().ad_leads(context.organization_id, client_id)}

    @router.put("/clients/{client_id}/meta-ads/settings")
    async def settings(client_id: UUID, body: SettingsInput, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().save_settings(context.organization_id, client_id, body)

    @router.post("/clients/{client_id}/meta-ads/suggest")
    async def suggest(client_id: UUID, context: Context) -> dict[str, Any]:
        can_write(context)
        await svc().suggest(context.organization_id, client_id)
        return await svc().status(context.organization_id, client_id)

    @router.post("/clients/{client_id}/meta-ads/sync")
    async def sync(client_id: UUID, context: Context) -> dict[str, Any]:
        can_write(context)
        await svc().sync_client(context.organization_id, client_id)
        return await svc().status(context.organization_id, client_id)

    @router.post("/meta-ads/{ad_id}/approve")
    async def approve(ad_id: UUID, body: ApproveInput, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().approve(context, ad_id, body)

    @router.post("/meta-ads/{ad_id}/pause")
    async def pause(ad_id: UUID, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().set_running(context.organization_id, ad_id, False)

    @router.post("/meta-ads/{ad_id}/resume")
    async def resume(ad_id: UUID, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().set_running(context.organization_id, ad_id, True)

    @router.post("/meta-ads/{ad_id}/dismiss")
    async def dismiss(ad_id: UUID, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().dismiss(context.organization_id, ad_id)

    return router
