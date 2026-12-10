"""Official WhatsApp (Meta Cloud API) for each client.

Two ways in:
- Own Meta app (default, needs nothing from Kiara at Meta): the client creates the app, number and permanent token
  in their own Meta account, pastes 4 values here, and Kiara only syncs: subscribes the webhook, reads and replies.
  Webhook signatures are checked with the client's own app secret, kept encrypted with the rest.
- Embedded Signup (only when Kiara's own Meta app is configured below):

Kiara is the Tech Provider: the client clicks one button, creates or picks their WhatsApp Business account and
number inside Meta's own window, and pays Meta directly (payment method added in their WhatsApp Manager).
Kiara only receives a business token for that client's account, kept encrypted per organization.

Platform settings (Kiara's Meta app), all server-side:
  META_APP_ID, META_APP_SECRET, META_WA_CONFIG_ID (Embedded Signup configuration), META_GRAPH_VERSION,
  KIARA_API_PUBLIC_URL (HTTPS base for the per-client webhook, e.g. https://kiara-api-rouge.vercel.app)
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from .channel_webhooks import credentials_for_webhook
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .admins import is_system_admin
from .integrations import IntegrationRepository
from .server_gateway import _opener
from .adapters.postgres import _uuid
from .unified_inbox import ingest_message
from .whatsapp_broadcast import apply_status_updates, status_updates
from .whatsapp_costs import record, status_events

PROVIDER = "whatsapp_cloud"
GRAPH_HOST = "https://graph.facebook.com"
MAX_GRAPH_BODY = 1_000_000
WHATSAPP_MANAGER_URL = "https://business.facebook.com/wa/manage/home/"
_MEDIA_LABELS = {"image": "[imagem]", "video": "[vídeo]", "audio": "[áudio]", "voice": "[áudio]", "document": "[documento]",
                 "sticker": "[figurinha]", "location": "[localização]", "contacts": "[contato]"}


class GraphError(RuntimeError):
    """Sanitized Graph API failure: carries Meta's numeric code and a safe message, never tokens or bodies."""

    def __init__(self, status: int, code: int | None, message: str):
        super().__init__(message)
        self.status, self.code = status, code


def platform_settings() -> dict[str, str]:
    version = os.getenv("META_GRAPH_VERSION", "").strip() or "v23.0"
    return {"app_id": os.getenv("META_APP_ID", "").strip(), "app_secret": os.getenv("META_APP_SECRET", "").strip(),
            "config_id": os.getenv("META_WA_CONFIG_ID", "").strip(),
            "graph_version": version if re.fullmatch(r"v\d{2}\.\d", version) else "v23.0",
            "public_url": os.getenv("KIARA_API_PUBLIC_URL", "").strip().rstrip("/")}


def missing_settings(settings: dict[str, str]) -> list[str]:
    missing = [name for name, key in (("META_APP_ID", "app_id"), ("META_APP_SECRET", "app_secret"),
                                      ("META_WA_CONFIG_ID", "config_id"), ("KIARA_API_PUBLIC_URL", "public_url")) if not settings[key]]
    if settings["app_id"] and not settings["app_id"].isdigit():
        missing.append("META_APP_ID (numérico)")
    if settings["config_id"] and not settings["config_id"].isdigit():
        missing.append("META_WA_CONFIG_ID (numérico)")
    if settings["public_url"] and (urlsplit(settings["public_url"]).scheme != "https" or not urlsplit(settings["public_url"]).hostname):
        missing.append("KIARA_API_PUBLIC_URL (HTTPS)")
    return missing


def graph(method: str, path: str, *, version: str, token: str | None = None, params: dict | None = None,
          body: dict | None = None, timeout: float = 20) -> dict[str, Any]:
    """One Graph API call: HTTPS only to graph.facebook.com, no redirects, bounded body, sanitized errors."""
    url = f"{GRAPH_HOST}/{version}/{path.lstrip('/')}" + (("?" + urlencode(params)) if params else "")
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with _opener.open(request, timeout=timeout) as response:
            raw, status = response.read(MAX_GRAPH_BODY + 1), response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(MAX_GRAPH_BODY + 1), error.code
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise GraphError(0, None, "A Meta não respondeu.") from None
    try:
        payload = json.loads(raw[:MAX_GRAPH_BODY] or b"{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    if not 200 <= status < 300 or (isinstance(payload, dict) and "error" in payload):
        error = payload.get("error") if isinstance(payload, dict) and isinstance(payload.get("error"), dict) else {}
        code = error.get("code") if isinstance(error.get("code"), int) else None
        message = error.get("error_user_msg") or error.get("message") or "Erro na Meta."
        raise GraphError(status, code, str(message)[:300])
    if not isinstance(payload, dict):
        raise GraphError(status, None, "Resposta inesperada da Meta.")
    return payload


def public_state(credentials: dict[str, str] | None) -> dict[str, Any]:
    if not credentials:
        return {"connected": False}
    return {"connected": True, "display_phone_number": credentials.get("display_phone_number", ""),
            "verified_name": credentials.get("verified_name", ""), "quality_rating": credentials.get("quality_rating", ""),
            "registered": credentials.get("registered") == "true", "connected_at": credentials.get("connected_at", ""),
            "manager_url": WHATSAPP_MANAGER_URL}


class ConnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=10, max_length=2000, pattern=r"^[A-Za-z0-9_\-.#]+$")
    waba_id: str = Field(pattern=r"^[0-9]{5,30}$")
    phone_number_id: str = Field(pattern=r"^[0-9]{5,30}$")


class ManualConnectRequest(BaseModel):
    """The client's own Meta app: permanent System User token, account and number ids, and the app secret."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    access_token: str = Field(min_length=40, max_length=1000, pattern=r"^[A-Za-z0-9_\-.]+$")
    waba_id: str = Field(pattern=r"^[0-9]{5,30}$")
    phone_number_id: str = Field(pattern=r"^[0-9]{5,30}$")
    app_secret: str = Field(pattern=r"^[0-9a-fA-F]{32}$")


def _owner_or_admin(context: RequestContext) -> None:
    if context.role not in {"owner", "admin"}:
        raise ApiError(403, "insufficient_permission", "Somente owner ou admin conectam o WhatsApp oficial.")


class WhatsAppCloudService:
    def __init__(self, integrations: IntegrationRepository | None, graph_call=graph, on_inbound=None, health=None):
        self.integrations = integrations
        self.graph = graph_call
        self.on_inbound = on_inbound  # (organization_id, thread_ids) -> answers Atendimento flows right away
        self.health = health  # whatsapp_health.WhatsAppHealthService: token, webhook and quality watched hourly
        self.media_helpers: dict[str, Any] = {}  # tests: transcriber / describer stand-ins

    async def understand_media(self, organization_id: str, credentials: dict[str, str], items: list, *, deadline: float) -> int:
        """Voice notes and photos just stored become what was said / what they show. Returns how many."""
        from .unified_inbox import refresh_qualification
        from .whatsapp_media import MAX_MEDIA_PER_EVENT, understand

        texts = []
        for result, reference in items[:MAX_MEDIA_PER_EVENT]:
            try:
                text = await understand(credentials, reference, deadline=deadline, graph_call=self.graph, **self.media_helpers)
            except Exception:  # noqa: BLE001 - the label stays
                text = ""
            if text:
                texts.append((result, text))
        if not texts:
            return 0
        try:
            org = _uuid("organization", organization_id)
            async with self._repository()._postgres._transaction(organization_id) as connection:
                for result, text in texts:
                    await connection.execute("UPDATE messages SET body=%s WHERE organization_id=%s AND id=%s",
                                             (text[:10000], org, _uuid("message", result["message_id"])))
                    # what was said counts like typed text (e.g. "não quero mais receber" in a voice note)
                    await refresh_qualification(connection, org, _uuid("thread", result["thread_id"]),
                                                _uuid("consumer", result["consumer_id"]))
        except Exception:  # noqa: BLE001 - the message keeps its label
            return 0
        return len(texts)

    async def _watch(self, organization_id: str, *, forget: bool = False) -> None:
        if self.health is None:
            return
        try:
            await (self.health.forget if forget else self.health.watch)(organization_id)
        except Exception:  # noqa: BLE001 - before migration 0055; the connection itself is done
            pass

    def _repository(self) -> IntegrationRepository:
        if self.integrations is None:
            raise ApiError(503, "integrations_not_configured", "O cofre de credenciais não está configurado no servidor.")
        return self.integrations

    async def status(self, context: RequestContext) -> dict[str, Any]:
        settings = platform_settings()
        missing = missing_settings(settings)
        credentials = await self._repository().credentials_for(context.organization_id, PROVIDER) if self.integrations else None
        result = {**public_state(credentials), "platform_ready": not missing,
                  # Public values the browser needs to open Meta's window; the app secret never leaves the server.
                  "app_id": settings["app_id"] if not missing else "", "config_id": settings["config_id"] if not missing else "",
                  "graph_version": settings["graph_version"]}
        if missing and is_system_admin(context.email):
            result["missing_settings"] = missing
        if credentials and self.health is not None:
            result["health"] = await self.health.health(context.organization_id)
        if credentials and credentials.get("mode") == "manual" and context.role in {"owner", "admin"}:
            # Shown so the client can paste them in their own Meta app if Meta did not take the automatic setup.
            result["webhook_url"] = self.webhook_url(context.organization_id, credentials.get("base_url", ""))
            result["verify_token"] = credentials.get("verify_token", "")
        return result

    @staticmethod
    def webhook_url(organization_id: str, base_url: str) -> str:
        base = platform_settings()["public_url"] or base_url
        return f"{base.rstrip('/')}/v1/channels/whatsapp-cloud/{organization_id}/webhook"

    async def connect_manual(self, context: RequestContext, body: ManualConnectRequest, base_url: str) -> dict[str, Any]:
        """Client's own Meta app: check the values with Meta, subscribe the webhook, register the number if needed."""
        _owner_or_admin(context)
        repository = self._repository()
        version = platform_settings()["graph_version"]
        token = body.access_token
        # Proves the secret belongs to the token's app: Meta rejects a wrong appsecret_proof.
        proof = hmac.new(body.app_secret.encode(), token.encode(), hashlib.sha256).hexdigest()
        try:
            info = await asyncio.to_thread(self.graph, "GET", body.phone_number_id, version=version, token=token, params={
                "fields": "display_phone_number,verified_name,quality_rating,platform_type", "appsecret_proof": proof})
            numbers = await asyncio.to_thread(self.graph, "GET", f"{body.waba_id}/phone_numbers", version=version, token=token,
                                              params={"fields": "id", "appsecret_proof": proof})
        except GraphError as error:
            raise ApiError(422, "whatsapp_official_invalid", f"A Meta não aceitou esses dados: {error}") from None
        if not any(isinstance(item, dict) and str(item.get("id")) == body.phone_number_id for item in numbers.get("data") or []):
            raise ApiError(422, "whatsapp_official_invalid", "Esse número não pertence a essa conta do WhatsApp Business.")
        try:  # a temporary token stops in hours; only a permanent System User token keeps Kiara connected
            debug = await asyncio.to_thread(self.graph, "GET", "debug_token", version=version, token=token,
                                            params={"input_token": token, "appsecret_proof": proof})
            expires = int((debug.get("data") or {}).get("expires_at") or 0)
        except (GraphError, TypeError, ValueError, AttributeError):
            expires = 0
        if expires and expires < datetime.now(UTC).timestamp() + 30 * 86400:
            raise ApiError(422, "whatsapp_official_temporary_token",
                           "Esse token é temporário e vai parar de funcionar. Gere um token permanente de Usuário do sistema.")
        verify_token = secrets.token_urlsafe(24)
        callback = self.webhook_url(context.organization_id, base_url)
        credentials = {"access_token": token, "waba_id": body.waba_id, "phone_number_id": body.phone_number_id,
                       "app_secret": body.app_secret, "mode": "manual", "verify_token": verify_token, "base_url": base_url[:200],
                       "pin": f"{secrets.randbelow(900000) + 100000}", "connected_at": datetime.now(UTC).isoformat(),
                       "registered": "true" if info.get("platform_type") == "CLOUD_API" else "false",
                       **{key: str(info.get(key) or "")[:120] for key in ("display_phone_number", "verified_name", "quality_rating")}}
        # Saved before subscribing: Meta checks the callback right away and the webhook reads the verify token.
        await repository.save(context.organization_id, PROVIDER, credentials)
        try:
            try:
                await asyncio.to_thread(self.graph, "POST", f"{body.waba_id}/subscribed_apps", version=version, token=token,
                                        body={"override_callback_uri": callback, "verify_token": verify_token})
            except GraphError:  # app without a default webhook yet: subscribe anyway; the client pastes the URL in their app
                await asyncio.to_thread(self.graph, "POST", f"{body.waba_id}/subscribed_apps", version=version, token=token)
            if credentials["registered"] != "true":
                try:
                    await asyncio.to_thread(self.graph, "POST", f"{body.phone_number_id}/register", version=version, token=token,
                                            body={"messaging_product": "whatsapp", "pin": credentials["pin"]})
                    credentials["registered"] = "true"
                except GraphError:
                    pass  # e.g. a two-step PIN the client already set; shown as "not activated yet"
        except GraphError as error:
            await self._forget(context.organization_id)
            raise ApiError(502, "whatsapp_official_failed", f"A Meta recusou a conexão: {error}") from None
        await repository.save(context.organization_id, PROVIDER, credentials)
        await self._watch(context.organization_id)
        return {**public_state(credentials), "webhook_url": callback, "verify_token": verify_token}

    async def connect(self, context: RequestContext, body: ConnectRequest) -> dict[str, Any]:
        _owner_or_admin(context)
        settings = platform_settings()
        if missing_settings(settings):
            raise ApiError(503, "whatsapp_official_unavailable", "A conexão oficial ainda não está disponível. Fale com o suporte da Kiara.")
        repository = self._repository()
        version = settings["graph_version"]
        try:
            # 1. The code from Meta's window lives ~30 s: exchange it first for this client's business token.
            exchanged = await asyncio.to_thread(self.graph, "GET", "oauth/access_token", version=version, params={
                "client_id": settings["app_id"], "client_secret": settings["app_secret"], "code": body.code})
            token = exchanged.get("access_token")
            if not isinstance(token, str) or len(token) < 20:
                raise GraphError(200, None, "A Meta não devolveu o acesso.")
            # 2. Messages from this client's account go to their own Kiara webhook (organization in the URL).
            verify_token = secrets.token_urlsafe(24)
            callback = f"{settings['public_url']}/v1/channels/whatsapp-cloud/{context.organization_id}/webhook"
            credentials = {"access_token": token, "waba_id": body.waba_id, "phone_number_id": body.phone_number_id,
                           "verify_token": verify_token, "pin": f"{secrets.randbelow(900000) + 100000}",
                           "connected_at": datetime.now(UTC).isoformat(), "registered": "false"}
            # Saved before subscribing: Meta verifies the callback URL immediately, and the webhook reads this token.
            await repository.save(context.organization_id, PROVIDER, credentials)
            await asyncio.to_thread(self.graph, "POST", f"{body.waba_id}/subscribed_apps", version=version, token=token,
                                    body={"override_callback_uri": callback, "verify_token": verify_token})
            # 3. Register the number on the Cloud API with a two-step verification PIN that Kiara keeps.
            try:
                await asyncio.to_thread(self.graph, "POST", f"{body.phone_number_id}/register", version=version, token=token,
                                        body={"messaging_product": "whatsapp", "pin": credentials["pin"]})
                credentials["registered"] = "true"
            except GraphError:
                credentials["registered"] = "false"  # e.g. already registered elsewhere; shown to the client
            info = await asyncio.to_thread(self.graph, "GET", body.phone_number_id, version=version, token=token,
                                           params={"fields": "display_phone_number,verified_name,quality_rating"})
            credentials.update({key: str(info.get(key) or "")[:120] for key in ("display_phone_number", "verified_name", "quality_rating")})
            await repository.save(context.organization_id, PROVIDER, credentials)
        except GraphError as error:
            await self._forget(context.organization_id)
            raise ApiError(502, "whatsapp_official_failed", f"A Meta recusou a conexão: {error}") from None
        await self._watch(context.organization_id)
        return public_state(credentials)

    async def _forget(self, organization_id: str) -> None:
        try:
            await self._repository().disconnect(organization_id, PROVIDER)
        except Exception:  # noqa: BLE001 - best effort cleanup of a half-made connection
            pass

    async def disconnect(self, context: RequestContext) -> dict[str, Any]:
        _owner_or_admin(context)
        repository = self._repository()
        credentials = await repository.credentials_for(context.organization_id, PROVIDER)
        if credentials:
            try:  # stop Meta from sending this account's events to Kiara; the client's account itself is untouched
                await asyncio.to_thread(self.graph, "DELETE", f"{credentials['waba_id']}/subscribed_apps",
                                        version=platform_settings()["graph_version"], token=credentials["access_token"])
            except GraphError:
                pass
        await repository.disconnect(context.organization_id, PROVIDER)
        await self._watch(context.organization_id, forget=True)
        return {"connected": False}


def send_text(credentials: dict[str, str], phone: str, text: str) -> str:
    """Reply through the client's official number (inside WhatsApp's 24 h service window). Returns Meta's id."""
    result = graph("POST", f"{credentials['phone_number_id']}/messages", version=platform_settings()["graph_version"],
                   token=credentials["access_token"], body={"messaging_product": "whatsapp", "recipient_type": "individual",
                                                            "to": phone, "type": "text", "text": {"body": text[:4096]}})
    messages = result.get("messages")
    identifier = messages[0].get("id") if isinstance(messages, list) and messages and isinstance(messages[0], dict) else None
    if not isinstance(identifier, str) or not identifier:
        raise RuntimeError("Recibo da Meta ausente.")
    return identifier


def send_menu(credentials: dict[str, str], phone: str, body: str, options: list[str]) -> str:
    """A question with tappable answers: up to 3 short options as buttons, otherwise a list (up to 10).
    The customer's tap arrives back as the option's text, so the flow reads it like a typed answer."""
    labels = [str(label).strip() for label in options if str(label).strip()][:10]
    if len(labels) <= 3 and all(len(label) <= 20 for label in labels):
        action: dict[str, Any] = {"buttons": [{"type": "reply", "reply": {"id": f"opt{index}", "title": label}}
                                              for index, label in enumerate(labels, 1)]}
        kind = "button"
    else:
        action = {"button": "Ver opções", "sections": [{"title": "Opções", "rows": [
            {"id": f"opt{index}", "title": label[:24]} for index, label in enumerate(labels, 1)]}]}
        kind = "list"
    result = graph("POST", f"{credentials['phone_number_id']}/messages", version=platform_settings()["graph_version"],
                   token=credentials["access_token"], body={"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone,
                                                            "type": "interactive", "interactive": {"type": kind, "body": {"text": body[:1024] or "Escolha uma opção:"},
                                                                                                   "action": action}})
    messages = result.get("messages")
    identifier = messages[0].get("id") if isinstance(messages, list) and messages and isinstance(messages[0], dict) else None
    if not isinstance(identifier, str) or not identifier:
        raise RuntimeError("Recibo da Meta ausente.")
    return identifier


def ad_referral(referral: Any) -> dict[str, str] | None:
    """The ad a person tapped before writing (Click-to-WhatsApp "referral"): which ad and what it said."""
    if not isinstance(referral, dict) or str(referral.get("source_type") or "").lower() != "ad":
        return None
    source_id = str(referral.get("source_id") or "")
    if not source_id.isdigit():
        return None
    return {"source_id": source_id[:40], "headline": str(referral.get("headline") or "")[:200],
            "body": str(referral.get("body") or "")[:300], "source_url": str(referral.get("source_url") or "")[:500],
            "kind": "click_to_whatsapp", "at": datetime.now(UTC).isoformat()}


def cloud_messages(payload: dict[str, Any], phone_number_id: str) -> list[dict[str, Any]]:
    """Meta webhook payload -> inbox messages. Rejects events addressed to another number."""
    from .whatsapp_media import media_reference

    if payload.get("object") != "whatsapp_business_account" or not isinstance(payload.get("entry"), list):
        raise ValueError("Evento inválido.")
    messages = []
    for entry in payload["entry"][:50]:
        for change in (entry.get("changes") or [])[:50]:
            value = change.get("value") or {}
            if change.get("field") != "messages":
                continue
            if str((value.get("metadata") or {}).get("phone_number_id", "")) != phone_number_id:
                raise ValueError("Número divergente.")
            names = {str(c.get("wa_id")): str((c.get("profile") or {}).get("name") or "")[:160] for c in (value.get("contacts") or []) if isinstance(c, dict)}
            for message in (value.get("messages") or [])[:100]:
                sender, identifier, kind = str(message.get("from", "")), message.get("id"), str(message.get("type", ""))
                if not sender.isdigit() or not isinstance(identifier, str):
                    continue
                if kind == "text":
                    text = str((message.get("text") or {}).get("body") or "")
                elif kind == "interactive":  # a tap on a menu button or list row: read as the option's text
                    interactive = message.get("interactive") if isinstance(message.get("interactive"), dict) else {}
                    reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
                    text = str(reply.get("title") or "") if isinstance(reply, dict) else ""
                elif kind == "button":  # quick reply of a template message
                    text = str((message.get("button") or {}).get("text") or "")
                else:
                    media = message.get(kind) if isinstance(message.get(kind), dict) else {}
                    text = str(media.get("caption") or "") or _MEDIA_LABELS.get(kind, "[mensagem]")
                item = {"channel": "whatsapp", "identity": sender, "external_id": identifier[:250],
                        "text": text[:10000] or "[mensagem]", "direction": "inbound", "name": names.get(sender, ""),
                        "occurred_at": datetime.fromtimestamp(int(message.get("timestamp", 0)) or datetime.now(UTC).timestamp(), UTC)}
                if ad := ad_referral(message.get("referral")):
                    item["metadata"] = {"ad": ad}
                if reference := media_reference(message):
                    item["media"] = reference  # voice note or photo: understood after it is stored (whatsapp_media)
                messages.append(item)
    return messages


def create_whatsapp_cloud_router(service: WhatsAppCloudService) -> APIRouter:
    router = APIRouter(tags=["whatsapp-official"])

    @router.get("/v1/whatsapp-official/status")
    async def status(response: Response, context: Annotated[RequestContext, Depends(authenticated_context)]):
        response.headers["Cache-Control"] = "no-store, private"
        return await service.status(context)

    @router.post("/v1/whatsapp-official/connect")
    async def connect(body: ConnectRequest, response: Response, context: Annotated[RequestContext, Depends(authenticated_context)]):
        response.headers["Cache-Control"] = "no-store, private"
        return await service.connect(context, body)

    @router.post("/v1/whatsapp-official/connect-manual")
    async def connect_manual(body: ManualConnectRequest, request: Request, response: Response,
                             context: Annotated[RequestContext, Depends(authenticated_context)]):
        response.headers["Cache-Control"] = "no-store, private"
        return await service.connect_manual(context, body, str(request.base_url).replace("http://", "https://", 1))

    @router.delete("/v1/whatsapp-official")
    async def disconnect(response: Response, context: Annotated[RequestContext, Depends(authenticated_context)]):
        response.headers["Cache-Control"] = "no-store, private"
        return await service.disconnect(context)

    @router.get("/v1/channels/whatsapp-cloud/{organization_id}/webhook")
    async def challenge(organization_id: str, request: Request):
        credentials = await credentials_for_webhook(service._repository(), organization_id, PROVIDER)
        query = request.query_params
        if (query.get("hub.mode") != "subscribe" or not credentials.get("verify_token")
                or not hmac.compare_digest(query.get("hub.verify_token", ""), credentials["verify_token"])):
            raise ApiError(401, "webhook_invalid", "Verificação de canal inválida.")
        return PlainTextResponse(query.get("hub.challenge", ""))

    @router.post("/v1/channels/whatsapp-cloud/{organization_id}/webhook")
    async def webhook(organization_id: str, request: Request):
        repository = service._repository()
        credentials = await credentials_for_webhook(repository, organization_id, PROVIDER)
        raw = await request.body()
        if not raw or len(raw) > 262144:
            raise ApiError(413, "webhook_too_large", "Evento acima do limite.")
        # Own-app connections are signed with the client's secret; Embedded Signup ones with Kiara's.
        secret = credentials.get("app_secret") or platform_settings()["app_secret"]
        expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(request.headers.get("x-hub-signature-256", ""), expected):
            raise ApiError(401, "webhook_invalid", "Evento não autenticado.")
        try:
            payload = json.loads(raw)
            messages = cloud_messages(payload, credentials["phone_number_id"])
            statuses = status_events(payload, credentials["phone_number_id"])
            deliveries = status_updates(payload, credentials["phone_number_id"])
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            raise ApiError(401, "webhook_invalid", "Evento inválido.") from None
        started = time.monotonic()
        accepted, threads, media = 0, [], []
        async with repository._postgres._transaction(organization_id) as connection:
            if statuses:  # what Meta charged (or not) for each of the client's messages
                org = _uuid("organization", organization_id)
                for event in statuses:
                    await record(connection, org, "message", **event)
            if deliveries:  # WhatsApp → Campanhas: delivered / read / failed per person
                await apply_status_updates(connection, _uuid("organization", organization_id), deliveries)
            for message in messages:
                reference = message.pop("media", None)
                result = await ingest_message(connection, organization_id, **message)
                accepted += int(result["inserted"])
                if result["inserted"]:
                    threads.append(result["thread_id"])
                    if reference and result.get("message_id"):
                        media.append((result, reference))
        if media:  # stored first with its label (a later webhook already sees it), then understood
            await service.understand_media(organization_id, credentials, media, deadline=started + 12)
        if threads and service.on_inbound is not None:
            try:  # Meta waits ~20 s; whatever does not fit is answered by the worker within a minute
                await service.on_inbound(organization_id, threads, budget=max(4.0, 19 - (time.monotonic() - started)))
            except Exception:  # noqa: BLE001 - the message is stored; never make Meta resend it
                pass
        return {"accepted": accepted}

    return router
