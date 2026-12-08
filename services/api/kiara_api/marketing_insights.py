"""KIARA Marketing: the real results of each post, read from Meta, and what Kiara learns from them.

Every 6 hours (job kind insights, per company) the worker reads, with the company's own Meta connection:
  - each post published in the last 60 days: reach, views, likes, comments, saves, shares (Instagram media insights;
    on Facebook, reactions, comments and shares of the Page post);
  - the follower count of the Instagram account (or of the Page), one snapshot a day, to measure growth.
Nothing is typed by the owner. The monthly report is filled with these numbers, and the calendar the AI writes (by hand or
on the autopilot) gets a short summary of what worked: the formats, days and hours that reached and engaged the most, and
the posts that stood out. Stories expire in 24 hours and are not measured. Nothing is ever posted or changed here.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated, Any, Callable
from uuid import UUID

from fastapi import APIRouter, Depends

from .adapters.postgres import PostgresRepository, _iso, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .marketing_publishing import PROVIDER as META_PROVIDER
from .marketing_publishing import MetaClient, PublishError
from .whatsapp_cloud import graph as default_graph

logger = logging.getLogger(__name__)
Context = Annotated[RequestContext, Depends(authenticated_context)]
WRITE_ROLES = {"owner", "admin", "operator"}
BRASILIA = timezone(timedelta(hours=-3))
SYNC_EVERY = timedelta(hours=6)
MEASURE_DAYS = 60
MAX_POSTS_PER_SYNC = 40
LEARN_MIN_POSTS = 4
IG_METRICS = ("reach,views,likes,comments,saved,shares,total_interactions", "reach,likes,comments,saved,shares")
KIND_NAMES = {"post": "posts de foto", "reels": "Reels", "campaign": "campanhas", "carousel": "carrosséis", "stories": "stories"}
WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _count(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


def instagram_numbers(meta: MetaClient, media_id: str) -> dict[str, int]:
    """Insights of one Instagram post. Metrics Meta does not offer for that kind of post fall back to the basic set."""
    numbers: dict[str, int] = {}
    for metrics in IG_METRICS:
        try:
            payload = meta.call("GET", f"{media_id}/insights", params={"metric": metrics})
        except PublishError:
            continue
        for item in payload.get("data") or []:
            if not isinstance(item, dict):
                continue
            values = item.get("values") or [{}]
            value = item.get("total_value", {}).get("value") if isinstance(item.get("total_value"), dict) else None
            if value is None and isinstance(values, list) and values and isinstance(values[0], dict):
                value = values[0].get("value")
            numbers[str(item.get("name"))] = _count(value)
        if numbers:
            break
    if not numbers:  # no insights for this media (album child, very new post): the public counters still count
        fields = meta.call("GET", media_id, params={"fields": "like_count,comments_count"})
        numbers = {"likes": _count(fields.get("like_count")), "comments": _count(fields.get("comments_count"))}
    likes, comments = numbers.get("likes", 0), numbers.get("comments", 0)
    saves, shares = numbers.get("saved", 0), numbers.get("shares", 0)
    return {"reach": numbers.get("reach", 0), "views": numbers.get("views", 0), "likes": likes, "comments": comments,
            "saves": saves, "shares": shares,
            "interactions": numbers.get("total_interactions") or likes + comments + saves + shares}


def facebook_numbers(meta: MetaClient, page_id: str, post_id: str) -> dict[str, int]:
    token = meta.page_token(page_id)
    fields = meta.call("GET", post_id, token=token,
                       params={"fields": "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0),shares"})
    likes = _count(((fields.get("reactions") or {}).get("summary") or {}).get("total_count"))
    comments = _count(((fields.get("comments") or {}).get("summary") or {}).get("total_count"))
    shares = _count((fields.get("shares") or {}).get("count"))
    return {"reach": 0, "views": 0, "likes": likes, "comments": comments, "saves": 0, "shares": shares,
            "interactions": likes + comments + shares}


def follower_count(meta: MetaClient, ig_user_id: str, page_id: str) -> int:
    if ig_user_id:
        return _count(meta.call("GET", ig_user_id, params={"fields": "followers_count"}).get("followers_count"))
    if page_id:
        fields = meta.call("GET", page_id, token=meta.page_token(page_id), params={"fields": "followers_count,fan_count"})
        return _count(fields.get("followers_count") or fields.get("fan_count"))
    return 0


def engagement_rate(row: dict[str, Any]) -> float:
    """Interactions per person reached (Facebook posts have no reach here: interactions alone rank them)."""
    reach = row.get("reach") or 0
    return (row.get("interactions") or 0) / reach if reach else 0.0


def lessons(posts: list[dict[str, Any]]) -> str:
    """What worked, in plain Portuguese for the AI that writes the next calendar. Empty when there is too little data."""
    measured = [post for post in posts if post.get("interactions") or post.get("reach")]
    if len(measured) < LEARN_MIN_POSTS:
        return ""

    def score(post: dict[str, Any]) -> float:
        return engagement_rate(post) * 100 + (post.get("interactions") or 0) / 50

    lines: list[str] = []
    by_kind: dict[str, list[float]] = defaultdict(list)
    by_day: dict[int, list[float]] = defaultdict(list)
    by_hour: dict[str, list[float]] = defaultdict(list)
    for post in measured:
        by_kind[post.get("kind") or "post"].append(score(post))
        moment = post.get("published_at")
        if isinstance(moment, datetime):
            local = moment.astimezone(BRASILIA)
            by_day[local.weekday()].append(score(post))
            by_hour["manhã" if local.hour < 12 else "tarde" if local.hour < 18 else "noite"].append(score(post))

    def ranking(groups: dict[Any, list[float]]) -> list[Any]:
        return sorted((key for key, values in groups.items() if values), key=lambda key: -sum(groups[key]) / len(groups[key]))

    kinds = ranking(by_kind)
    if len(kinds) >= 2:
        lines.append(f"Formato que mais engajou: {KIND_NAMES.get(kinds[0], kinds[0])}; o mais fraco: {KIND_NAMES.get(kinds[-1], kinds[-1])}.")
    days = ranking(by_day)
    if len(days) >= 3:
        lines.append(f"Melhores dias para postar: {WEEKDAYS[days[0]]} e {WEEKDAYS[days[1]]}.")
    hours = ranking(by_hour)
    if len(hours) >= 2:
        lines.append(f"Melhor período: {hours[0]}.")
    ordered = sorted(measured, key=score, reverse=True)
    best = "; ".join(f"\"{post['title']}\" ({post.get('reach') or 0} pessoas alcançadas, {post.get('interactions') or 0} interações)"
                     for post in ordered[:3])
    lines.append(f"Posts que mais funcionaram (repita o tema e o jeito, sem copiar): {best}.")
    weak = [post for post in ordered[-2:] if post not in ordered[:3]]
    if weak:
        lines.append("Posts mais fracos (evite repetir o tema assim): " + "; ".join(f"\"{post['title']}\"" for post in weak) + ".")
    saved = sorted(measured, key=lambda post: post.get("saves") or 0, reverse=True)[0]
    if (saved.get("saves") or 0) >= 5:
        lines.append(f"O mais salvo foi \"{saved['title']}\": conteúdo útil assim faz as pessoas guardarem e voltarem.")
    return "\n".join(f"- {line}" for line in lines)


class InsightsService:
    def __init__(self, postgres: PostgresRepository, integrations, *, graph: Any = default_graph,
                 now: Callable[[], datetime] | None = None) -> None:
        self._postgres, self._integrations, self._graph = postgres, integrations, graph
        self._now = now or (lambda: datetime.now(UTC))

    async def _meta(self, organization_id: str) -> MetaClient | None:
        if self._integrations is None:
            return None
        credentials = await self._integrations.credentials_for(organization_id, META_PROVIDER)
        if not credentials or not credentials.get("access_token"):
            return None
        return MetaClient(credentials["access_token"], credentials.get("app_secret", ""), graph=self._graph)

    async def _client_row(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                "SELECT id,name,ig_user_id,fb_page_id FROM marketing_clients WHERE organization_id=%s AND id=%s",
                (org, client_id))).fetchone()
        if not row:
            raise ApiError(404, "client_not_found", "Marca não encontrada.")
        return dict(row)

    async def sync_client(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        """Read the numbers of the recent posts and today's followers. Returns how many posts were measured."""
        client = await self._client_row(organization_id, client_id)
        meta = await self._meta(organization_id)
        if meta is None or not (client["ig_user_id"] or client["fb_page_id"]):
            return {"measured": 0, "connected": False}
        org = _uuid("organization", organization_id)
        since = self._now() - timedelta(days=MEASURE_DAYS)
        async with self._postgres._transaction(organization_id) as connection:
            posts = await (await connection.execute(
                """SELECT id,publish_result FROM marketing_deliverables WHERE organization_id=%s AND client_id=%s
                   AND publish_status='published' AND published_at>=%s AND kind<>'stories'
                   ORDER BY published_at DESC LIMIT %s""", (org, client_id, since, MAX_POSTS_PER_SYNC))).fetchall()

        def measure() -> tuple[list[tuple[UUID, str, str, dict[str, int]]], int | None]:
            found = []
            for post in posts:
                result = post["publish_result"] or {}
                for channel in ("instagram", "facebook"):
                    state = result.get(channel) or {}
                    media_id = str(state.get("id") or "")
                    if state.get("state") != "done" or not media_id:
                        continue
                    try:
                        numbers = (instagram_numbers(meta, media_id) if channel == "instagram"
                                   else facebook_numbers(meta, client["fb_page_id"], media_id))
                    except PublishError:
                        continue
                    found.append((post["id"], channel, media_id, numbers))
            try:
                followers = follower_count(meta, client["ig_user_id"], client["fb_page_id"])
            except PublishError:
                followers = None
            return found, followers

        found, followers = await asyncio.to_thread(measure)
        today = self._now().astimezone(BRASILIA).date()
        async with self._postgres._transaction(organization_id) as connection:
            for deliverable_id, channel, media_id, numbers in found:
                await connection.execute(
                    """INSERT INTO marketing_post_metrics(organization_id,deliverable_id,channel,media_id,reach,views,likes,comments,
                         saves,shares,interactions,measured_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())
                       ON CONFLICT (organization_id,deliverable_id,channel) DO UPDATE SET media_id=excluded.media_id,
                         reach=excluded.reach,views=excluded.views,likes=excluded.likes,comments=excluded.comments,saves=excluded.saves,
                         shares=excluded.shares,interactions=excluded.interactions,measured_at=now()""",
                    (org, deliverable_id, channel, media_id[:100], numbers["reach"], numbers["views"], numbers["likes"],
                     numbers["comments"], numbers["saves"], numbers["shares"], numbers["interactions"]))
            if followers:
                await connection.execute(
                    """INSERT INTO marketing_account_metrics(organization_id,client_id,day,followers) VALUES (%s,%s,%s,%s)
                       ON CONFLICT (organization_id,client_id,day) DO UPDATE SET followers=excluded.followers""",
                    (org, client_id, today, followers))
            await queue_insights(connection, org, client_id, self._now() + SYNC_EVERY, after_sync=True)
        return {"measured": len(found), "connected": True, "followers": followers}

    async def _posts(self, organization_id: str, client_id: UUID, since: datetime, until: datetime | None = None) -> list[dict[str, Any]]:
        """Measured posts, one row per post (Instagram and Facebook numbers added up)."""
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                """SELECT d.id,d.title,d.kind,d.published_at,d.publish_result,
                     sum(m.reach)::bigint AS reach,sum(m.views)::bigint AS views,sum(m.likes)::bigint AS likes,
                     sum(m.comments)::bigint AS comments,sum(m.saves)::bigint AS saves,sum(m.shares)::bigint AS shares,
                     sum(m.interactions)::bigint AS interactions
                   FROM marketing_deliverables d JOIN marketing_post_metrics m ON m.organization_id=d.organization_id AND m.deliverable_id=d.id
                   WHERE d.organization_id=%s AND d.client_id=%s AND d.published_at>=%s AND (%s::timestamptz IS NULL OR d.published_at<%s)
                   GROUP BY d.organization_id,d.id ORDER BY d.published_at DESC""", (org, client_id, since, until, until))).fetchall()
        return [dict(row) for row in rows]

    async def _followers(self, organization_id: str, client_id: UUID, first: date, last: date) -> tuple[int | None, int | None]:
        """Followers at the start of the period (last snapshot before it, or its first one) and at its end."""
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            start = await (await connection.execute(
                """SELECT followers FROM marketing_account_metrics WHERE organization_id=%s AND client_id=%s AND day<=%s
                   ORDER BY (day<%s) DESC, abs(day-%s) LIMIT 1""", (org, client_id, last, first, first))).fetchone()
            end = await (await connection.execute(
                """SELECT followers FROM marketing_account_metrics WHERE organization_id=%s AND client_id=%s AND day<=%s
                   ORDER BY day DESC LIMIT 1""", (org, client_id, last))).fetchone()
        return (start["followers"] if start else None), (end["followers"] if end else None)

    async def learned(self, organization_id: str, client_id: UUID | str) -> str:
        """Summary of the last 60 days for the AI that writes the calendar ("" when there is not enough data yet)."""
        try:
            posts = await self._posts(organization_id, UUID(str(client_id)), self._now() - timedelta(days=MEASURE_DAYS))
        except Exception:  # noqa: BLE001 - learning is a bonus: a calendar is written even without it
            logger.info("marketing.insights.learned_unavailable")
            return ""
        return lessons(posts)

    async def month_results(self, organization_id: str, client_id: UUID, first: date, last: date) -> dict[str, Any] | None:
        """The month's real numbers for the report; None when nothing was measured."""
        start = datetime.combine(first, datetime.min.time(), BRASILIA)
        end = datetime.combine(last + timedelta(days=1), datetime.min.time(), BRASILIA)
        posts = await self._posts(organization_id, client_id, start, end)
        before, after = await self._followers(organization_id, client_id, first, last)
        if not posts and after is None:
            return None
        best = sorted(posts, key=lambda post: (post.get("interactions") or 0, post.get("reach") or 0), reverse=True)[:3]
        return {"posts_measured": len(posts), "reach": sum(post.get("reach") or 0 for post in posts),
                "interactions": sum(post.get("interactions") or 0 for post in posts),
                "saves": sum(post.get("saves") or 0 for post in posts),
                "followers": after, "followers_gained": (after - before) if after is not None and before is not None else None,
                "best": [{"title": post["title"], "reach": post.get("reach") or 0, "interactions": post.get("interactions") or 0}
                         for post in best]}

    async def overview(self, organization_id: str, client_id: UUID) -> dict[str, Any]:
        """For the screen: every measured post of the last 60 days, the totals and what Kiara learned."""
        client = await self._client_row(organization_id, client_id)
        posts = await self._posts(organization_id, client_id, self._now() - timedelta(days=MEASURE_DAYS))
        today = self._now().astimezone(BRASILIA).date()
        before, after = await self._followers(organization_id, client_id, today - timedelta(days=30), today)
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            synced = await (await connection.execute(
                """SELECT max(m.measured_at) AS at FROM marketing_post_metrics m JOIN marketing_deliverables d
                   ON d.organization_id=m.organization_id AND d.id=m.deliverable_id WHERE m.organization_id=%s AND d.client_id=%s""",
                (org, client_id))).fetchone()
        return {
            "connected": bool(client["ig_user_id"] or client["fb_page_id"]) and await self._meta(organization_id) is not None,
            "followers": after, "followers_gained_30d": (after - before) if after is not None and before is not None else None,
            "reach_60d": sum(post.get("reach") or 0 for post in posts),
            "interactions_60d": sum(post.get("interactions") or 0 for post in posts),
            "lessons": [line.removeprefix("- ") for line in lessons(posts).splitlines()],
            "measured_at": _iso(synced["at"]) if synced and synced["at"] else None,
            "posts": [{"id": str(post["id"]), "title": post["title"], "kind": post["kind"],
                       "published_at": _iso(post["published_at"]), "reach": post.get("reach") or 0, "views": post.get("views") or 0,
                       "likes": post.get("likes") or 0, "comments": post.get("comments") or 0, "saves": post.get("saves") or 0,
                       "shares": post.get("shares") or 0, "interactions": post.get("interactions") or 0,
                       "engagement": round(engagement_rate(post) * 100, 1),
                       "ig_media_id": str(((post.get("publish_result") or {}).get("instagram") or {}).get("id") or "")}
                      for post in posts],
        }

    async def tick(self, worker: str = "marketing-insights", budget_seconds: float = 25) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + budget_seconds
        async with await self._postgres._connect() as connection, connection.transaction():
            jobs = await (await connection.execute(
                """WITH due AS (SELECT organization_id,kind,ref_id FROM marketing_jobs
                     WHERE kind='insights' AND due_at<=now() AND (lease_owner IS NULL OR lease_expires_at<now())
                     ORDER BY due_at FOR UPDATE SKIP LOCKED LIMIT 4)
                   UPDATE marketing_jobs j SET lease_owner=%s,lease_expires_at=now()+interval '5 minutes',attempts=j.attempts+1
                   FROM due WHERE j.organization_id=due.organization_id AND j.kind=due.kind AND j.ref_id=due.ref_id
                   RETURNING j.organization_id,j.ref_id""", (worker[:200],))).fetchall()
        measured = 0
        for job in jobs:
            if asyncio.get_running_loop().time() > deadline:
                break
            try:
                outcome = await self.sync_client(str(job["organization_id"]), job["ref_id"])
                measured += outcome["measured"]
                if not outcome["connected"]:
                    raise RuntimeError("not_connected")
            except Exception:  # noqa: BLE001 - not linked, token revoked...: try again later, never block the queue
                async with await self._postgres._connect() as connection:
                    await connection.execute(
                        """UPDATE marketing_jobs SET lease_owner=NULL,due_at=now()+interval '6 hours'
                           WHERE organization_id=%s AND kind='insights' AND ref_id=%s""", (job["organization_id"], job["ref_id"]))
        return {"posts_measured": measured}


async def queue_insights(connection, org: UUID, client_id: UUID, due: datetime, *, after_sync: bool = False) -> None:
    """Inside the workspace transaction: measure this company's posts at `due`. A new post only brings the next
    measurement forward (an earlier time already queued wins); `after_sync` sets the next round and frees the job."""
    if after_sync:
        await connection.execute(
            """INSERT INTO marketing_jobs(organization_id,kind,ref_id,due_at) VALUES (%s,'insights',%s,%s)
               ON CONFLICT (organization_id,kind,ref_id) DO UPDATE SET due_at=excluded.due_at,lease_owner=NULL,
                 lease_expires_at=NULL,attempts=0""", (org, client_id, due))
        return
    await connection.execute(
        """INSERT INTO marketing_jobs(organization_id,kind,ref_id,due_at) VALUES (%s,'insights',%s,%s)
           ON CONFLICT (organization_id,kind,ref_id) DO UPDATE SET due_at=LEAST(marketing_jobs.due_at,excluded.due_at)""",
        (org, client_id, due))


def create_insights_router(service: InsightsService | None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing", tags=["marketing"])

    def svc() -> InsightsService:
        if service is None:
            raise ApiError(503, "marketing_unavailable", "O KIARA Marketing está indisponível no momento.")
        return service

    @router.get("/clients/{client_id}/insights")
    async def overview(client_id: UUID, context: Context) -> dict[str, Any]:
        return await svc().overview(context.organization_id, client_id)

    @router.post("/clients/{client_id}/insights/sync")
    async def sync(client_id: UUID, context: Context) -> dict[str, Any]:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "insufficient_role", "Acesso restrito a quem administra o marketing da empresa.")
        await svc().sync_client(context.organization_id, client_id)
        return await svc().overview(context.organization_id, client_id)

    return router
