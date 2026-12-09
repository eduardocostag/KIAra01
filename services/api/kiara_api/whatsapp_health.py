"""Watches each client's official WhatsApp connection, about once an hour.

"The server answers" is not "Kiara can answer on WhatsApp". Three things break silently at Meta:
- the token stops being accepted (revoked, password change, app removed): every reply fails;
- the webhook subscription falls off the account: customers write and nothing arrives;
- the number's quality drops (many blocks or reports): Meta limits, then stops, its messages.

Kiara re-subscribes the webhook by itself when it fell off. The other two need the client: they are warned once
per problem (notice in the app + phone push) and the WhatsApp screen shows what to do.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from typing import Any

from psycopg.types.json import Jsonb

from .adapters.postgres import _uuid
from .whatsapp_cloud import PROVIDER, GraphError, graph, platform_settings

logger = logging.getLogger(__name__)

CHECK_INTERVAL_MINUTES = 60
TOKEN_ERROR_CODES = {190, 102, 10, 200, 3}   # invalid/expired token, session, or permission removed
BAD_STATES = {"token", "quality", "webhook"}

MESSAGES = {
    "token": ("A conexão com o WhatsApp oficial parou",
              "A Meta não aceita mais o token da Kiara, então ela não consegue responder seus clientes. "
              "Gere um novo token permanente na sua conta da Meta e conecte de novo em KIARA WhatsApp."),
    "quality": ("A qualidade do seu número de WhatsApp caiu",
                "A Meta marcou o número com qualidade baixa (muita gente bloqueou ou denunciou). Se piorar, ela limita "
                "os envios. Mande menos mensagens para quem não pediu e confira o WhatsApp Manager."),
    "webhook": ("As mensagens do WhatsApp pararam de chegar na Kiara",
                "A Meta desligou o aviso de mensagens novas e a Kiara não conseguiu religar sozinha. "
                "Conecte o WhatsApp oficial de novo em KIARA WhatsApp."),
}


def _proof(credentials: dict[str, str]) -> dict[str, str]:
    """Own Meta apps may require appsecret_proof; Embedded Signup tokens belong to Kiara's app."""
    secret = credentials.get("app_secret", "")
    if not secret:
        return {}
    return {"appsecret_proof": hmac.new(secret.encode(), credentials["access_token"].encode(), hashlib.sha256).hexdigest()}


def callback_url(organization_id: str, credentials: dict[str, str]) -> str:
    base = platform_settings()["public_url"] or credentials.get("base_url", "")
    return f"{base.rstrip('/')}/v1/channels/whatsapp-cloud/{organization_id}/webhook" if base else ""


def diagnose(organization_id: str, credentials: dict[str, str], graph_call=graph) -> dict[str, Any]:
    """One look at the connection at Meta. Returns state, detail, quality and whether the webhook was restored."""
    version, token = platform_settings()["graph_version"], credentials["access_token"]
    proof = _proof(credentials)
    result: dict[str, Any] = {"state": "ok", "detail": "", "quality_rating": "", "resubscribed": False}
    try:
        info = graph_call("GET", credentials["phone_number_id"], version=version, token=token,
                          params={"fields": "quality_rating,display_phone_number", **proof}, timeout=12)
    except GraphError as error:
        if error.code in TOKEN_ERROR_CODES or error.status in (401, 403):
            return {**result, "state": "token", "detail": str(error)[:300]}
        return {**result, "state": "unreachable", "detail": str(error)[:300]}
    quality = str(info.get("quality_rating") or "").upper()[:20]
    result["quality_rating"] = quality
    try:
        subscribed = graph_call("GET", f"{credentials['waba_id']}/subscribed_apps", version=version, token=token,
                                params=proof or None, timeout=12)
        apps = subscribed.get("data") if isinstance(subscribed.get("data"), list) else []
    except GraphError as error:
        if error.code in TOKEN_ERROR_CODES:
            return {**result, "state": "token", "detail": str(error)[:300]}
        apps = None  # unknown: leave the subscription alone
    if apps == []:
        callback = callback_url(organization_id, credentials)
        body = {"override_callback_uri": callback, "verify_token": credentials.get("verify_token", "")} if callback and credentials.get("verify_token") else None
        try:
            try:
                graph_call("POST", f"{credentials['waba_id']}/subscribed_apps", version=version, token=token, body=body, timeout=12)
            except GraphError:
                if body is None:
                    raise
                graph_call("POST", f"{credentials['waba_id']}/subscribed_apps", version=version, token=token, timeout=12)
            result["resubscribed"] = True
        except GraphError as error:
            return {**result, "state": "webhook", "detail": str(error)[:300]}
    if quality == "RED":
        return {**result, "state": "quality", "detail": "Qualidade do número: baixa."}
    return result


def public_health(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """What the WhatsApp screen shows: only a problem the client can act on, in plain words."""
    if not row or row.get("state") not in BAD_STATES:
        return None
    title, text = MESSAGES[row["state"]]
    return {"state": row["state"], "title": title, "text": text,
            "checked_at": row["checked_at"].isoformat() if hasattr(row.get("checked_at"), "isoformat") else ""}


class WhatsAppHealthService:
    def __init__(self, postgres, integrations, *, graph_call=graph, push=None) -> None:
        self._postgres, self._integrations, self._graph, self._push = postgres, integrations, graph_call, push

    async def watch(self, organization_id: str) -> None:
        """A workspace just connected: checked on the next tick, with any earlier warning cleared."""
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute(
                """INSERT INTO whatsapp_health(organization_id) VALUES(%s) ON CONFLICT(organization_id) DO UPDATE
                   SET state='ok',detail='',notified_state=NULL,checked_at='-infinity',updated_at=now()""",
                (_uuid("organization", organization_id),))

    async def forget(self, organization_id: str) -> None:
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute("DELETE FROM whatsapp_health WHERE organization_id=%s", (_uuid("organization", organization_id),))

    async def health(self, organization_id: str) -> dict[str, Any] | None:
        try:
            async with self._postgres._transaction(organization_id) as connection:
                row = await (await connection.execute("SELECT state,checked_at FROM whatsapp_health WHERE organization_id=%s",
                                                      (_uuid("organization", organization_id),))).fetchone()
        except Exception:  # noqa: BLE001 - before migration 0055 the screen simply shows no warning
            return None
        return public_health(row)

    async def tick(self, budget: float = 10) -> dict[str, int]:
        """Worker: the workspaces whose last check is older than an hour, a few per minute."""
        totals = {"checked": 0, "problems": 0, "resubscribed": 0}
        if self._postgres is None or self._integrations is None:
            return totals
        try:
            async with await self._postgres._connect() as connection, connection.transaction():
                rows = await (await connection.execute(
                    """WITH due AS (SELECT organization_id FROM whatsapp_health
                         WHERE checked_at < now() - make_interval(mins => %s) ORDER BY checked_at FOR UPDATE SKIP LOCKED LIMIT 6)
                       UPDATE whatsapp_health h SET checked_at=now() FROM due WHERE h.organization_id=due.organization_id
                       RETURNING h.organization_id,h.state,h.notified_state""", (CHECK_INTERVAL_MINUTES,))).fetchall()
        except Exception:  # noqa: BLE001 - before migration 0055
            return totals
        deadline = time.monotonic() + budget
        for row in rows:
            if time.monotonic() > deadline:
                break
            try:
                outcome = await self.check(str(row["organization_id"]), row.get("notified_state"))
            except Exception:  # noqa: BLE001 - one workspace never stops the others
                logger.warning("whatsapp_health.check_failed", exc_info=True)
                continue
            totals["checked"] += 1
            totals["problems"] += int(outcome["state"] in BAD_STATES)
            totals["resubscribed"] += int(outcome["resubscribed"])
        return totals

    async def check(self, organization_id: str, notified_state: str | None = None) -> dict[str, Any]:
        credentials = await self._integrations.credentials_for(organization_id, PROVIDER)
        if not credentials or not credentials.get("access_token"):
            await self.forget(organization_id)
            return {"state": "ok", "resubscribed": False}
        outcome = await asyncio.to_thread(diagnose, organization_id, credentials, self._graph)
        state = outcome["state"]
        warn = state in BAD_STATES and state != notified_state
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute(
                """UPDATE whatsapp_health SET state=%s,detail=%s,quality_rating=%s,updated_at=now(),
                   notified_state=CASE WHEN %s THEN %s WHEN %s='ok' THEN NULL ELSE notified_state END
                   WHERE organization_id=%s""",
                (state, outcome["detail"][:300], outcome["quality_rating"], warn, state, state, org))
            if warn:
                title, text = MESSAGES[state]
                await connection.execute(
                    """INSERT INTO action_requests(organization_id,source,node_id,kind,title,payload,status)
                       VALUES(%s,'kiara',%s,'notice',%s,%s,'pending')""",
                    (org, f"wa:health:{state}", title, Jsonb({"text": text})))
        if warn and self._push is not None:
            try:
                title, text = MESSAGES[state]
                await self._push.notify(organization_id, title, text[:180], "/app/whatsapp", tag=f"wa-health-{state}")
            except Exception:  # noqa: BLE001 - the notice in the app is already saved
                pass
        return outcome
