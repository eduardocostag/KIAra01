"""KIARA Marketing: which AI writes the agency's texts (captions, calendars, plans, reports).

By default it is Kiara's own free chain (chat.complete_conversation). An agency that wants Meta's model (Muse, through
the Meta Model API: https://api.meta.ai/v1, OpenAI-compatible, paid by the agency at dev.meta.ai) pastes its own key in
Marketing → Integrações; from then on every marketing text of that workspace is written by Muse, and Kiara's chain
takes over whenever Muse fails, so an expired key or an outage never stops the automations.
"""
from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Annotated, Any, Awaitable, Callable

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

PROVIDER = "meta_ai"
MUSE_BASE = "https://api.meta.ai/v1"
DEFAULT_MODEL = "muse-spark-1.1"
WRITE_ROLES = {"owner", "admin", "operator"}
Ask = Callable[[list[dict[str, str]]], Awaitable[str]]
Post = Callable[[str, str, dict[str, Any] | None, float], dict[str, Any]]


class MuseError(Exception):
    pass


def default_post(path: str, api_key: str, body: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
    """GET when body is None, otherwise POST JSON; raises MuseError with a message the agency can act on."""
    request = urllib.request.Request(f"{MUSE_BASE}/{path.lstrip('/')}", method="GET" if body is None else "POST",
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
                                              "User-Agent": "kiara-marketing/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(2_000_000) or b"{}")
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise MuseError("A chave da Meta AI foi recusada. Gere outra em dev.meta.ai e cole de novo.") from None
        if error.code == 402 or error.code == 429:
            raise MuseError("A conta da Meta AI está sem crédito ou no limite de uso.") from None
        if error.code == 404:
            raise MuseError("Esse modelo não existe na sua conta da Meta AI.") from None
        raise MuseError("A Meta AI não respondeu agora.") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        raise MuseError("A Meta AI não respondeu agora.") from None


def muse_complete(api_key: str, model: str, conversation: list[dict[str, str]], *, max_tokens: int = 6000,
                  post: Post = default_post, timeout: float = 90) -> str:
    data = post("chat/completions", api_key, {"model": model, "messages": conversation, "max_tokens": max_tokens}, timeout)
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise MuseError("A Meta AI respondeu num formato inesperado.") from None
    if isinstance(text, list):  # some OpenAI-compatible servers answer with content parts
        text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
    if not str(text or "").strip():
        raise MuseError("A Meta AI respondeu vazio.")
    return str(text)


async def kiara_ask(conversation: list[dict[str, str]]) -> str:
    from .chat import complete_conversation

    text, _model = await complete_conversation(conversation, max_tokens=6000)
    return text


class MuseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = Field(min_length=10, max_length=400, pattern=r"^[A-Za-z0-9_\-.:|]+$")
    model: str = Field(default=DEFAULT_MODEL, min_length=2, max_length=80, pattern=r"^[A-Za-z0-9_\-.:/]+$")


class MarketingBrain:
    """`for_org(id)` gives the ask function the marketing routers and the autopilot use for that workspace."""

    def __init__(self, integrations, *, fallback: Ask = kiara_ask, post: Post = default_post,
                 now: Callable[[], datetime] | None = None) -> None:
        self._integrations, self._fallback, self._post = integrations, fallback, post
        self._now = now or (lambda: datetime.now(UTC))

    async def _key(self, organization_id: str) -> dict[str, str] | None:
        if self._integrations is None:
            return None
        try:
            return await self._integrations.credentials_for(organization_id, PROVIDER)
        except Exception:  # noqa: BLE001 - the vault being unreachable must not stop the texts
            return None

    def for_org(self, organization_id: str) -> Ask:
        async def ask(conversation: list[dict[str, str]]) -> str:
            credentials = await self._key(organization_id)
            if credentials and credentials.get("api_key"):
                try:
                    return await asyncio.to_thread(muse_complete, credentials["api_key"], credentials.get("model") or DEFAULT_MODEL,
                                                   conversation, post=self._post)
                except MuseError:
                    pass  # Kiara's own chain writes it instead
            return await self._fallback(conversation)
        return ask

    async def status(self, organization_id: str) -> dict[str, Any]:
        credentials = await self._key(organization_id)
        return {"connected": bool(credentials and credentials.get("api_key")), "vault": self._integrations is not None,
                "model": (credentials or {}).get("model") or DEFAULT_MODEL,
                "connected_at": (credentials or {}).get("connected_at", "")}

    async def connect(self, organization_id: str, body: MuseInput) -> dict[str, Any]:
        if self._integrations is None:
            raise ApiError(503, "integrations_not_configured", "O cofre de credenciais não está configurado no servidor.")
        try:  # one tiny real call: proves the key, the credit and the model name at once
            await asyncio.to_thread(muse_complete, body.api_key, body.model,
                                    [{"role": "user", "content": "Responda só: ok"}], max_tokens=5, post=self._post, timeout=40)
        except MuseError as error:
            raise ApiError(422, "muse_invalid", str(error)) from None
        credentials = {"api_key": body.api_key, "model": body.model, "connected_at": self._now().isoformat()}
        await self._integrations.save(organization_id, PROVIDER, credentials)
        return {"connected": True, "vault": True, "model": body.model, "connected_at": credentials["connected_at"]}

    async def disconnect(self, organization_id: str) -> None:
        if self._integrations is not None:
            await self._integrations.disconnect(organization_id, PROVIDER)


def create_marketing_ai_router(brain: MarketingBrain | None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing/ai", tags=["marketing"])

    def get() -> MarketingBrain:
        if brain is None:
            raise ApiError(503, "marketing_unavailable", "O KIARA Marketing está indisponível no momento.")
        return brain

    def can_write(context: RequestContext) -> None:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "insufficient_role", "Acesso restrito a quem administra o marketing da empresa.")

    @router.get("")
    async def status(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        return await get().status(context.organization_id)

    @router.post("/connect")
    async def connect(body: MuseInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return await get().connect(context.organization_id, body)

    @router.delete("/connect")
    async def disconnect(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        await get().disconnect(context.organization_id)
        return {"connected": False, "vault": True, "model": DEFAULT_MODEL, "connected_at": ""}

    return router
