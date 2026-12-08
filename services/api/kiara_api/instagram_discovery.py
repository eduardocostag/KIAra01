"""Instagram profiles read through Meta's official Business Discovery API.

The lead search finds candidate @handles in public indexes; this module confirms each one with the
subscriber's own connected Instagram (KIARA Marketing → Integrações): current bio, site, followers,
number of posts and when the profile last posted. Only professional accounts (business or creator)
answer, which is exactly who a business prospects. Nothing is posted or sent; no login is simulated.
"""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from .marketing_publishing import PROVIDER as META_PROVIDER
from .marketing_publishing import MetaClient, PublishError
from .whatsapp_cloud import graph as default_graph

logger = logging.getLogger(__name__)

HANDLE = re.compile(r"[A-Za-z0-9_.]{1,30}\Z")
FIELDS = "username,name,biography,website,followers_count,media_count,media.limit(3){timestamp}"
Lookup = Callable[[str], Awaitable[dict[str, Any] | None]]


def profile_facts(found: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """What a lead card needs from a Business Discovery answer."""
    now = now or datetime.now(UTC)
    posts = [item.get("timestamp") for item in ((found.get("media") or {}).get("data") or []) if isinstance(item, dict)]
    last_post = None
    for stamp in posts:
        try:
            moment = datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            continue
        last_post = max(last_post, moment) if last_post else moment
    facts: dict[str, Any] = {
        "display_name": str(found.get("name") or "")[:200],
        "profile_bio": str(found.get("biography") or "")[:1000],
        "followers_count": int(found.get("followers_count") or 0),
        "media_count": int(found.get("media_count") or 0),
    }
    website = str(found.get("website") or "").strip()
    if website.lower().startswith(("http://", "https://")):
        facts["bio_link"] = website[:500]
    if last_post:
        facts["last_post_at"] = last_post.isoformat()
        facts["days_since_post"] = max(0, (now - last_post).days)
    return facts


class InstagramDiscovery:
    """Profile lookup through a connected Instagram: the workspace's own (KIARA Marketing) when it has one,
    otherwise Kiara's platform account (the Meta connection made once by a system administrator in their
    own workspace). Subscribers configure nothing to prospect on Instagram."""

    def __init__(self, integrations: Any, *, graph: Any = default_graph, platform_organizations: Any = None) -> None:
        self._integrations = integrations
        self._graph = graph
        self._platform_organizations = platform_organizations  # async () -> list of system admins' workspace ids

    async def _credentials(self, organization_id: str) -> dict[str, Any] | None:
        own = await self._integrations.credentials_for(organization_id, META_PROVIDER)
        if own and own.get("access_token"):
            return own
        if self._platform_organizations is None:
            return None
        for platform in await self._platform_organizations():
            if platform == organization_id:
                continue
            shared = await self._integrations.credentials_for(platform, META_PROVIDER)
            if shared and shared.get("access_token"):
                return shared
        return None

    async def for_organization(self, organization_id: str) -> Lookup | None:
        if self._integrations is None:
            return None
        try:
            credentials = await self._credentials(organization_id)
        except Exception as exc:  # noqa: BLE001 - without the vault the search keeps its public sources
            logger.info("hunter.instagram_discovery.vault_unavailable", extra={"error_class": type(exc).__name__})
            return None
        if not credentials:
            return None
        meta = MetaClient(credentials["access_token"], credentials.get("app_secret", ""), graph=self._graph)
        try:
            accounts = await asyncio.to_thread(meta.accounts)
        except PublishError:
            logger.info("hunter.instagram_discovery.accounts_unavailable")
            return None
        ig_user = next((item["ig_user_id"] for item in accounts if item.get("ig_user_id")), "")
        if not ig_user:
            return None
        state = {"refused": False}

        async def lookup(username: str) -> dict[str, Any] | None:
            if state["refused"] or not HANDLE.fullmatch(username or ""):
                return None
            params = {"fields": f"business_discovery.username({username}){{{FIELDS}}}"}
            try:
                payload = await asyncio.to_thread(meta.call, "GET", ig_user, params=params)
            except PublishError as error:
                text = str(error)
                # Missing permission or the hourly limit: stop asking for the rest of this search.
                if "permissão" in text or "limitou" in text or "expirou" in text:
                    state["refused"] = True
                    logger.warning("hunter.instagram_discovery.refused %s", text[:120])
                return None  # personal accounts and unknown handles are simply not found
            found = payload.get("business_discovery")
            return found if isinstance(found, dict) and found.get("username") else None

        return lookup


def platform_organizations_from(postgres: Any, cache_seconds: float = 600) -> Callable[[], Awaitable[list[str]]]:
    """The system administrators' own workspaces: each Supabase account is its own workspace (identity_oidc
    uses the login subject as the organization), so these are the admins' auth.users ids."""
    import time

    from .admins import system_admin_emails

    cache: dict[str, Any] = {"at": 0.0, "ids": []}

    async def load() -> list[str]:
        if time.monotonic() - cache["at"] < cache_seconds:
            return cache["ids"]
        async with await postgres._connect() as connection:
            rows = await (await connection.execute(
                """SELECT id::text AS organization_id FROM auth.users WHERE lower(email)=ANY(%s) ORDER BY created_at""",
                (sorted(system_admin_emails()),))).fetchall()
        cache.update(at=time.monotonic(), ids=[str(row["organization_id"]) for row in rows])
        return cache["ids"]

    return load
