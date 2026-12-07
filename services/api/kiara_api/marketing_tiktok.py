"""KIARA Marketing: the company's own TikTok, connected once and posted to automatically (official Content Posting API).

Kiara has one TikTok developer app (TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET on the API). Each workspace connects its own
TikTok account through TikTok's login (Login Kit, scopes user.info.basic + video.publish); the access and refresh tokens
are kept encrypted in the integrations vault. At the scheduled time the publishing worker sends the video (Direct Post,
FILE_UPLOAD: the API downloads it from Storage and uploads it to TikTok), then checks the status every minute until TikTok
says it is published.

TikTok's rules followed here: the account owner chooses who can see the videos (no default), the music usage
confirmation is shown when connecting, and while Kiara's app is not audited by TikTok every post is private (SELF_ONLY):
TikTok refuses anything else and the error says so in plain words.
"""
from __future__ import annotations

import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .http.errors import ApiError

PROVIDER = "tiktok"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com"
SCOPES = "user.info.basic,video.publish"
DEFAULT_REDIRECT = "https://kiaraleads.com.br/app/marketing/integracoes/tiktok"
MAX_VIDEO_BYTES = 64 * 1024 * 1024  # one chunk; our Storage limit is 50 MB anyway
STATUS_WAIT_LIMIT = timedelta(minutes=30)
PRIVACY = ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY")
Http = Callable[[str, str, dict[str, str], bytes | None], tuple[int, Any]]


class TikTokError(Exception):
    """A failure the company can read and act on."""


def http(method: str, url: str, headers: dict[str, str], body: bytes | None) -> tuple[int, Any]:
    request = urllib.request.Request(url, method=method, data=body, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
            status = response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(), error.code
    except (urllib.error.URLError, TimeoutError, OSError):
        raise TikTokError("O TikTok não respondeu agora. A Kiara tenta de novo sozinha.") from None
    if not raw:
        return status, {}
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw


def app_settings() -> tuple[str, str, str]:
    key = (os.getenv("TIKTOK_CLIENT_KEY") or "").strip()
    secret = (os.getenv("TIKTOK_CLIENT_SECRET") or "").strip()
    redirect = (os.getenv("TIKTOK_REDIRECT_URI") or DEFAULT_REDIRECT).strip()
    return key, secret, redirect


def friendly_error(payload: Any) -> str:
    payload = payload if isinstance(payload, dict) else {}
    raw = payload.get("error")
    error = raw if isinstance(raw, dict) else {"code": raw or "", "message": payload.get("error_description") or ""}
    code = str(error.get("code") or "")
    if code in ("access_token_invalid", "invalid_grant", "scope_not_authorized", "token_not_authorized_for_specified_scope"):
        return "O acesso ao TikTok expirou ou foi removido. Conecte de novo em Marketing → Integrações."
    if code == "unaudited_client_can_only_post_to_private_accounts":
        return ("O app da Kiara no TikTok ainda está em análise pelo TikTok: por enquanto os vídeos só podem sair como "
                "\"Só eu\". Escolha \"Só eu\" em Marketing → Integrações → TikTok.")
    if code in ("spam_risk_too_many_posts", "spam_risk_user_banned_from_posting", "reached_active_user_cap"):
        return "O TikTok limitou as publicações desta conta por hoje. A Kiara tenta de novo mais tarde."
    if code == "privacy_level_option_mismatch":
        return "A opção de quem pode ver não está disponível nesta conta do TikTok. Escolha outra em Integrações."
    if code in ("rate_limit_exceeded",):
        return "O TikTok pediu para esperar um pouco. A Kiara tenta de novo sozinha."
    message = str(error.get("message") or "")[:200]
    return f"O TikTok recusou: {message}" if message else "O TikTok recusou o pedido."


class TikTokClient:
    def __init__(self, access_token: str, *, http_call: Http = http) -> None:
        self.token, self.http = access_token, http_call

    def call(self, path: str, body: dict[str, Any] | None = None, *, method: str = "POST") -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json; charset=UTF-8"}
        status, payload = self.http(method, f"{API}{path}", headers, json.dumps(body).encode() if body is not None else None)
        code = str(((payload or {}).get("error") or {}).get("code") or "") if isinstance(payload, dict) else ""
        if status >= 400 or (code and code != "ok"):
            raise TikTokError(friendly_error(payload))
        return (payload or {}).get("data") or {} if isinstance(payload, dict) else {}

    def user(self) -> dict[str, str]:
        data = self.call("/v2/user/info/?fields=open_id,display_name,avatar_url", method="GET")
        user = data.get("user") or {}
        return {"open_id": str(user.get("open_id") or "")[:100], "display_name": str(user.get("display_name") or "")[:120]}

    def creator(self) -> dict[str, Any]:
        return self.call("/v2/post/publish/creator_info/query/", {})


def exchange(code: str, *, http_call: Http = http) -> dict[str, Any]:
    """Authorization code → tokens (TikTok login return)."""
    key, secret, redirect = app_settings()
    form = urllib.parse.urlencode({"client_key": key, "client_secret": secret, "code": code, "grant_type": "authorization_code",
                                   "redirect_uri": redirect}).encode()
    status, payload = http_call("POST", f"{API}/v2/oauth/token/", {"Content-Type": "application/x-www-form-urlencoded"}, form)
    if status != 200 or not isinstance(payload, dict) or not payload.get("access_token"):
        raise TikTokError(friendly_error(payload) if isinstance(payload, dict) else "O TikTok não autorizou a conexão.")
    return payload


def refresh(credentials: dict[str, str], now: datetime, *, http_call: Http = http) -> dict[str, str] | None:
    """New access token when the current one ends within 10 minutes (TikTok's last 24 h). None when still valid."""
    try:
        expires = datetime.fromisoformat(credentials.get("expires_at") or "")
    except ValueError:
        expires = now
    if expires - now > timedelta(minutes=10):
        return None
    key, secret, _ = app_settings()
    form = urllib.parse.urlencode({"client_key": key, "client_secret": secret, "grant_type": "refresh_token",
                                   "refresh_token": credentials.get("refresh_token", "")}).encode()
    status, payload = http_call("POST", f"{API}/v2/oauth/token/", {"Content-Type": "application/x-www-form-urlencoded"}, form)
    if status != 200 or not isinstance(payload, dict) or not payload.get("access_token"):
        raise TikTokError("O acesso ao TikTok expirou. Conecte de novo em Marketing → Integrações.")
    return {**credentials, **token_fields(payload, now)}


def token_fields(payload: dict[str, Any], now: datetime) -> dict[str, str]:
    return {"access_token": str(payload["access_token"]), "refresh_token": str(payload.get("refresh_token") or ""),
            "expires_at": (now + timedelta(seconds=int(payload.get("expires_in") or 86400))).isoformat(),
            "scope": str(payload.get("scope") or "")[:200], "open_id": str(payload.get("open_id") or "")[:100]}


def advance_tiktok(client: TikTokClient, media: list[dict[str, Any]], caption: str, settings: dict[str, str],
                   state: dict[str, Any], *, http_call: Http = http) -> dict[str, Any]:
    """One step of a TikTok post: send the video, then follow TikTok's processing. Raises TikTokError."""
    if state.get("state") == "done":
        return state
    publish_id = state.get("publish_id")
    if not publish_id:
        videos = [item for item in media if item.get("type") == "video" and item.get("url")]
        if not videos:
            raise TikTokError("O TikTok precisa de um vídeo anexado.")
        privacy = settings.get("privacy", "")
        if privacy not in PRIVACY:
            raise TikTokError("Escolha quem pode ver os vídeos em Marketing → Integrações → TikTok.")
        creator = client.creator()
        options = creator.get("privacy_level_options") or []
        if options and privacy not in options:
            raise TikTokError("A opção de quem pode ver não está disponível nesta conta do TikTok. Escolha outra em Integrações.")
        status, data = http_call("GET", videos[0]["url"], {}, None)
        if status != 200 or not isinstance(data, (bytes, bytearray)) or not data:
            raise TikTokError("Não consegui baixar o vídeo do post para enviar ao TikTok.")
        if len(data) > MAX_VIDEO_BYTES:
            raise TikTokError("O vídeo passa de 64 MB. Envie uma versão menor.")
        size = len(data)
        body = {"post_info": {"title": caption[:2200], "privacy_level": privacy, "disable_comment": False, "disable_duet": False,
                              "disable_stitch": False, "video_cover_timestamp_ms": 1000,
                              "brand_organic_toggle": settings.get("own_brand") == "1", "brand_content_toggle": False},
                "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}}
        init = client.call("/v2/post/publish/video/init/", body)
        publish_id, upload_url = str(init.get("publish_id") or ""), str(init.get("upload_url") or "")
        if not publish_id or not upload_url.startswith("https://"):
            raise TikTokError("O TikTok não abriu o envio do vídeo.")
        status, _ = http_call("PUT", upload_url, {"Content-Type": "video/mp4", "Content-Length": str(size),
                                                  "Content-Range": f"bytes 0-{size - 1}/{size}"}, bytes(data))
        if status not in (200, 201, 206):
            raise TikTokError("O TikTok não recebeu o vídeo. A Kiara tenta de novo.")
        username = str(creator.get("creator_username") or "")[:100]
        state = {**state, "publish_id": publish_id, "username": username, "started": datetime.now(UTC).isoformat()}
    result = client.call("/v2/post/publish/status/fetch/", {"publish_id": publish_id})
    status = str(result.get("status") or "")
    if status == "FAILED":
        reason = str(result.get("fail_reason") or "")[:120]
        raise TikTokError(f"O TikTok não publicou o vídeo{f' ({reason})' if reason else ''}. Confira o formato (MP4, vertical, até 10 min).")
    if status != "PUBLISH_COMPLETE":
        started = datetime.fromisoformat(state.get("started") or datetime.now(UTC).isoformat())
        if datetime.now(UTC) - started > STATUS_WAIT_LIMIT:
            raise TikTokError("O TikTok demorou demais para processar o vídeo. Tente publicar de novo.")
        return {**state, "state": "waiting"}
    ids = result.get("publicaly_available_post_id") or result.get("publicly_available_post_id") or []
    post_id = str(ids[0]) if ids else ""
    username = state.get("username") or settings.get("username", "")
    link = f"https://www.tiktok.com/@{username}/video/{post_id}" if post_id and username else ""
    return {**state, "state": "done", "id": post_id, "permalink": link}


# ------------------------------------------------------------------ connection (used by PublishingService)

class TikTokSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    privacy: Literal["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"]
    own_brand: bool = False


class TikTokCallbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=4, max_length=1000)
    state: str = Field(min_length=10, max_length=100)


class TikTokConnection:
    def __init__(self, integrations, *, http_call: Http = http, now: Callable[[], datetime] | None = None) -> None:
        self._integrations, self._http = integrations, http_call
        self._now = now or (lambda: datetime.now(UTC))

    async def credentials(self, organization_id: str) -> dict[str, str] | None:
        if self._integrations is None:
            return None
        found = await self._integrations.credentials_for(organization_id, PROVIDER)
        return found if found and found.get("access_token") else None

    async def fresh(self, organization_id: str) -> dict[str, str] | None:
        """Credentials with a valid access token (refreshed and saved when needed)."""
        import asyncio

        credentials = await self.credentials(organization_id)
        if not credentials:
            return None
        renewed = await asyncio.to_thread(refresh, credentials, self._now(), http_call=self._http)
        if renewed:
            await self._integrations.save(organization_id, PROVIDER, renewed)
            return renewed
        return credentials

    async def status(self, organization_id: str) -> dict[str, Any]:
        key, _, _ = app_settings()
        credentials = await self.credentials(organization_id)
        if not credentials:
            return {"connected": False, "available": bool(key)}
        return {"connected": True, "available": bool(key), "name": credentials.get("display_name", ""),
                "connected_at": credentials.get("connected_at", ""), "privacy": credentials.get("privacy", ""),
                "own_brand": credentials.get("own_brand") == "1"}

    async def authorize(self, organization_id: str) -> dict[str, str]:
        key, secret, redirect = app_settings()
        if not key or not secret:
            raise ApiError(503, "tiktok_unavailable", "A conexão com o TikTok ainda não está disponível.")
        if self._integrations is None:
            raise ApiError(503, "integrations_not_configured", "O cofre de credenciais não está configurado no servidor.")
        state = secrets.token_urlsafe(24)
        current = await self._integrations.credentials_for(organization_id, PROVIDER) or {}
        await self._integrations.save(organization_id, PROVIDER, {**current, "oauth_state": state})
        query = urllib.parse.urlencode({"client_key": key, "scope": SCOPES, "response_type": "code", "redirect_uri": redirect,
                                        "state": state, "disable_auto_auth": "1"})
        return {"auth_url": f"{AUTH_URL}?{query}"}

    async def callback(self, organization_id: str, body: TikTokCallbackInput) -> dict[str, Any]:
        import asyncio

        current = (await self._integrations.credentials_for(organization_id, PROVIDER) or {}) if self._integrations else {}
        expected = current.get("oauth_state", "")
        if not expected or not secrets.compare_digest(expected, body.state):
            raise ApiError(422, "tiktok_state_mismatch", "Esse retorno do TikTok não é desta conexão. Clique em Conectar TikTok de novo.")
        try:
            payload = await asyncio.to_thread(exchange, body.code, http_call=self._http)
            if "video.publish" not in str(payload.get("scope") or ""):
                raise ApiError(422, "tiktok_missing_scope", "Faltou autorizar a publicação de vídeos. Conecte de novo e marque todas as permissões.")
            user = await asyncio.to_thread(TikTokClient(str(payload["access_token"]), http_call=self._http).user)
        except TikTokError as error:
            raise ApiError(422, "tiktok_oauth_failed", str(error)) from None
        saved = {key: value for key, value in current.items() if key in ("privacy", "own_brand")}
        saved.update(token_fields(payload, self._now()))
        saved.update({"display_name": user["display_name"], "connected_at": self._now().isoformat()})
        await self._integrations.save(organization_id, PROVIDER, {key: value for key, value in saved.items() if value})
        return await self.status(organization_id)

    async def settings(self, organization_id: str, body: TikTokSettingsInput) -> dict[str, Any]:
        current = await self.credentials(organization_id)
        if not current:
            raise ApiError(422, "tiktok_not_connected", "Conecte o TikTok primeiro.")
        await self._integrations.save(organization_id, PROVIDER, {**current, "privacy": body.privacy, "own_brand": "1" if body.own_brand else "0"})
        return await self.status(organization_id)

    async def disconnect(self, organization_id: str) -> None:
        if self._integrations is not None:
            await self._integrations.disconnect(organization_id, PROVIDER)
