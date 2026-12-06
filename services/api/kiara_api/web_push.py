"""Phone notifications for the Kiara app (Web Push, free, no third party).

The browser gives us a subscription (an endpoint at Google/Apple/Mozilla plus two keys). We encrypt the message for
that phone (RFC 8291, aes128gcm) and sign the request with our VAPID key (RFC 8292). Works on Android and desktop
browsers, and on iPhone when Kiara is installed on the home screen (iOS 16.4+).

The VAPID private key is the KIARA_VAPID_PRIVATE_KEY env var (raw P-256 scalar, base64url); the public key the
browser needs is derived from it. Without it, notifications are simply off.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import struct
import time
from typing import Annotated, Any
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

log = logging.getLogger(__name__)
SUBJECT = "https://kiaraleads.com.br"
# Push services of Chrome/Android, Firefox, Safari/iPhone and Edge (the host itself or a subdomain of it).
PUSH_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "push.apple.com", "notify.windows.com")
Context = Annotated[RequestContext, Depends(authenticated_context)]


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hmac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def _point(public_key: ec.EllipticCurvePublicKey) -> bytes:
    return public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def vapid_key(raw: str | None = None) -> ec.EllipticCurvePrivateKey | None:
    raw = (raw if raw is not None else os.getenv("KIARA_VAPID_PRIVATE_KEY", "")).strip()
    if not raw:
        return None
    try:
        return ec.derive_private_key(int.from_bytes(unb64(raw), "big"), ec.SECP256R1())
    except (ValueError, TypeError):
        log.warning("KIARA_VAPID_PRIVATE_KEY is not a valid P-256 key; notifications are off")
        return None


def public_key_b64(key: ec.EllipticCurvePrivateKey) -> str:
    return b64(_point(key.public_key()))


def encrypt(payload: bytes, p256dh: str, auth: str, *, salt: bytes | None = None,
            sender: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """RFC 8291 message encryption (aes128gcm, one record)."""
    ua_public_bytes = unb64(p256dh)
    ua_public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public_bytes)
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    as_public = _point(sender.public_key())
    salt = salt or os.urandom(16)
    shared = sender.exchange(ec.ECDH(), ua_public)
    prk_key = _hmac(unb64(auth), shared)
    ikm = _hmac(prk_key, b"WebPush: info\x00" + ua_public_bytes + as_public + b"\x01")
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", 4096, len(as_public)) + as_public + body


def vapid_header(endpoint: str, key: ec.EllipticCurvePrivateKey, now: float | None = None) -> str:
    parts = urlsplit(endpoint)
    token = jwt.encode({"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": SUBJECT},
                       key, algorithm="ES256")
    return f"vapid t={token}, k={public_key_b64(key)}"


def allowed_endpoint(endpoint: str) -> bool:
    """Only real push services: the server must never be made to POST to any address a browser sends."""
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and parts.port in (None, 443) and any(host == item or host.endswith("." + item) for item in PUSH_HOSTS)


def send(subscription: dict[str, str], message: dict[str, Any], key: ec.EllipticCurvePrivateKey, *,
         client: httpx.Client | None = None) -> int:
    """POST one encrypted notification. Returns the push service's HTTP status (404/410: the phone said no / is gone)."""
    body = encrypt(json.dumps(message, ensure_ascii=False).encode(), subscription["p256dh"], subscription["auth"])
    headers = {"Authorization": vapid_header(subscription["endpoint"], key), "Content-Encoding": "aes128gcm",
               "Content-Type": "application/octet-stream", "TTL": "21600", "Urgency": "high"}
    owner = client or httpx.Client(timeout=10)
    try:
        return owner.post(subscription["endpoint"], content=body, headers=headers).status_code
    except httpx.HTTPError:
        return 0
    finally:
        if client is None:
            owner.close()


class SubscriptionInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    endpoint: str = Field(min_length=20, max_length=1000)
    p256dh: str = Field(min_length=40, max_length=200)
    auth: str = Field(min_length=10, max_length=100)


class UnsubscribeInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    endpoint: str = Field(min_length=20, max_length=1000)


class PushService:
    def __init__(self, postgres: PostgresRepository, key: ec.EllipticCurvePrivateKey | None = None) -> None:
        self._postgres = postgres
        self._key = key if key is not None else vapid_key()

    @property
    def enabled(self) -> bool:
        return self._key is not None

    def public_key(self) -> str:
        return public_key_b64(self._key) if self._key else ""

    async def subscribe(self, context: RequestContext, body: SubscriptionInput) -> None:
        if not self._key:
            raise ApiError(503, "push_unavailable", "Os avisos no celular ainda não estão ativos no servidor.")
        if not allowed_endpoint(body.endpoint):
            raise ApiError(422, "push_endpoint_invalid", "Este navegador não oferece avisos compatíveis.")
        org = _uuid("organization", context.organization_id)
        async with self._postgres._transaction(context.organization_id) as connection:
            await connection.execute(
                """INSERT INTO push_subscriptions(organization_id,endpoint,user_id,p256dh,auth) VALUES (%s,%s,%s,%s,%s)
                   ON CONFLICT (organization_id,endpoint) DO UPDATE SET user_id=excluded.user_id,p256dh=excluded.p256dh,
                   auth=excluded.auth,created_at=now()""",
                (org, body.endpoint, _uuid("user", context.user_id), body.p256dh, body.auth))

    async def unsubscribe(self, context: RequestContext, endpoint: str) -> None:
        org = _uuid("organization", context.organization_id)
        async with self._postgres._transaction(context.organization_id) as connection:
            await connection.execute("DELETE FROM push_subscriptions WHERE organization_id=%s AND endpoint=%s", (org, endpoint))

    async def notify(self, organization_id: str, title: str, body: str, url: str, tag: str = "") -> int:
        """Every phone of the workspace that said yes. Gone phones are forgotten. Never raises."""
        if not self._key:
            return 0
        try:
            org = _uuid("organization", organization_id)
            async with self._postgres._transaction(organization_id) as connection:
                rows = await (await connection.execute(
                    "SELECT endpoint,p256dh,auth FROM push_subscriptions WHERE organization_id=%s LIMIT 50", (org,))).fetchall()
            message = {"title": title[:120], "body": body[:300], "url": url, "tag": tag[:60]}

            def deliver() -> list[tuple[str, int]]:
                with httpx.Client(timeout=10) as client:
                    return [(row["endpoint"], send(dict(row), message, self._key, client=client)) for row in rows]

            results = await asyncio.to_thread(deliver) if rows else []
            gone = [endpoint for endpoint, status in results if status in (404, 410)]
            if gone:
                async with self._postgres._transaction(organization_id) as connection:
                    await connection.execute("DELETE FROM push_subscriptions WHERE organization_id=%s AND endpoint = ANY(%s)", (org, gone))
            return sum(1 for _endpoint, status in results if 200 <= status < 300)
        except Exception:  # noqa: BLE001 - a notification must never break the job that sent it
            log.exception("web push failed")
            return 0


def create_push_router(service: PushService | None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing/push", tags=["push"])

    @router.get("")
    async def key(context: Context) -> dict[str, Any]:
        return {"enabled": bool(service and service.enabled), "public_key": service.public_key() if service else ""}

    @router.post("/subscribe")
    async def subscribe(body: SubscriptionInput, context: Context) -> dict[str, Any]:
        if service is None:
            raise ApiError(503, "push_unavailable", "Os avisos no celular ainda não estão ativos no servidor.")
        await service.subscribe(context, body)
        return {"subscribed": True}

    @router.post("/unsubscribe")
    async def unsubscribe(body: UnsubscribeInput, context: Context) -> dict[str, Any]:
        if service is not None:
            await service.unsubscribe(context, body.endpoint)
        return {"subscribed": False}

    return router
