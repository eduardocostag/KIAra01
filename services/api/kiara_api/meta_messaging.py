"""Instagram Direct and Messenger in the one inbox, through the same Meta connection Marketing uses.

- Turning it on (Caixa de entrada → Instagram e Facebook) subscribes each Page of the company to Kiara's Meta app
  (`subscribed_apps`, messages) and records which workspace owns each Page and Instagram account.
- Meta sends every new message to one webhook (`/v1/channels/meta/webhook`), signed with Kiara's app secret;
  the Page or Instagram account in the event says the workspace. Messages land in the same threads as WhatsApp.
- Replies go back through the Page (`/{page_id}/messages`), inside Meta's 24 h window.
- One person, one record: when someone writes their phone number in the Direct or Messenger and a contact with that
  number already exists, the conversation joins that contact.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .marketing_publishing import PROVIDER, MetaClient, PublishError
from .unified_inbox import ingest_message, normalize_phone
from .whatsapp_cloud import graph as default_graph

Context = Annotated[RequestContext, Depends(authenticated_context)]
WRITERS = {"owner", "admin", "operator"}
FIELDS = "messages,messaging_postbacks"
_PHONE = re.compile(r"(?<!\d)(?:\+?55\s*)?\(?(\d{2})\)?\s*(9\s*\d{4})[\s.-]?(\d{4})(?!\d)")
ATTACHMENTS = {"image": "[imagem]", "video": "[vídeo]", "audio": "[áudio]", "file": "[arquivo]", "sticker": "[figurinha]",
               "story_mention": "[mencionou você no story]", "share": "[compartilhou um post]", "reel": "[compartilhou um reels]"}


def webhook_settings() -> dict[str, str]:
    return {"app_secret": os.getenv("META_APP_SECRET", "").strip(),
            "verify_token": os.getenv("META_WEBHOOK_VERIFY_TOKEN", "").strip()}


def phone_in(text: str) -> str:
    """A Brazilian mobile number written in the message, as 55 + DDD + number; "" when none."""
    match = _PHONE.search(text or "")
    if not match:
        return ""
    digits = "55" + "".join(match.groups()).replace(" ", "")
    try:
        return normalize_phone(digits)
    except ValueError:
        return ""


def message_text(body: dict[str, Any]) -> str:
    text = body.get("text")
    if isinstance(text, str) and text.strip():
        return text[:10000]
    for item in body.get("attachments") or []:
        if isinstance(item, dict):
            return ATTACHMENTS.get(str(item.get("type") or ""), "[anexo]")
    return ""


def parse_events(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Meta's webhook body → messages (account id, peer, text, direction). Unknown shapes are skipped."""
    kind = {"page": "facebook", "instagram": "instagram"}.get(str(payload.get("object") or ""))
    if not kind or not isinstance(payload.get("entry"), list):
        raise ValueError("Evento inválido.")
    found = []
    for entry in payload["entry"][:100]:
        account = str((entry or {}).get("id") or "")
        if not account.isdigit():
            continue
        for event in (entry.get("messaging") or [])[:100]:
            body = (event or {}).get("message") or {}
            text = message_text(body)
            if not body.get("mid") or not text:
                continue
            echo = bool(body.get("is_echo"))
            peer = str(((event.get("recipient") if echo else event.get("sender")) or {}).get("id") or "")
            if not peer.isdigit() or peer == account:
                continue
            try:
                occurred = datetime.fromtimestamp(int(event.get("timestamp") or 0) / 1000, UTC)
            except (TypeError, ValueError, OverflowError):
                occurred = datetime.now(UTC)
            found.append({"channel": kind, "account": account, "peer": peer, "mid": str(body["mid"])[:300], "text": text,
                          "occurred_at": occurred, "direction": "outbound" if echo else "inbound"})
    return found


def send_message(meta: MetaClient, page_id: str, peer: str, text: str) -> str:
    """Replies to a Direct or Messenger conversation through the Page (inside Meta's 24 h window)."""
    token = meta.page_token(page_id)
    result = meta.call("POST", f"{page_id}/messages", token=token,
                       body={"recipient": {"id": peer}, "message": {"text": text[:2000]}, "messaging_type": "RESPONSE"})
    identifier = str(result.get("message_id") or "")
    if not identifier:
        raise RuntimeError("A Meta não confirmou o envio.")
    return identifier


class JoinInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consumer_id: str = Field(min_length=1, max_length=64)


class MetaMessaging:
    def __init__(self, postgres: PostgresRepository, integrations, *, graph=default_graph) -> None:
        self._postgres, self._integrations, self._graph = postgres, integrations, graph

    async def _meta(self, organization_id: str) -> MetaClient | None:
        if self._integrations is None:
            return None
        credentials = await self._integrations.credentials_for(organization_id, PROVIDER)
        if not credentials:
            return None
        return MetaClient(credentials["access_token"], credentials.get("app_secret", ""), graph=self._graph)

    # ---- the company's channels

    async def status(self, context: RequestContext) -> dict[str, Any]:
        meta = await self._meta(context.organization_id)
        async with self._postgres._transaction(context.organization_id) as connection:
            rows = await (await connection.execute(
                "SELECT account_id,kind,page_id,name FROM meta_channel_links WHERE organization_id=%s ORDER BY kind,name",
                (_uuid("organization", context.organization_id),))).fetchall()
        return {"meta_connected": meta is not None, "ready": bool(webhook_settings()["verify_token"]),
                "channels": [{"id": row["account_id"], "kind": row["kind"], "name": row["name"]} for row in rows]}

    async def activate(self, context: RequestContext) -> dict[str, Any]:
        """Subscribes every Page the company connected (and its Instagram) to Kiara's messages webhook."""
        if context.role not in WRITERS:
            raise ApiError(403, "forbidden", "Seu acesso não permite conectar canais.")
        meta = await self._meta(context.organization_id)
        if meta is None:
            raise ApiError(422, "meta_not_connected", "Conecte o Instagram e o Facebook em Marketing → Integrações primeiro.")
        try:
            accounts = await asyncio.to_thread(meta.accounts)
        except PublishError as error:
            raise ApiError(422, "meta_invalid", str(error)) from None
        if not accounts:
            raise ApiError(422, "meta_no_pages", "A conexão da Meta não enxerga nenhuma Página.")
        org = _uuid("organization", context.organization_id)
        linked, problems = [], []
        for account in accounts[:20]:
            try:
                token = await asyncio.to_thread(meta.page_token, account["page_id"])
                await asyncio.to_thread(meta.call, "POST", f"{account['page_id']}/subscribed_apps", token=token,
                                        params={"subscribed_fields": FIELDS})
            except PublishError as error:
                problems.append(f"{account['page_name'] or account['page_id']}: {error}")
                continue
            linked.append({"id": account["page_id"], "kind": "page", "page_id": account["page_id"], "name": account["page_name"]})
            if account.get("ig_user_id"):
                linked.append({"id": account["ig_user_id"], "kind": "instagram", "page_id": account["page_id"],
                               "name": "@" + account["ig_username"] if account.get("ig_username") else "Instagram"})
        if not linked:
            raise ApiError(422, "meta_messages_denied", "A Meta não liberou as mensagens: " + "; ".join(problems)[:400])
        async with self._postgres._transaction(context.organization_id) as connection:
            for item in linked:
                taken = await (await connection.execute(
                    "SELECT organization_id FROM meta_channel_links WHERE account_id=%s", (item["id"],))).fetchone()
                if taken and str(taken["organization_id"]) != str(org):
                    problems.append(f"{item['name']}: já está ligada a outra conta da Kiara")
                    continue
                await connection.execute(
                    """INSERT INTO meta_channel_links(account_id,kind,organization_id,page_id,name) VALUES(%s,%s,%s,%s,%s)
                       ON CONFLICT (account_id) DO UPDATE SET page_id=EXCLUDED.page_id,name=EXCLUDED.name,updated_at=now()""",
                    (item["id"], item["kind"], org, item["page_id"], item["name"][:200]))
        status = await self.status(context)
        return {**status, "problems": problems}

    # ---- Meta's webhook

    async def receive(self, raw: bytes, signature: str) -> dict[str, Any]:
        secret = webhook_settings()["app_secret"]
        if not secret:
            raise ApiError(503, "meta_webhook_unavailable", "Canal não configurado.")
        expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature or "", expected):
            raise ApiError(401, "webhook_invalid", "Evento não autenticado.")
        try:
            events = parse_events(json.loads(raw))
        except (ValueError, TypeError, AttributeError):
            raise ApiError(400, "webhook_invalid", "Evento inválido.") from None
        accepted = 0
        owners: dict[str, dict[str, Any] | None] = {}
        for event in events:
            if event["account"] not in owners:
                async with await self._postgres._connect(row_factory=dict_row) as connection:
                    owners[event["account"]] = await (await connection.execute(
                        "SELECT organization_id,page_id FROM meta_channel_links WHERE account_id=%s", (event["account"],))).fetchone()
            owner = owners[event["account"]]
            if not owner:
                continue  # a Page nobody linked: ignored
            accepted += await self._store(str(owner["organization_id"]), owner["page_id"], event)
        return {"accepted": accepted}

    async def _store(self, organization_id: str, page_id: str, event: dict[str, Any]) -> int:
        identity = f"{event['account']}:{event['peer']}"
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            known = await (await connection.execute(
                "SELECT 1 FROM conversation_threads WHERE organization_id=%s AND channel=%s AND provider_thread_id=%s",
                (org, event["channel"], identity))).fetchone()
        name = "" if known else await self._name(organization_id, page_id, event)
        async with self._postgres._transaction(organization_id) as connection:
            result = await ingest_message(
                connection, organization_id, channel=event["channel"], identity=identity, external_id=event["mid"],
                text=event["text"], occurred_at=event["occurred_at"], direction=event["direction"], name=name,
                metadata={"recipient_id": event["peer"], "page_id": page_id, "account_id": event["account"], "via": "meta_page"})
            if result.get("inserted") and event["direction"] == "inbound":
                await join_by_phone(connection, org, event["channel"], identity, event["text"])
        return int(bool(result.get("inserted")))

    async def _name(self, organization_id: str, page_id: str, event: dict[str, Any]) -> str:
        """The person's public name on first contact (best effort: without it the contact is named by channel)."""
        meta = await self._meta(organization_id)
        if meta is None:
            return ""
        fields = "name,username" if event["channel"] == "instagram" else "name"
        try:
            token = await asyncio.to_thread(meta.page_token, page_id)
            data = await asyncio.to_thread(meta.call, "GET", event["peer"], token=token, params={"fields": fields})
        except (PublishError, OSError, ValueError):
            return ""
        name = str(data.get("name") or "").strip() or (f"@{data['username']}" if data.get("username") else "")
        return name[:160]

    # ---- one person, one record

    async def join(self, context: RequestContext, thread_id: str, body: JoinInput) -> dict[str, Any]:
        """Moves a conversation to another contact: the same person writing on another channel."""
        if context.role not in WRITERS:
            raise ApiError(403, "forbidden", "Seu acesso não permite juntar contatos.")
        org, thread, target = (_uuid("organization", context.organization_id), _uuid("thread", thread_id),
                               _uuid("consumer", body.consumer_id))
        async with self._postgres._transaction(context.organization_id) as connection:
            if not await (await connection.execute(
                    "SELECT 1 FROM consumers WHERE organization_id=%s AND id=%s", (org, target))).fetchone():
                raise ApiError(404, "consumer_not_found", "Contato não encontrado.")
            row = await (await connection.execute(
                """UPDATE conversation_threads SET consumer_id=%s,updated_at=now() WHERE organization_id=%s AND id=%s
                   RETURNING consumer_id""", (target, org, thread))).fetchone()
        if not row:
            raise ApiError(404, "thread_not_found", "Conversa não encontrada.")
        return {"thread_id": thread_id, "consumer_id": body.consumer_id}


async def join_by_phone(connection, org, channel: str, identity: str, text: str) -> bool:
    """Someone wrote their phone in the Direct/Messenger and a contact with it exists: the conversation joins it."""
    phone = phone_in(text)
    if not phone:
        return False
    target = await (await connection.execute(
        """SELECT id FROM consumers WHERE organization_id=%s AND (attributes->>'phone'=%s OR attributes->'hunter'->>'phone'=%s)
           ORDER BY created_at LIMIT 1""", (org, phone, phone))).fetchone()
    thread = await (await connection.execute(
        "SELECT id,consumer_id FROM conversation_threads WHERE organization_id=%s AND channel=%s AND provider_thread_id=%s",
        (org, channel, identity))).fetchone()
    if not thread:
        return False
    if target is None:  # nobody with that number yet: the number is saved on this contact
        await connection.execute(
            """UPDATE consumers SET attributes=attributes || jsonb_build_object('phone',%s::text),updated_at=now()
               WHERE organization_id=%s AND id=%s AND coalesce(attributes->>'phone','')=''""", (phone, org, thread["consumer_id"]))
        return False
    if target["id"] == thread["consumer_id"]:
        return False
    await connection.execute("UPDATE conversation_threads SET consumer_id=%s,updated_at=now() WHERE organization_id=%s AND id=%s",
                             (target["id"], org, thread["id"]))
    return True


def create_meta_messaging_router(service: MetaMessaging) -> APIRouter:
    router = APIRouter(tags=["inbox"])

    @router.get("/v1/channels/meta/webhook")
    async def challenge(request: Request):
        query, token = request.query_params, webhook_settings()["verify_token"]
        if query.get("hub.mode") != "subscribe" or not token or not hmac.compare_digest(query.get("hub.verify_token", ""), token):
            raise ApiError(401, "webhook_invalid", "Verificação inválida.")
        return PlainTextResponse(query.get("hub.challenge", ""))

    @router.post("/v1/channels/meta/webhook")
    async def webhook(request: Request) -> dict[str, Any]:
        raw = await request.body()
        if not raw or len(raw) > 512_000:
            raise ApiError(413, "webhook_too_large", "Evento acima do limite.")
        return await service.receive(raw, request.headers.get("x-hub-signature-256", ""))

    @router.get("/v1/inbox/meta-channels")
    async def channels(context: Context) -> dict[str, Any]:
        return await service.status(context)

    @router.post("/v1/inbox/meta-channels/activate")
    async def activate(context: Context) -> dict[str, Any]:
        return await service.activate(context)

    @router.post("/v1/inbox/threads/{thread_id}/join")
    async def join(thread_id: str, body: JoinInput, context: Context) -> dict[str, Any]:
        return await service.join(context, thread_id, body)

    return router
