"""KIARA Marketing: Google Ads, synchronized with each client.

Money never passes through Kiara: each client pays Google directly (card or boleto configured inside its own Google Ads
account). Kiara reads the campaigns and the month's numbers, lets the agency pause/resume a campaign and change its
daily budget, and feeds the spend, clicks and conversions into the monthly report.

Access: the agency uses its own Google Cloud project (OAuth client id + secret, Google Ads API enabled) and, when it
works through a manager account (MCC), that account's id as login-customer-id. It authorizes once on Google's consent
page; Google sends back a code to Kiara's page /app/marketing/integracoes/google, exchanged here for a refresh token kept
encrypted in the vault (provider google_ads). Kiara holds no Google app of its own.

Every 6 hours (and on demand) the worker syncs each linked client into marketing_ads_campaigns (job kind ads_sync).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated, Any, Callable, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .adapters.postgres import PostgresRepository, _iso, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

PROVIDER = "google_ads"
SCOPE = "https://www.googleapis.com/auth/adwords"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
WRITE_ROLES = {"owner", "admin", "operator"}
Context = Annotated[RequestContext, Depends(authenticated_context)]  # module level: routes resolve it by name
SYNC_EVERY = timedelta(hours=6)
BRASILIA = timezone(timedelta(hours=-3))
CALLBACK_PATH = "/app/marketing/integracoes/google"
Http = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, Any]]]


def api_version() -> str:
    value = (os.getenv("GOOGLE_ADS_API_VERSION") or "v26").strip()
    return value if re.fullmatch(r"v\d{2,3}", value) else "v26"


def api_base() -> str:
    return f"https://googleads.googleapis.com/{api_version()}"


class AdsError(Exception):
    pass


def default_http(method: str, url: str, headers: dict[str, str], data: bytes | None) -> tuple[int, dict[str, Any]]:
    request = urllib.request.Request(url, method=method, data=data, headers={"User-Agent": "kiara-marketing/1.0", **headers})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read(5_000_000) or b"{}")
    except urllib.error.HTTPError as error:
        try:
            payload = json.loads(error.read(200_000) or b"{}")
        except (ValueError, json.JSONDecodeError):
            payload = {}
        return error.code, payload if isinstance(payload, list | dict) else {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise AdsError("O Google Ads não respondeu agora. Tente de novo em instantes.") from None


def friendly_ads_error(status: int, payload: Any) -> str:
    """Google's error, in what the agency has to do about it."""
    if isinstance(payload, list) and payload:
        payload = payload[0]
    text = json.dumps(payload, ensure_ascii=False)[:4000] if payload else ""
    if "invalid_grant" in text:
        return "A autorização do Google expirou ou foi revogada. Clique em Conectar Google Ads de novo."
    if "invalid_client" in text or "unauthorized_client" in text:
        return "O Client ID ou o Client secret do Google Cloud está errado. Confira e conecte de novo."
    if "has not been used in project" in text or "SERVICE_DISABLED" in text or "is disabled" in text:
        return "A Google Ads API não está ativada no seu projeto do Google Cloud. Ative em APIs e serviços → Biblioteca."
    if "DEVELOPER_TOKEN_NOT_APPROVED" in text or "only approved for use with test accounts" in text:
        return "O acesso da agência à Google Ads API ainda está em modo de teste. Peça o acesso Básico no Centro de API."
    if "DEVELOPER_TOKEN" in text:
        return "O token de desenvolvedor foi recusado. Confira no Centro de API da conta de administrador."
    if "USER_PERMISSION_DENIED" in text or "CUSTOMER_NOT_ENABLED" in text:
        return ("A conta Google conectada não tem acesso a essa conta de anúncios. Ligue a conta do cliente à sua conta "
                "de administrador (MCC) ou informe o ID da MCC.")
    if "NOT_ADS_USER" in text:
        return "Esse login do Google não tem nenhuma conta do Google Ads."
    if "RESOURCE_EXHAUSTED" in text or status == 429:
        return "O Google Ads limitou as consultas por agora. A Kiara tenta de novo sozinha."
    message = ""
    if isinstance(payload, dict):
        error = payload.get("error")
        message = (error.get("message") if isinstance(error, dict) else payload.get("error_description") or "") or ""
    return f"O Google Ads recusou: {str(message)[:200]}" if message else "O Google Ads recusou o pedido."


def digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


class GoogleAdsClient:
    """REST calls to the Google Ads API with one access token, refreshed from the stored refresh token."""

    def __init__(self, credentials: dict[str, str], *, http: Http = default_http) -> None:
        self._credentials, self._http = credentials, http
        self._token, self._expires = "", 0.0

    def access_token(self) -> str:
        if self._token and time.monotonic() < self._expires:
            return self._token
        form = urllib.parse.urlencode({"client_id": self._credentials["client_id"], "client_secret": self._credentials["client_secret"],
                                       "refresh_token": self._credentials.get("refresh_token", ""), "grant_type": "refresh_token"})
        status, payload = self._http("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form.encode())
        if status != 200 or not payload.get("access_token"):
            raise AdsError(friendly_ads_error(status, payload))
        self._token = str(payload["access_token"])
        self._expires = time.monotonic() + max(60, int(payload.get("expires_in") or 3600) - 120)
        return self._token

    def _headers(self, login_customer_id: str | None = None) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.access_token()}", "Content-Type": "application/json"}
        if self._credentials.get("developer_token"):
            headers["developer-token"] = self._credentials["developer_token"]
        login = digits(login_customer_id if login_customer_id is not None else self._credentials.get("login_customer_id", ""))
        if login:
            headers["login-customer-id"] = login
        return headers

    def call(self, method: str, path: str, body: dict | None = None, *, login_customer_id: str | None = None) -> dict[str, Any]:
        status, payload = self._http(method, f"{api_base()}/{path}", self._headers(login_customer_id),
                                     json.dumps(body).encode() if body is not None else None)
        if status >= 400:
            raise AdsError(friendly_ads_error(status, payload))
        return payload if isinstance(payload, dict) else {}

    def search(self, customer_id: str, query: str, *, login_customer_id: str | None = None) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        token = ""
        for _ in range(20):
            body = {"query": query, **({"pageToken": token} if token else {})}
            page = self.call("POST", f"customers/{digits(customer_id)}/googleAds:search", body, login_customer_id=login_customer_id)
            rows.extend(page.get("results") or [])
            token = page.get("nextPageToken") or ""
            if not token:
                break
        return rows

    def accounts(self) -> list[dict[str, Any]]:
        """The ad accounts this login can manage: the clients under the manager account, or every account it reaches."""
        login = digits(self._credentials.get("login_customer_id", ""))
        found: dict[str, dict[str, Any]] = {}
        if login:
            for row in self.search(login, "SELECT customer_client.id, customer_client.descriptive_name, customer_client.manager, "
                                          "customer_client.currency_code, customer_client.status FROM customer_client "
                                          "WHERE customer_client.level <= 1"):
                item = row.get("customerClient") or {}
                if item.get("manager") or str(item.get("status") or "ENABLED") not in ("ENABLED", "UNKNOWN"):
                    continue
                cid = digits(str(item.get("id") or ""))
                if cid:
                    found[cid] = {"customer_id": cid, "name": str(item.get("descriptiveName") or f"Conta {cid}")[:200],
                                  "currency": str(item.get("currencyCode") or "")}
            return sorted(found.values(), key=lambda item: item["name"].lower())
        names = self.call("GET", "customers:listAccessibleCustomers").get("resourceNames") or []
        for resource in names[:40]:
            cid = digits(resource.split("/")[-1])
            try:
                rows = self.search(cid, "SELECT customer.id, customer.descriptive_name, customer.manager, customer.currency_code "
                                        "FROM customer", login_customer_id="")
            except AdsError:
                continue
            item = (rows[0].get("customer") if rows else None) or {}
            if item and not item.get("manager"):
                found[cid] = {"customer_id": cid, "name": str(item.get("descriptiveName") or f"Conta {cid}")[:200],
                              "currency": str(item.get("currencyCode") or "")}
        return sorted(found.values(), key=lambda item: item["name"].lower())

    def campaigns(self, customer_id: str, first: date, last: date) -> list[dict[str, Any]]:
        """Every campaign that is not removed, with its budget and the numbers between first and last (inclusive)."""
        base = self.search(customer_id, "SELECT campaign.id, campaign.name, campaign.status, campaign.advertising_channel_type, "
                                        "campaign_budget.id, campaign_budget.amount_micros FROM campaign "
                                        "WHERE campaign.status != 'REMOVED'")
        metrics = self.search(customer_id, "SELECT campaign.id, metrics.cost_micros, metrics.impressions, metrics.clicks, "
                                           "metrics.conversions FROM campaign WHERE campaign.status != 'REMOVED' AND "
                                           f"segments.date BETWEEN '{first.isoformat()}' AND '{last.isoformat()}'")
        numbers: dict[str, dict[str, Any]] = {}
        for row in metrics:
            cid = str((row.get("campaign") or {}).get("id") or "")
            values = row.get("metrics") or {}
            current = numbers.setdefault(cid, {"cost_micros": 0, "impressions": 0, "clicks": 0, "conversions": 0.0})
            current["cost_micros"] += int(values.get("costMicros") or 0)
            current["impressions"] += int(values.get("impressions") or 0)
            current["clicks"] += int(values.get("clicks") or 0)
            current["conversions"] += float(values.get("conversions") or 0)
        result = []
        for row in base:
            campaign, budget = row.get("campaign") or {}, row.get("campaignBudget") or {}
            cid = digits(str(campaign.get("id") or ""))
            if not cid:
                continue
            result.append({"campaign_id": cid, "name": str(campaign.get("name") or "")[:300],
                           "status": str(campaign.get("status") or "")[:40],
                           "channel": str(campaign.get("advertisingChannelType") or "")[:60],
                           "budget_id": digits(str(budget.get("id") or ""))[:20],
                           "daily_budget_micros": int(budget.get("amountMicros") or 0),
                           **numbers.get(cid, {"cost_micros": 0, "impressions": 0, "clicks": 0, "conversions": 0.0})})
        return result

    def set_status(self, customer_id: str, campaign_id: str, status: str) -> None:
        cid = digits(customer_id)
        self.call("POST", f"customers/{cid}/campaigns:mutate", {"operations": [
            {"update": {"resourceName": f"customers/{cid}/campaigns/{digits(campaign_id)}", "status": status}, "updateMask": "status"}]})

    def mutate(self, customer_id: str, operations: list[dict[str, Any]]) -> dict[str, Any]:
        """Several creations in one request: Google applies all of them or none."""
        return self.call("POST", f"customers/{digits(customer_id)}/googleAds:mutate", {"mutateOperations": operations})

    def set_budget(self, customer_id: str, budget_id: str, micros: int) -> None:
        cid = digits(customer_id)
        self.call("POST", f"customers/{cid}/campaignBudgets:mutate", {"operations": [
            {"update": {"resourceName": f"customers/{cid}/campaignBudgets/{digits(budget_id)}", "amountMicros": str(micros)},
             "updateMask": "amountMicros"}]})


def month_now(now: datetime) -> tuple[date, date]:
    today = now.astimezone(BRASILIA).date()
    return today.replace(day=1), today


def money(micros: int) -> str:
    """R$ 1.234,56 from micros (the account's currency is assumed to be BRL for the report's text)."""
    value = f"{micros / 1_000_000:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {value}"


# ------------------------------------------------------------------ inputs

class SetupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(default="", max_length=200, pattern=r"^[A-Za-z0-9_\-.]*$")
    client_secret: str = Field(default="", max_length=200, pattern=r"^[A-Za-z0-9_\-.]*$")
    developer_token: str = Field(default="", max_length=100, pattern=r"^[A-Za-z0-9_\-]*$")
    login_customer_id: str = Field(default="", max_length=14)
    redirect_uri: str = Field(min_length=10, max_length=300)

    @field_validator("login_customer_id")
    @classmethod
    def _login(cls, value: str) -> str:
        value = digits(value)
        if value and len(value) != 10:
            raise ValueError("O ID da conta de administrador tem 10 dígitos (ex.: 123-456-7890).")
        return value

    @field_validator("redirect_uri")
    @classmethod
    def _redirect(cls, value: str) -> str:
        parsed = urllib.parse.urlparse(value.strip())
        local = parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")
        if not (parsed.scheme == "https" or local) or parsed.path.rstrip("/") != CALLBACK_PATH or parsed.query or parsed.fragment:
            raise ValueError("Endereço de retorno inválido.")
        return f"{parsed.scheme}://{parsed.netloc}{CALLBACK_PATH}"


class CallbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=5, max_length=1000)
    state: str = Field(min_length=10, max_length=100)


class LinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: str = Field(default="", max_length=14)

    @field_validator("customer_id")
    @classmethod
    def _cid(cls, value: str) -> str:
        return digits(value)


class StatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ENABLED", "PAUSED"]


class BudgetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_budget_cents: int = Field(ge=100, le=100_000_000)


def _campaign_row(row: dict[str, Any]) -> dict[str, Any]:
    return {"campaign_id": row["campaign_id"], "name": row["name"], "status": row["status"], "channel": row["channel"],
            "budget_id": row["budget_id"], "daily_budget_cents": int(row["daily_budget_micros"]) // 10_000,
            "month": row["month"].isoformat(), "cost_cents": int(row["cost_micros"]) // 10_000,
            "impressions": int(row["impressions"]), "clicks": int(row["clicks"]), "conversions": float(row["conversions"]),
            "synced_at": _iso(row["synced_at"])}


def platform_google() -> dict[str, str] | None:
    """Kiara's own Google OAuth client and developer token: with them the company connects in one click."""
    client_id = os.getenv("GOOGLE_ADS_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_ADS_CLIENT_SECRET", "").strip()
    token = os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN", "").strip()
    if not (client_id.endswith(".apps.googleusercontent.com") and client_secret and token):
        return None
    return {"client_id": client_id, "client_secret": client_secret, "developer_token": token}


class AdsService:
    def __init__(self, postgres: PostgresRepository, integrations, *, http: Http = default_http,
                 now: Callable[[], datetime] | None = None) -> None:
        self._postgres, self._integrations, self._http = postgres, integrations, http
        self._now = now or (lambda: datetime.now(UTC))

    async def _credentials(self, organization_id: str) -> dict[str, str] | None:
        if self._integrations is None:
            return None
        credentials = await self._integrations.credentials_for(organization_id, PROVIDER)
        if credentials and credentials.get("platform"):
            # Connected through Kiara's own Google app: its keys are read live, never copied per company.
            platform = platform_google()
            if platform:
                credentials = {**credentials, **platform}
        return credentials

    async def _client(self, organization_id: str) -> GoogleAdsClient:
        credentials = await self._credentials(organization_id)
        if not credentials or not credentials.get("refresh_token"):
            raise ApiError(422, "google_ads_not_connected", "Conecte o Google Ads da agência primeiro (Marketing → Integrações).")
        return GoogleAdsClient(credentials, http=self._http)

    # ---------------------------------------------------------- connection

    async def status(self, organization_id: str) -> dict[str, Any]:
        credentials = await self._credentials(organization_id) or {}
        info = {"vault": self._integrations is not None, "configured": bool(credentials.get("client_id")),
                "connected": bool(credentials.get("refresh_token")), "client_id": credentials.get("client_id", ""),
                "login_customer_id": credentials.get("login_customer_id", ""), "has_developer_token": bool(credentials.get("developer_token")),
                "connected_at": credentials.get("connected_at", ""), "accounts": [], "problem": "", "api_version": api_version(),
                "one_click": platform_google() is not None}
        if info["connected"]:
            try:
                info["accounts"] = await asyncio.to_thread(GoogleAdsClient(credentials, http=self._http).accounts)
            except AdsError as error:
                info["problem"] = str(error)
        return info

    async def setup(self, organization_id: str, body: SetupInput) -> dict[str, Any]:
        """Keeps the agency's Google Cloud client and returns Google's consent page for it."""
        if self._integrations is None:
            raise ApiError(503, "integrations_not_configured", "O cofre de credenciais não está configurado no servidor.")
        current = await self._credentials(organization_id) or {}
        platform = platform_google() if not body.client_id and (current.get("platform") or not current.get("client_id")) else None
        client_id = (platform or {}).get("client_id") or body.client_id or current.get("client_id", "")
        client_secret = (platform or {}).get("client_secret") or body.client_secret or current.get("client_secret", "")
        if not client_id.endswith(".apps.googleusercontent.com"):
            raise ApiError(422, "google_client_id_invalid", "O Client ID termina com .apps.googleusercontent.com. Copie do Google Cloud.")
        if not client_secret:
            raise ApiError(422, "google_client_secret_missing", "Cole o Client secret do mesmo cliente OAuth.")
        state = f"{secrets.token_urlsafe(24)}"
        credentials = {"client_id": client_id, "client_secret": client_secret, "oauth_state": state, "redirect_uri": body.redirect_uri,
                       "login_customer_id": body.login_customer_id,
                       "developer_token": body.developer_token or current.get("developer_token", "")}
        if platform:  # Kiara's app: keep only a marker, the keys stay in the server settings
            credentials.update({"platform": "1", "client_id": "", "client_secret": "", "developer_token": ""})
        if current.get("refresh_token") and current.get("client_id") == client_id:
            credentials["refresh_token"] = current["refresh_token"]
            credentials["connected_at"] = current.get("connected_at", "")
        await self._integrations.save(organization_id, PROVIDER, {key: value for key, value in credentials.items() if value})
        query = urllib.parse.urlencode({"client_id": client_id, "redirect_uri": body.redirect_uri, "response_type": "code",
                                        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state,
                                        "include_granted_scopes": "true"})
        return {"auth_url": f"{AUTH_URL}?{query}"}

    async def callback(self, organization_id: str, body: CallbackInput) -> dict[str, Any]:
        credentials = await self._credentials(organization_id) or {}
        expected = credentials.get("oauth_state", "")
        if not expected or not secrets.compare_digest(expected, body.state):
            raise ApiError(422, "google_state_mismatch", "Esse retorno do Google não é desta conexão. Clique em Conectar Google Ads de novo.")
        form = urllib.parse.urlencode({"code": body.code, "client_id": credentials["client_id"], "client_secret": credentials["client_secret"],
                                       "redirect_uri": credentials.get("redirect_uri", ""), "grant_type": "authorization_code"})
        status, payload = await asyncio.to_thread(self._http, "POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
                                                  form.encode())
        refresh = payload.get("refresh_token") if isinstance(payload, dict) else None
        if status != 200 or not refresh:
            if status == 200:
                raise ApiError(422, "google_no_refresh_token", "O Google não liberou o acesso permanente. Remova o acesso da Kiara em "
                                                               "myaccount.google.com/permissions e conecte de novo.")
            raise ApiError(422, "google_oauth_failed", friendly_ads_error(status, payload))
        kiara_keys = {"client_id", "client_secret", "developer_token"} if credentials.get("platform") else set()
        saved = {key: value for key, value in credentials.items() if key != "oauth_state" and key not in kiara_keys}
        saved.update({"refresh_token": str(refresh), "connected_at": self._now().isoformat()})
        await self._integrations.save(organization_id, PROVIDER, saved)
        return await self.status(organization_id)

    async def disconnect(self, organization_id: str) -> None:
        if self._integrations is not None:
            await self._integrations.disconnect(organization_id, PROVIDER)

    # ---------------------------------------------------------- clients

    async def link_client(self, organization_id: str, client_id: UUID, body: LinkInput) -> dict[str, Any]:
        name = ""
        if body.customer_id:
            client = await self._client(organization_id)
            try:
                accounts = await asyncio.to_thread(client.accounts)
            except AdsError as error:
                raise ApiError(422, "google_ads_error", str(error)) from None
            account = next((item for item in accounts if item["customer_id"] == body.customer_id), None)
            if not account:
                raise ApiError(422, "google_ads_account_not_found", "Essa conta de anúncios não aparece no Google Ads conectado pela agência.")
            name = account["name"]
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """UPDATE marketing_clients SET google_ads_customer_id=%s,google_ads_name=%s,updated_at=now()
                   WHERE organization_id=%s AND id=%s RETURNING id""", (body.customer_id, name, org, client_id))).fetchone()
            if not row:
                raise ApiError(404, "client_not_found", "Cliente não encontrado.")
            await connection.execute("DELETE FROM marketing_ads_campaigns WHERE organization_id=%s AND client_id=%s", (org, client_id))
            await queue_ads_sync(connection, org, client_id, self._now() if body.customer_id else None)
        if body.customer_id:
            try:
                await self.sync_client(organization_id, client_id)
            except ApiError:
                pass  # linked anyway; the problem shows on the campaigns page and the worker retries
        return {"google_ads_customer_id": body.customer_id, "google_ads_name": name}

    async def _customer(self, organization_id: str, client_id: UUID) -> str:
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "SELECT google_ads_customer_id FROM marketing_clients WHERE organization_id=%s AND id=%s",
                (_uuid("organization", organization_id), client_id))).fetchone()
        if not row:
            raise ApiError(404, "client_not_found", "Cliente não encontrado.")
        if not row["google_ads_customer_id"]:
            raise ApiError(422, "google_ads_not_linked", "Escolha a conta do Google Ads desse cliente primeiro.")
        return row["google_ads_customer_id"]

    async def sync_client(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        customer = await self._customer(organization_id, client_id)
        client = await self._client(organization_id)
        first, last = month_now(self._now())
        try:
            campaigns = await asyncio.to_thread(client.campaigns, customer, first, last)
        except AdsError as error:
            raise ApiError(422, "google_ads_error", str(error)) from None
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute("DELETE FROM marketing_ads_campaigns WHERE organization_id=%s AND client_id=%s", (org, client_id))
            for item in campaigns[:500]:
                await connection.execute(
                    """INSERT INTO marketing_ads_campaigns(organization_id,client_id,campaign_id,name,status,channel,budget_id,
                         daily_budget_micros,month,cost_micros,impressions,clicks,conversions,synced_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())""",
                    (org, client_id, item["campaign_id"], item["name"], item["status"], item["channel"], item["budget_id"],
                     item["daily_budget_micros"], first, item["cost_micros"], item["impressions"], item["clicks"], item["conversions"]))
            await queue_ads_sync(connection, org, client_id, self._now() + SYNC_EVERY)
            # Kiara's own campaigns follow what Google says (paused by the owner in Google, ended on their date).
            await connection.execute(
                """UPDATE marketing_google_launches l SET status=CASE WHEN l.ends_on < %s THEN 'finished'
                     WHEN c.status='PAUSED' THEN 'paused' WHEN c.status='ENABLED' THEN 'active' ELSE l.status END, updated_at=now()
                   FROM marketing_ads_campaigns c WHERE l.organization_id=%s AND l.client_id=%s AND l.status IN ('active','paused')
                     AND c.organization_id=l.organization_id AND c.client_id=l.client_id AND c.campaign_id=l.google_campaign_id""",
                (self._now().astimezone(BRASILIA).date(), org, client_id))
        return await self.campaigns(organization_id, client_id)

    async def campaigns(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            client = await (await connection.execute(
                "SELECT google_ads_customer_id,google_ads_name FROM marketing_clients WHERE organization_id=%s AND id=%s",
                (org, client_id))).fetchone()
            if not client:
                raise ApiError(404, "client_not_found", "Cliente não encontrado.")
            rows = await (await connection.execute(
                """SELECT * FROM marketing_ads_campaigns WHERE organization_id=%s AND client_id=%s
                   ORDER BY (status='ENABLED') DESC, cost_micros DESC, lower(name)""", (org, client_id))).fetchall()
        items = [_campaign_row(row) for row in rows]
        return {"customer_id": client["google_ads_customer_id"], "name": client["google_ads_name"], "campaigns": items,
                "synced_at": max((item["synced_at"] for item in items), default=None),
                "totals": {"cost_cents": sum(item["cost_cents"] for item in items),
                           "clicks": sum(item["clicks"] for item in items),
                           "impressions": sum(item["impressions"] for item in items),
                           "conversions": round(sum(item["conversions"] for item in items), 2),
                           "daily_budget_cents": sum(item["daily_budget_cents"] for item in items if item["status"] == "ENABLED")}}

    async def ready(self, organization_id: str, client_id: UUID) -> bool:
        """Google Ads connected and this company's ad account chosen."""
        try:
            await self._customer(organization_id, client_id)
        except ApiError:
            return False
        credentials = await self._credentials(organization_id) or {}
        return bool(credentials.get("refresh_token"))

    async def launch_search(self, organization_id: str, client_id: UUID, *, marketing_campaign_id: UUID | None, google: dict[str, Any],
                            name: str, daily_cents: int, start: date, end: date, final_url: str, latitude: float | None,
                            longitude: float | None, radius_km: float) -> dict[str, Any]:
        """Create one Google search campaign from the campaign team's plan (approved by the owner). It ends by itself on `end`."""
        from .marketing_traffic import google_campaign_id, google_search_operations

        customer = await self._customer(organization_id, client_id)
        client = await self._client(organization_id)
        operations = google_search_operations(customer, google, name=name, daily_cents=daily_cents, start=start, end=end,
                                              final_url=final_url, latitude=latitude, longitude=longitude, radius_km=radius_km)
        campaign_id, problem = "", ""
        try:
            campaign_id = google_campaign_id(await asyncio.to_thread(client.mutate, customer, operations))
            if not campaign_id:
                problem = "O Google não confirmou a criação da campanha."
        except AdsError as error:
            problem = str(error)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """INSERT INTO marketing_google_launches(organization_id,client_id,marketing_campaign_id,google_campaign_id,name,
                     daily_budget_cents,starts_on,ends_on,status,error,keywords) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (org, client_id, marketing_campaign_id, campaign_id, name[:300], daily_cents, start, end,
                 "failed" if problem else "active", problem[:1000], len(google["keywords"])))).fetchone()
            if not problem:
                await queue_ads_sync(connection, org, client_id, self._now() + timedelta(minutes=10))
        return {"id": str(row["id"]), "google_campaign_id": campaign_id, "error": problem}

    async def change_status(self, organization_id: str, client_id: UUID, campaign_id: str, status: str) -> dict[str, Any]:
        customer = await self._customer(organization_id, client_id)
        client = await self._client(organization_id)
        try:
            await asyncio.to_thread(client.set_status, customer, campaign_id, status)
        except AdsError as error:
            raise ApiError(422, "google_ads_error", str(error)) from None
        return await self.sync_client(organization_id, client_id)

    async def change_budget(self, organization_id: str, client_id: UUID, campaign_id: str, cents: int) -> dict[str, Any]:
        customer = await self._customer(organization_id, client_id)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "SELECT budget_id FROM marketing_ads_campaigns WHERE organization_id=%s AND client_id=%s AND campaign_id=%s",
                (org, client_id, digits(campaign_id)))).fetchone()
        if not row or not row["budget_id"]:
            raise ApiError(404, "campaign_not_found", "Campanha não encontrada. Atualize os dados e tente de novo.")
        client = await self._client(organization_id)
        try:
            await asyncio.to_thread(client.set_budget, customer, row["budget_id"], cents * 10_000)
        except AdsError as error:
            raise ApiError(422, "google_ads_error", str(error)) from None
        return await self.sync_client(organization_id, client_id)

    async def month_results(self, organization_id: str, client_id: UUID, first: date, last: date) -> dict[str, Any] | None:
        """The ads numbers of a whole month for the report, straight from Google; None when not linked or not reachable."""
        try:
            customer = await self._customer(organization_id, client_id)
            client = await self._client(organization_id)
            campaigns = await asyncio.to_thread(client.campaigns, customer, first, last)
        except (ApiError, AdsError):
            return None
        cost = sum(item["cost_micros"] for item in campaigns)
        return {"cost_micros": cost, "spend": money(cost), "clicks": sum(item["clicks"] for item in campaigns),
                "impressions": sum(item["impressions"] for item in campaigns),
                "conversions": round(sum(item["conversions"] for item in campaigns), 1)}

    # ---------------------------------------------------------- worker

    async def tick(self, worker: str = "marketing-ads", budget_seconds: float = 25) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + budget_seconds
        async with await self._postgres._connect() as connection, connection.transaction():
            jobs = await (await connection.execute(
                """WITH due AS (SELECT organization_id,kind,ref_id FROM marketing_jobs
                     WHERE kind='ads_sync' AND due_at<=now() AND (lease_owner IS NULL OR lease_expires_at<now())
                     ORDER BY due_at FOR UPDATE SKIP LOCKED LIMIT 5)
                   UPDATE marketing_jobs j SET lease_owner=%s,lease_expires_at=now()+interval '5 minutes',attempts=j.attempts+1
                   FROM due WHERE j.organization_id=due.organization_id AND j.kind=due.kind AND j.ref_id=due.ref_id
                   RETURNING j.organization_id,j.ref_id""", (worker[:200],))).fetchall()
        synced = 0
        for job in jobs:
            if asyncio.get_running_loop().time() > deadline:
                break
            try:
                await self.sync_client(str(job["organization_id"]), job["ref_id"])
                synced += 1
            except Exception:  # noqa: BLE001 - not linked anymore, token revoked...: try again later, never block the queue
                async with await self._postgres._connect() as connection:
                    await connection.execute(
                        """UPDATE marketing_jobs SET lease_owner=NULL,due_at=now()+interval '6 hours'
                           WHERE organization_id=%s AND kind='ads_sync' AND ref_id=%s""", (job["organization_id"], job["ref_id"]))
        return {"ads_synced": synced}


async def queue_ads_sync(connection, org: UUID, client_id: UUID, due: datetime | None) -> None:
    if due is None:
        await connection.execute("DELETE FROM marketing_jobs WHERE organization_id=%s AND kind='ads_sync' AND ref_id=%s", (org, client_id))
        return
    await connection.execute(
        """INSERT INTO marketing_jobs(organization_id,kind,ref_id,due_at) VALUES (%s,'ads_sync',%s,%s)
           ON CONFLICT (organization_id,kind,ref_id) DO UPDATE SET due_at=excluded.due_at,lease_owner=NULL,lease_expires_at=NULL,attempts=0""",
        (org, client_id, due))


def create_ads_router(service: AdsService | None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing", tags=["marketing"])

    def svc() -> AdsService:
        if service is None:
            raise ApiError(503, "marketing_unavailable", "O KIARA Marketing está indisponível no momento.")
        return service

    def can_write(context: RequestContext) -> None:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "insufficient_role", "Acesso restrito a quem administra o marketing da empresa.")

    @router.get("/ads/google")
    async def status(context: Context) -> dict[str, Any]:
        return await svc().status(context.organization_id)

    @router.post("/ads/google/setup")
    async def setup(body: SetupInput, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().setup(context.organization_id, body)

    @router.post("/ads/google/callback")
    async def callback(body: CallbackInput, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().callback(context.organization_id, body)

    @router.delete("/ads/google")
    async def disconnect(context: Context) -> dict[str, Any]:
        can_write(context)
        await svc().disconnect(context.organization_id)
        return {"connected": False}

    @router.put("/clients/{client_id}/google-ads")
    async def link(client_id: UUID, body: LinkInput, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().link_client(context.organization_id, client_id, body)

    @router.get("/clients/{client_id}/google-ads/campaigns")
    async def campaigns(client_id: UUID, context: Context) -> dict[str, Any]:
        return await svc().campaigns(context.organization_id, client_id)

    @router.post("/clients/{client_id}/google-ads/sync")
    async def sync(client_id: UUID, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().sync_client(context.organization_id, client_id)

    @router.post("/clients/{client_id}/google-ads/campaigns/{campaign_id}/status")
    async def campaign_status(client_id: UUID, campaign_id: str, body: StatusInput, context: Context) -> dict[str, Any]:
        can_write(context)
        if not re.fullmatch(r"\d{1,20}", campaign_id):
            raise ApiError(404, "campaign_not_found", "Campanha não encontrada.")
        return await svc().change_status(context.organization_id, client_id, campaign_id, body.status)

    @router.post("/clients/{client_id}/google-ads/campaigns/{campaign_id}/budget")
    async def campaign_budget(client_id: UUID, campaign_id: str, body: BudgetInput, context: Context) -> dict[str, Any]:
        can_write(context)
        if not re.fullmatch(r"\d{1,20}", campaign_id):
            raise ApiError(404, "campaign_not_found", "Campanha não encontrada.")
        return await svc().change_budget(context.organization_id, client_id, campaign_id, body.daily_budget_cents)

    return router
