"""KIARA Marketing: automatic publishing on Instagram and Facebook.

The agency connects its own Meta access once (a permanent System User token from its Business Manager, the same model
as the official WhatsApp: Kiara holds no Meta app). Every Facebook Page and Instagram professional account the agency
manages for its clients shows up; each client is linked to its Page and Instagram account.

A delivery gets the files to post (uploaded straight from the browser to Supabase Storage, public link), the caption,
the date and time and where to post. At that time the worker (every minute, see kiara_automation tick) publishes it:
  - Instagram: photo, carousel (2-10), Reels (video) or Stories, through the Content Publishing API (container, wait
    while a video is processed, publish, read the permalink);
  - Facebook Page: text, photo, several photos or video.
When the client must approve (default), the post goes out only after the client approved it on the approval link; an
approval that arrives late publishes right away.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Callable, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .marketing_tiktok import TikTokCallbackInput, TikTokClient, TikTokConnection, TikTokError, TikTokSettingsInput, advance_tiktok
from .whatsapp_cloud import GraphError, graph as default_graph

PROVIDER = "meta_publishing"
# What the owner can do with the token, by the permissions marked when it was generated.
CAPABILITIES: dict[str, tuple[str, ...]] = {
    "publish": ("pages_manage_posts", "instagram_content_publish"),
    "insights": ("instagram_manage_insights", "pages_read_engagement"),
    "ads": ("ads_management", "ads_read", "pages_manage_ads"),
    "leads": ("leads_retrieval",),
    "messages": ("pages_messaging", "instagram_manage_messages"),
}


def capabilities(scopes: set[str] | None) -> dict[str, dict[str, Any]] | None:
    """Each capability with the permissions still missing; None when Meta did not tell (the token still works)."""
    if not scopes:
        return None
    return {name: {"ok": all(scope in scopes for scope in needed), "missing": [scope for scope in needed if scope not in scopes]}
            for name, needed in CAPABILITIES.items()}


def token_scopes(meta: "MetaClient", token: str) -> tuple[int, set[str]]:
    try:
        debug = meta.call("GET", "debug_token", params={"input_token": token})
        data = debug.get("data") or {}
        return int(data.get("expires_at") or 0), {str(scope) for scope in data.get("scopes") or []}
    except (PublishError, TypeError, ValueError, AttributeError):
        return 0, set()
GRAPH_VERSION = "v23.0"
WRITE_ROLES = {"owner", "admin", "operator"}
BUCKET = "marketing-media"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # Supabase free plan per-file limit
UPLOAD_TYPES = {"image/jpeg": ("jpg", "image"), "image/png": ("png", "image"), "video/mp4": ("mp4", "video"),
                "video/quicktime": ("mov", "video")}
VIDEO_WAIT_LIMIT = timedelta(minutes=30)
TARGETS = ("instagram", "facebook", "tiktok")
Graph = Callable[..., dict[str, Any]]


class PublishError(Exception):
    """A failure the agency can read and fix (wrong format, missing permission, account not linked)."""


def friendly_meta_error(error: GraphError) -> str:
    """Meta's message in words the agency can act on; the raw message only as a last resort (it is already sanitized)."""
    code = error.code
    text = str(error)
    if code in (190, 102) or "expired" in text.lower() or "session" in text.lower() and "invalid" in text.lower():
        return "O acesso à Meta expirou ou foi removido. Conecte de novo em Marketing → Integrações."
    if code in (10, 200, 3, 299) or "permission" in text.lower():
        return ("A Meta recusou por falta de permissão. Confira se o token tem pages_manage_posts, instagram_content_publish "
                "e se a Página/Instagram do cliente está atribuída ao usuário do sistema.")
    if code == 9004 or "media" in text.lower() and "download" in text.lower():
        return "A Meta não conseguiu baixar o arquivo. Envie de novo pela Kiara (o link precisa ser público)."
    if code == 36003 or "aspect ratio" in text.lower():
        return "A proporção da imagem não é aceita no Instagram (use entre 4:5 vertical e 1,91:1 horizontal)."
    if code == 4 or code == 32 or "limit" in text.lower():
        return "A Meta limitou as publicações dessa conta por agora. A Kiara tenta de novo mais tarde."
    return f"A Meta respondeu: {text}"[:400]


class MetaClient:
    """Graph calls with the agency's token; every call carries appsecret_proof when the agency gave the app secret."""

    def __init__(self, token: str, app_secret: str = "", *, graph: Graph = default_graph, version: str = GRAPH_VERSION):
        self.token, self.app_secret, self.graph, self.version = token, app_secret, graph, version
        self._page_tokens: dict[str, str] = {}

    def call(self, method: str, path: str, *, token: str | None = None, params: dict | None = None,
             body: dict | None = None) -> dict[str, Any]:
        use = token or self.token
        query = dict(params or {})
        if self.app_secret:
            query["appsecret_proof"] = hmac.new(self.app_secret.encode(), use.encode(), hashlib.sha256).hexdigest()
        try:
            return self.graph(method, path, version=self.version, token=use, params=query or None, body=body, timeout=25)
        except GraphError as error:
            raise PublishError(friendly_meta_error(error)) from None

    def page_token(self, page_id: str) -> str:
        if page_id not in self._page_tokens:
            token = str(self.call("GET", page_id, params={"fields": "access_token"}).get("access_token") or "")
            if not token:
                raise PublishError("A Página do Facebook desse cliente não está liberada para o usuário do sistema da agência.")
            self._page_tokens[page_id] = token
        return self._page_tokens[page_id]

    def accounts(self) -> list[dict[str, Any]]:
        """Pages the token reaches, each with its linked Instagram professional account (if any)."""
        pages: list[dict[str, Any]] = []
        after = ""
        for _ in range(10):
            params = {"fields": "id,name,instagram_business_account{id,username,profile_picture_url}", "limit": "100"}
            if after:
                params["after"] = after
            payload = self.call("GET", "me/accounts", params=params)
            for page in payload.get("data") or []:
                if not isinstance(page, dict) or not str(page.get("id", "")).isdigit():
                    continue
                ig = page.get("instagram_business_account") if isinstance(page.get("instagram_business_account"), dict) else {}
                pages.append({"page_id": str(page["id"]), "page_name": str(page.get("name") or "")[:200],
                              "ig_user_id": str(ig.get("id") or "") if str(ig.get("id") or "").isdigit() else "",
                              "ig_username": str(ig.get("username") or "")[:100],
                              "ig_picture": str(ig.get("profile_picture_url") or "")[:1000]})
            after = str(((payload.get("paging") or {}).get("cursors") or {}).get("after") or "")
            if not after or not (payload.get("paging") or {}).get("next"):
                break
        return pages


def _media_kind(item: dict[str, Any]) -> str:
    return "video" if item.get("type") == "video" else "image"


def advance_instagram(meta: MetaClient, ig_user_id: str, kind: str, media: list[dict[str, Any]], caption: str,
                      state: dict[str, Any]) -> dict[str, Any]:
    """One step of an Instagram post. Returns the new state: {"state": "waiting"|"done", ...}. Raises PublishError."""
    if state.get("state") == "done":
        return state
    if not ig_user_id:
        raise PublishError("Esse cliente ainda não tem uma conta do Instagram ligada (Marketing → Clientes → Redes).")
    if not media:
        raise PublishError("O Instagram precisa de pelo menos uma foto ou vídeo.")
    container = state.get("container")
    if not container:
        if kind == "stories":
            item = media[0]
            body = {"media_type": "STORIES", ("video_url" if _media_kind(item) == "video" else "image_url"): item["url"]}
        elif len(media) == 1 and _media_kind(media[0]) == "video":
            body = {"media_type": "REELS", "video_url": media[0]["url"], "caption": caption, "share_to_feed": True}
        elif len(media) == 1:
            body = {"image_url": media[0]["url"], "caption": caption}
        else:
            children = []
            for item in media[:10]:
                child = ({"media_type": "VIDEO", "video_url": item["url"], "is_carousel_item": True} if _media_kind(item) == "video"
                         else {"image_url": item["url"], "is_carousel_item": True})
                children.append(str(meta.call("POST", f"{ig_user_id}/media", body=child).get("id") or ""))
            if not all(children):
                raise PublishError("A Meta não criou uma das peças do carrossel.")
            state["children"] = children
            body = {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption}
        container = str(meta.call("POST", f"{ig_user_id}/media", body=body).get("id") or "")
        if not container:
            raise PublishError("A Meta não criou a publicação no Instagram.")
        state.update(container=container, started=datetime.now(UTC).isoformat())
    # Videos (and carousels with video) are processed by Meta first; images are ready at once.
    if any(_media_kind(item) == "video" for item in media):
        status = str(meta.call("GET", container, params={"fields": "status_code"}).get("status_code") or "")
        if status == "ERROR":
            raise PublishError("O Instagram não aceitou o vídeo (use MP4 H.264, até 15 min, de preferência 9:16).")
        if status != "FINISHED":
            started = datetime.fromisoformat(state.get("started") or datetime.now(UTC).isoformat())
            if datetime.now(UTC) - started > VIDEO_WAIT_LIMIT:
                raise PublishError("O Instagram demorou demais para processar o vídeo. Tente publicar de novo.")
            return {**state, "state": "waiting"}
    media_id = str(meta.call("POST", f"{ig_user_id}/media_publish", body={"creation_id": container}).get("id") or "")
    if not media_id:
        raise PublishError("A Meta não confirmou a publicação no Instagram.")
    permalink = ""
    try:
        permalink = str(meta.call("GET", media_id, params={"fields": "permalink"}).get("permalink") or "")
    except PublishError:
        permalink = ""
    return {**state, "state": "done", "id": media_id, "permalink": permalink[:500]}


def advance_facebook(meta: MetaClient, page_id: str, media: list[dict[str, Any]], caption: str,
                     state: dict[str, Any]) -> dict[str, Any]:
    if state.get("state") == "done":
        return state
    if not page_id:
        raise PublishError("Esse cliente ainda não tem uma Página do Facebook ligada (Marketing → Clientes → Redes).")
    token = meta.page_token(page_id)
    videos = [item for item in media if _media_kind(item) == "video"]
    images = [item for item in media if _media_kind(item) == "image"]
    if videos:
        result = meta.call("POST", f"{page_id}/videos", token=token, body={"file_url": videos[0]["url"], "description": caption})
        post_id = str(result.get("id") or "")
        link = f"https://www.facebook.com/{post_id}" if post_id else ""
        return {**state, "state": "done", "id": post_id, "permalink": link}
    if len(images) == 1:
        result = meta.call("POST", f"{page_id}/photos", token=token, body={"url": images[0]["url"], "message": caption})
        post_id = str(result.get("post_id") or result.get("id") or "")
    elif images:
        photo_ids = [str(meta.call("POST", f"{page_id}/photos", token=token,
                                   body={"url": item["url"], "published": False}).get("id") or "") for item in images[:10]]
        if not all(photo_ids):
            raise PublishError("O Facebook não aceitou uma das fotos.")
        result = meta.call("POST", f"{page_id}/feed", token=token,
                           body={"message": caption, "attached_media": [{"media_fbid": item} for item in photo_ids]})
        post_id = str(result.get("id") or "")
    else:
        if not caption.strip():
            raise PublishError("Escreva a legenda ou anexe uma foto para publicar no Facebook.")
        post_id = str(meta.call("POST", f"{page_id}/feed", token=token, body={"message": caption}).get("id") or "")
    if not post_id:
        raise PublishError("O Facebook não confirmou a publicação.")
    permalink = ""
    try:
        permalink = str(meta.call("GET", post_id, token=token, params={"fields": "permalink_url"}).get("permalink_url") or "")
    except PublishError:
        permalink = ""
    return {**state, "state": "done", "id": post_id, "permalink": permalink[:500]}


LABELS = {"instagram": "Instagram", "facebook": "Facebook", "tiktok": "TikTok"}


def advance_post(meta: MetaClient | None, item: dict[str, Any], client: dict[str, Any],
                 tiktok: tuple[TikTokClient, dict[str, str]] | None = None) -> tuple[str, dict[str, Any], str]:
    """Advance every target of one delivery. Returns (publish_status, publish_result, error)."""
    result = dict(item.get("publish_result") or {})
    errors: list[str] = []
    waiting = False
    caption = item.get("caption") or ""
    media = [entry for entry in (item.get("media") or []) if isinstance(entry, dict) and entry.get("url")]
    for target in item.get("publish_targets") or []:
        state = dict(result.get(target) or {})
        if state.get("state") == "done":
            continue
        try:
            if target == "instagram" and meta is not None:
                state = advance_instagram(meta, client.get("ig_user_id") or "", item.get("kind") or "post", media, caption, state)
            elif target == "facebook" and meta is not None:
                state = advance_facebook(meta, client.get("fb_page_id") or "", media, caption, state)
            elif target == "tiktok" and tiktok is not None:
                state = advance_tiktok(tiktok[0], media, caption, tiktok[1], state)
            else:
                continue
        except (PublishError, TikTokError) as error:
            state = {**state, "state": "error", "error": str(error)}
            errors.append(f"{LABELS.get(target, target)}: {error}")
        result[target] = state
        waiting = waiting or state.get("state") == "waiting"
    if waiting:
        return "publishing", result, ""
    if errors:
        return "failed", result, " · ".join(errors)[:1000]
    return "published", result, ""


# ------------------------------------------------------------------ Storage (direct browser upload)

def _storage_settings() -> tuple[str, str]:
    base = (os.getenv("SUPABASE_URL") or os.getenv("NEXT_PUBLIC_SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SECRET_KEY") or "").strip()
    return base, key


def _storage_call(method: str, path: str, body: dict | None = None) -> tuple[int, dict[str, Any]]:
    base, key = _storage_settings()
    if not base.startswith("https://") or not key:
        raise ApiError(503, "storage_unavailable", "O envio de arquivos não está configurado no servidor.")
    request = urllib.request.Request(f"{base}/storage/v1/{path.lstrip('/')}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {key}", "apikey": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read(200_000) or b"{}")
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read(20_000) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return error.code, {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise ApiError(503, "storage_unavailable", "O armazenamento de arquivos não respondeu. Tente de novo.") from None


_bucket_ready = False


def signed_upload(organization_id: str, client_id: UUID, content_type: str, size: int) -> dict[str, str]:
    """A one-time upload URL in the public marketing bucket; the path is unguessable (workspace/client/random)."""
    if content_type not in UPLOAD_TYPES:
        raise ApiError(422, "unsupported_media", "Envie foto JPG/PNG ou vídeo MP4.")
    if size > MAX_UPLOAD_BYTES:
        raise ApiError(422, "media_too_large", "O arquivo passa de 50 MB. Comprima o vídeo e tente de novo.")
    _ensure_bucket()
    extension, kind = UPLOAD_TYPES[content_type]
    path = f"{_uuid('organization', organization_id)}/{client_id}/{uuid4().hex}.{extension}"
    status, payload = _storage_call("POST", f"object/upload/sign/{BUCKET}/{path}", {})
    signed = str(payload.get("url") or payload.get("signedURL") or "")
    if status not in (200, 201) or not signed:
        raise ApiError(503, "storage_unavailable", "Não foi possível preparar o envio do arquivo. Tente de novo.")
    base, _ = _storage_settings()
    return {"upload_url": f"{base}/storage/v1{signed if signed.startswith('/') else '/' + signed}",
            "public_url": f"{base}/storage/v1/object/public/{BUCKET}/{path}", "type": kind, "path": path}


def _ensure_bucket() -> None:
    global _bucket_ready
    if not _bucket_ready:
        status, _ = _storage_call("POST", "bucket", {"id": BUCKET, "name": BUCKET, "public": True,
                                                    "file_size_limit": MAX_UPLOAD_BYTES, "allowed_mime_types": sorted(UPLOAD_TYPES)})
        _bucket_ready = status in (200, 201, 400, 409)  # 400/409: it already exists


def upload_bytes(organization_id: str, client_id: UUID, data: bytes, content_type: str = "image/jpeg") -> dict[str, str]:
    """Server-side upload (art the autopilot generated) to the same public bucket; returns the public link."""
    if content_type not in UPLOAD_TYPES or not data or len(data) > MAX_UPLOAD_BYTES:
        raise ApiError(422, "unsupported_media", "Arquivo inválido.")
    base, key = _storage_settings()
    if not base.startswith("https://") or not key:
        raise ApiError(503, "storage_unavailable", "O envio de arquivos não está configurado no servidor.")
    _ensure_bucket()
    extension, kind = UPLOAD_TYPES[content_type]
    path = f"{_uuid('organization', organization_id)}/{client_id}/{uuid4().hex}.{extension}"
    request = urllib.request.Request(f"{base}/storage/v1/object/{BUCKET}/{path}", method="POST", data=data,
                                     headers={"Authorization": f"Bearer {key}", "apikey": key, "Content-Type": content_type})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            ok = response.status in (200, 201)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        ok = False
    if not ok:
        raise ApiError(503, "storage_unavailable", "Não foi possível guardar o arquivo agora.")
    return {"url": f"{base}/storage/v1/object/public/{BUCKET}/{path}", "type": kind, "path": path}


# ------------------------------------------------------------------ service

class MetaConnectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_token: str = Field(min_length=20, max_length=2000, pattern=r"^[A-Za-z0-9_\-.|]+$")
    app_secret: str = Field(default="", max_length=64, pattern=r"^[a-f0-9]{0,64}$")


class MetaOAuthInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=10, max_length=2000, pattern=r"^[A-Za-z0-9_\-.#|]+$")


def oauth_settings() -> dict[str, str] | None:
    """Kiara's own Meta app with a Facebook Login for Business configuration for Pages, Instagram and ads."""
    from .whatsapp_cloud import platform_settings

    settings = platform_settings()
    config_id = os.getenv("META_SOCIAL_CONFIG_ID", "").strip()
    if not (settings["app_id"].isdigit() and config_id.isdigit() and re.fullmatch(r"[a-fA-F0-9]{32}", settings["app_secret"])):
        return None
    return {**settings, "config_id": config_id}


def oauth_public() -> dict[str, str] | None:
    settings = oauth_settings()
    return {"app_id": settings["app_id"], "config_id": settings["config_id"], "graph_version": settings["graph_version"]} if settings else None


class ClientChannelsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fb_page_id: str = Field(default="", pattern=r"^[0-9]{0,30}$")
    ig_user_id: str = Field(default="", pattern=r"^[0-9]{0,30}$")
    require_approval: bool = True


class UploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    content_type: str = Field(max_length=40)
    size: int = Field(ge=1, le=MAX_UPLOAD_BYTES * 2)


class PublishingService:
    def __init__(self, postgres: PostgresRepository, integrations, *, graph: Graph = default_graph,
                 now: Callable[[], datetime] | None = None, push=None, tiktok: TikTokConnection | None = None) -> None:
        self._postgres, self._integrations, self._graph = postgres, integrations, graph
        self.tiktok = tiktok or TikTokConnection(integrations, now=now)
        self._push = push  # web_push.PushService: warns the agency's phones (ready to post, failed)
        self._now = now or (lambda: datetime.now(UTC))

    async def _credentials(self, organization_id: str) -> dict[str, str] | None:
        if self._integrations is None:
            return None
        return await self._integrations.credentials_for(organization_id, PROVIDER)

    def _client(self, credentials: dict[str, str]) -> MetaClient:
        return MetaClient(credentials["access_token"], credentials.get("app_secret", ""), graph=self._graph)

    async def status(self, organization_id: str) -> dict[str, Any]:
        credentials = await self._credentials(organization_id)
        if not credentials:
            return {"connected": False, "accounts": [], "vault": self._integrations is not None, "oauth": oauth_public()}
        meta = self._client(credentials)
        try:
            accounts = await asyncio.to_thread(meta.accounts)
            problem = ""
        except PublishError as error:
            accounts, problem = [], str(error)
        _expires, scopes = await asyncio.to_thread(token_scopes, meta, credentials["access_token"]) if not problem else (0, set())
        return {"connected": True, "name": credentials.get("name", ""), "connected_at": credentials.get("connected_at", ""),
                "accounts": accounts, "problem": problem, "vault": True, "capabilities": capabilities(scopes), "oauth": oauth_public()}

    async def connect_oauth(self, organization_id: str, body: MetaOAuthInput) -> dict[str, Any]:
        """One click: Meta's window hands back a code; Kiara's own app turns it into the company's permanent token."""
        settings = oauth_settings()
        if not settings:
            raise ApiError(503, "meta_oauth_unavailable", "A conexão em um clique com a Meta ainda não está disponível. Use o passo a passo.")
        try:
            exchanged = await asyncio.to_thread(self._graph, "GET", "oauth/access_token", version=settings["graph_version"],
                                                params={"client_id": settings["app_id"], "client_secret": settings["app_secret"],
                                                        "code": body.code})
        except GraphError:
            raise ApiError(422, "meta_code_invalid", "A Meta não confirmou a conexão. Clique em Conectar de novo.") from None
        token = exchanged.get("access_token") if isinstance(exchanged, dict) else None
        if not isinstance(token, str) or len(token) < 20:
            raise ApiError(422, "meta_code_invalid", "A Meta não confirmou a conexão. Clique em Conectar de novo.")
        return await self.connect(organization_id, MetaConnectInput(access_token=token, app_secret=settings["app_secret"].lower()))

    async def connect(self, organization_id: str, body: MetaConnectInput) -> dict[str, Any]:
        if self._integrations is None:
            raise ApiError(503, "integrations_not_configured", "O cofre de credenciais não está configurado no servidor.")
        meta = MetaClient(body.access_token, body.app_secret, graph=self._graph)
        try:
            me = await asyncio.to_thread(meta.call, "GET", "me", params={"fields": "id,name"})
            accounts = await asyncio.to_thread(meta.accounts)
        except PublishError as error:
            raise ApiError(422, "meta_invalid", str(error)) from None
        # A temporary token stops working in hours; only a permanent System User token keeps posting.
        expires, scopes = await asyncio.to_thread(token_scopes, meta, body.access_token)
        if expires and expires < self._now().timestamp() + 30 * 86400:
            raise ApiError(422, "meta_temporary_token",
                           "Esse token é temporário e vai parar de funcionar. Gere um token permanente de Usuário do sistema.")
        missing = [scope for scope in ("pages_manage_posts", "instagram_content_publish") if scopes and scope not in scopes]
        if missing:
            raise ApiError(422, "meta_missing_permission",
                           f"Faltou marcar a permissão {', '.join(missing)} ao gerar o token. Gere de novo com ela.")
        if not accounts:
            raise ApiError(422, "meta_no_pages", "Esse token não enxerga nenhuma Página. Atribua as Páginas dos clientes ao usuário do sistema.")
        credentials = {"access_token": body.access_token, "connected_at": self._now().isoformat(),
                       "name": str(me.get("name") or "")[:120], "user_id": str(me.get("id") or "")[:40]}
        if body.app_secret:
            credentials["app_secret"] = body.app_secret
        await self._integrations.save(organization_id, PROVIDER, credentials)
        return {"connected": True, "name": credentials["name"], "connected_at": credentials["connected_at"],
                "accounts": accounts, "problem": "", "vault": True, "capabilities": capabilities(scopes)}

    async def disconnect(self, organization_id: str) -> None:
        if self._integrations is not None:
            await self._integrations.disconnect(organization_id, PROVIDER)

    async def link_client(self, organization_id: str, client_id: UUID, body: ClientChannelsInput) -> dict[str, Any]:
        page_name = ig_username = ""
        if body.fb_page_id or body.ig_user_id:
            credentials = await self._credentials(organization_id)
            if not credentials:
                raise ApiError(422, "meta_not_connected", "Conecte a Meta da agência primeiro (Marketing → Integrações).")
            try:
                accounts = await asyncio.to_thread(self._client(credentials).accounts)
            except PublishError as error:
                raise ApiError(422, "meta_invalid", str(error)) from None
            page = next((item for item in accounts if item["page_id"] == body.fb_page_id), None) if body.fb_page_id else None
            insta = next((item for item in accounts if item["ig_user_id"] == body.ig_user_id), None) if body.ig_user_id else None
            if body.fb_page_id and not page or body.ig_user_id and not insta:
                raise ApiError(422, "meta_account_not_found", "Essa conta não está entre as que a agência conectou.")
            page_name = page["page_name"] if page else ""
            ig_username = insta["ig_username"] if insta else ""
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """UPDATE marketing_clients SET fb_page_id=%s,fb_page_name=%s,ig_user_id=%s,ig_username=%s,require_approval=%s,
                   updated_at=now() WHERE organization_id=%s AND id=%s RETURNING id""",
                (body.fb_page_id, page_name, body.ig_user_id, ig_username, body.require_approval, org, client_id))).fetchone()
            if row and (body.fb_page_id or body.ig_user_id):  # start measuring the posts right away
                from .marketing_insights import queue_insights
                await queue_insights(connection, org, client_id, self._now())
        if not row:
            raise ApiError(404, "client_not_found", "Cliente não encontrado.")
        return {"fb_page_id": body.fb_page_id, "fb_page_name": page_name, "ig_user_id": body.ig_user_id,
                "ig_username": ig_username, "require_approval": body.require_approval}

    # ---------------------------------------------------------- worker

    async def _claim(self, worker: str) -> list[dict[str, Any]]:
        async with await self._postgres._connect() as connection, connection.transaction():
            return await (await connection.execute(
                """WITH due AS (SELECT organization_id,kind,ref_id FROM marketing_jobs
                     WHERE kind='publish' AND due_at<=now() AND (lease_owner IS NULL OR lease_expires_at<now())
                     ORDER BY due_at FOR UPDATE SKIP LOCKED LIMIT 10)
                   UPDATE marketing_jobs j SET lease_owner=%s,lease_expires_at=now()+interval '4 minutes',attempts=j.attempts+1
                   FROM due WHERE j.organization_id=due.organization_id AND j.kind=due.kind AND j.ref_id=due.ref_id
                   RETURNING j.organization_id,j.ref_id,j.attempts""", (worker[:200],))).fetchall()

    async def tick(self, worker: str = "marketing", budget_seconds: float = 40) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + budget_seconds
        done = 0
        for job in await self._claim(worker):
            if asyncio.get_running_loop().time() > deadline:
                break
            try:
                await self.run_one(str(job["organization_id"]), job["ref_id"])
                done += 1
            except Exception:  # noqa: BLE001 - one workspace's failure must not stop the others
                async with await self._postgres._connect() as connection:
                    await connection.execute(
                        """UPDATE marketing_jobs SET lease_owner=NULL,due_at=now()+interval '5 minutes'
                           WHERE organization_id=%s AND kind='publish' AND ref_id=%s""", (job["organization_id"], job["ref_id"]))
        return {"published_steps": done}

    async def run_one(self, organization_id: str, deliverable_id: UUID, *, force: bool = False) -> dict[str, Any]:
        """Advance one scheduled delivery: wait for approval, publish, or record the failure.
        `force` ("Publicar agora" by the agency) skips the wait for the client's approval."""
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            item = await (await connection.execute(
                """SELECT d.*, c.fb_page_id, c.ig_user_id, c.require_approval, c.name AS client_name FROM marketing_deliverables d
                   JOIN marketing_clients c ON c.organization_id=d.organization_id AND c.id=d.client_id
                   WHERE d.organization_id=%s AND d.id=%s""", (org, deliverable_id))).fetchone()
        if not item or item["publish_status"] not in ("scheduled", "publishing", "waiting_approval", "ready"):
            await self._drop_job(org, deliverable_id)
            return {"status": "skipped"}
        if (not force and item["require_approval"] and item["status"] not in ("approved", "published")
                and item["publish_status"] != "publishing"):
            await self._set(organization_id, deliverable_id, "waiting_approval", item["publish_result"] or {}, "")
            await self._drop_job(org, deliverable_id)  # the client's approval puts it back in the queue
            return {"status": "waiting_approval"}
        targets = list(item["publish_targets"] or [])
        credentials = await self._credentials(organization_id) if {"instagram", "facebook"} & set(targets) else None
        try:
            tiktok_credentials = await self.tiktok.fresh(organization_id) if "tiktok" in targets else None
        except TikTokError:
            tiktok_credentials = None
        linked = {"instagram": bool(credentials and item["ig_user_id"]), "facebook": bool(credentials and item["fb_page_id"]),
                  "tiktok": bool(tiktok_credentials and tiktok_credentials.get("privacy"))}
        if not all(linked.get(target) for target in targets):
            # No Meta API for this client: the post is ready for someone to post from the phone in one tap.
            await self._set(organization_id, deliverable_id, "ready", item["publish_result"] or {}, "")
            await self._drop_job(org, deliverable_id)
            if item["publish_status"] != "ready":
                await self._warn(organization_id, item, "Post pronto para postar",
                                 f"{item.get('client_name') or 'Cliente'}: {item['title']}. Toque para postar agora.")
            return {"status": "ready"}
        tiktok = (TikTokClient(tiktok_credentials["access_token"]), tiktok_credentials) if tiktok_credentials else None
        meta = self._client(credentials) if credentials else None
        status, result, error = await asyncio.to_thread(advance_post, meta, dict(item), dict(item), tiktok)
        await self._set(organization_id, deliverable_id, status, result, error)
        if status == "published" and meta is not None:
            from .marketing_insights import queue_insights  # its first numbers a few hours after it goes out

            async with self._postgres._transaction(organization_id) as connection:
                await queue_insights(connection, org, item["client_id"], datetime.now(UTC) + timedelta(hours=3))
        if status == "failed":
            await self._warn(organization_id, item, "A publicação falhou",
                             f"{item.get('client_name') or 'Cliente'}: {item['title']}. Dá para postar pelo celular em um toque.")
        if status == "publishing":
            async with await self._postgres._connect() as connection:
                await connection.execute(
                    """UPDATE marketing_jobs SET lease_owner=NULL,due_at=now()+interval '1 minute'
                       WHERE organization_id=%s AND kind='publish' AND ref_id=%s""", (org, deliverable_id))
        else:
            await self._drop_job(org, deliverable_id)
        return {"status": status, "error": error}

    async def _warn(self, organization_id: str, item: dict[str, Any], title: str, body: str) -> None:
        if self._push is not None:
            await self._push.notify(organization_id, title, body, "/app/marketing", tag=f"post-{item['id']}")

    async def _set(self, organization_id: str, deliverable_id: UUID, status: str, result: dict, error: str) -> None:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute(
                """UPDATE marketing_deliverables SET publish_status=%s,publish_result=%s::jsonb,publish_error=%s,
                     published_at=CASE WHEN %s='published' THEN now() ELSE published_at END,
                     status=CASE WHEN %s='published' THEN 'published' ELSE status END, updated_at=now()
                   WHERE organization_id=%s AND id=%s""",
                (status, json.dumps(result), error, status, status, org, deliverable_id))

    async def _drop_job(self, org: UUID, deliverable_id: UUID) -> None:
        async with await self._postgres._connect() as connection:
            await connection.execute("DELETE FROM marketing_jobs WHERE organization_id=%s AND kind='publish' AND ref_id=%s",
                                     (org, deliverable_id))


async def queue_publish(connection, org: UUID, deliverable_id: UUID, due: datetime | None) -> None:
    """Inside the workspace transaction: put the delivery in (or take it out of) the cross-tenant publishing queue."""
    if due is None:
        await connection.execute("DELETE FROM marketing_jobs WHERE organization_id=%s AND kind='publish' AND ref_id=%s",
                                 (org, deliverable_id))
        return
    await connection.execute(
        """INSERT INTO marketing_jobs(organization_id,kind,ref_id,due_at) VALUES (%s,'publish',%s,%s)
           ON CONFLICT (organization_id,kind,ref_id) DO UPDATE SET due_at=excluded.due_at,lease_owner=NULL,lease_expires_at=NULL,attempts=0""",
        (org, deliverable_id, due))


def create_publishing_router(service: PublishingService | None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing", tags=["marketing"])

    def svc() -> PublishingService:
        if service is None:
            raise ApiError(503, "marketing_unavailable", "O KIARA Marketing está indisponível no momento.")
        return service

    def can_write(context: RequestContext) -> None:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "insufficient_role", "Acesso restrito a quem administra o marketing da empresa.")

    @router.get("/social")
    async def social(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        return await svc().status(context.organization_id)

    @router.post("/social/connect")
    async def connect(body: MetaConnectInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return await svc().connect(context.organization_id, body)

    @router.post("/social/connect-oauth")
    async def connect_oauth(body: MetaOAuthInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return await svc().connect_oauth(context.organization_id, body)

    @router.delete("/social/connect")
    async def disconnect(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        await svc().disconnect(context.organization_id)
        return {"connected": False, "accounts": []}

    @router.get("/tiktok")
    async def tiktok_status(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        return await svc().tiktok.status(context.organization_id)

    @router.post("/tiktok/authorize")
    async def tiktok_authorize(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return await svc().tiktok.authorize(context.organization_id)

    @router.post("/tiktok/callback")
    async def tiktok_callback(body: TikTokCallbackInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return await svc().tiktok.callback(context.organization_id, body)

    @router.put("/tiktok/settings")
    async def tiktok_settings(body: TikTokSettingsInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return await svc().tiktok.settings(context.organization_id, body)

    @router.delete("/tiktok")
    async def tiktok_disconnect(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        await svc().tiktok.disconnect(context.organization_id)
        return {"connected": False}

    @router.put("/clients/{client_id}/channels")
    async def channels(client_id: UUID, body: ClientChannelsInput, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return await svc().link_client(context.organization_id, client_id, body)

    @router.post("/media/upload-url")
    async def upload_url(body: UploadRequest, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        return await asyncio.to_thread(signed_upload, context.organization_id, body.client_id, body.content_type, body.size)

    @router.post("/deliverables/{deliverable_id}/publish-now")
    async def publish_now(deliverable_id: UUID, context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        can_write(context)
        service_ = svc()
        org = _uuid("organization", context.organization_id)
        async with service_._postgres._transaction(context.organization_id) as connection:
            row = await (await connection.execute(
                """UPDATE marketing_deliverables SET publish_status='scheduled',publish_at=now(),publish_error='',updated_at=now()
                   WHERE organization_id=%s AND id=%s AND cardinality(publish_targets)>0 AND publish_status<>'published'
                   RETURNING id""", (org, deliverable_id))).fetchone()
            if not row:
                raise ApiError(409, "nothing_to_publish", "Escolha onde publicar (Instagram, Facebook ou TikTok) antes, ou ela já foi publicada.")
            await queue_publish(connection, org, deliverable_id, datetime.now(UTC))
        return await service_.run_one(context.organization_id, deliverable_id, force=True)

    return router
