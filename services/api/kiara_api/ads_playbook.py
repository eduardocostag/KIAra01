"""What Kiara knows about paid traffic on Meta, turned into plain advice for the owner.

Pure functions over the ads' own numbers (ad_row in marketing_meta_ads.py), so they are cheap and testable:

- learnings(ads): what the numbers already show (best goal, video vs image, tired creative, weak creative, where the funnel
  leaks, the ad that pays). Each one names the fact and what to do; nothing is said without enough data behind it.
- pacing(...): how the month's budget is going (spent, committed, left, on pace or not).
- plan(...): the next steps Kiara recommends for this company's traffic.

Rules of thumb used here (Meta's own guidance and common practice for small local businesses):
- An ad is only judged after it spent enough (twice the cost limit) or ran 3 days: before that the numbers are luck.
- Meta's delivery "learns" per ad set: a small budget split across many ads learns nothing. With little money, 1-2 ads.
- Frequency (times the same person saw it) above ~3 means the creative is tiring: cost goes up, swap the image or video.
- Link CTR under ~0.8% after 1,000 impressions means people see it and do not care: change the first frame or line.
- Many conversations and few leads means the ad works and the answer does not: the fix is in the attendance, not the ad.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

JUDGE_DAYS = 3
TIRED_FREQUENCY = 3.0
WEAK_CTR = 0.008
MIN_IMPRESSIONS = 1000
SMALL_DAILY_CENTS = 3000  # below R$ 30/day in total, spreading over many ads starves Meta's learning
GOAL_WORDS = {"whatsapp": "conversas no WhatsApp", "instagram_direct": "conversas no Direct", "website": "visitas ao site",
              "reach": "alcance"}


def money(cents: int) -> str:
    return "R$ " + f"{cents / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _judged(ad: dict[str, Any], limit_cents: int) -> bool:
    return ad["spend_cents"] >= max(2 * limit_cents, 2000) or ad["impressions"] >= 3 * MIN_IMPRESSIONS


def _cost(ads: list[dict[str, Any]]) -> int | None:
    spend, results = sum(ad["spend_cents"] for ad in ads), sum(ad["results"] for ad in ads)
    return spend // results if results else None


def learnings(ads: list[dict[str, Any]], limit_cents: int = 1500) -> list[dict[str, str]]:
    """What the ads' numbers already teach, most useful first. Empty until something was really measured."""
    ran = [ad for ad in ads if ad["status"] in ("active", "paused", "finished") and ad["spend_cents"] > 0]
    found: list[dict[str, str]] = []
    paying = [ad for ad in ran if ad.get("sales_value_cents") and ad["spend_cents"]]
    if paying:
        best = max(paying, key=lambda ad: ad["sales_value_cents"] / ad["spend_cents"])
        ratio = best["sales_value_cents"] / best["spend_cents"]
        if ratio >= 1:
            found.append({"tone": "good", "title": f"“{best['title'][:60]}” se pagou {ratio:.1f}×".replace(".", ","),
                          "detail": f"{money(best['spend_cents'])} investidos viraram {money(best['sales_value_cents'])} em vendas."})
    for ad in ran:
        if ad["status"] == "active" and float(ad.get("frequency") or 0) >= TIRED_FREQUENCY:
            times = f"{float(ad['frequency']):.1f}".replace(".", ",")
            found.append({"tone": "warn", "title": f"“{ad['title'][:60]}” está cansando",
                          "detail": f"As mesmas pessoas já viram {times} vezes. Troque a imagem ou o vídeo para o custo não subir."})
    for ad in ran:
        if ad["goal"] != "reach" and ad["impressions"] >= MIN_IMPRESSIONS and ad["clicks"] / ad["impressions"] < WEAK_CTR and ad["status"] == "active":
            found.append({"tone": "warn", "title": f"Pouca gente clica em “{ad['title'][:60]}”",
                          "detail": "Muitos veem e passam direto. Teste outra primeira imagem ou uma frase de abertura mais direta."})
    by_goal: dict[str, list[dict[str, Any]]] = {}
    for ad in ran:
        if ad["goal"] in ("whatsapp", "instagram_direct") and _judged(ad, limit_cents):
            by_goal.setdefault(ad["goal"], []).append(ad)
    costs = {goal: _cost(items) for goal, items in by_goal.items()}
    costs = {goal: cost for goal, cost in costs.items() if cost}
    if len(costs) == 2:
        best, worst = sorted(costs, key=lambda goal: costs[goal])
        if costs[worst] >= costs[best] * 1.25:
            found.append({"tone": "good", "title": f"{GOAL_WORDS[best].capitalize()} saem mais baratas",
                          "detail": f"{money(costs[best])} cada, contra {money(costs[worst])} em {GOAL_WORDS[worst]}. Prefira esse objetivo."})
    talking = [ad for ad in ran if ad["goal"] in ("whatsapp", "instagram_direct") and _judged(ad, limit_cents)]
    videos = [ad for ad in talking if ad.get("preview_kind") == "video"]
    images = [ad for ad in talking if ad.get("preview_kind") != "video"]
    video_cost, image_cost = _cost(videos), _cost(images)
    if video_cost and image_cost:
        if video_cost * 1.2 <= image_cost:
            found.append({"tone": "good", "title": "Vídeo curto vence foto",
                          "detail": f"Conversa por vídeo saiu {money(video_cost)}, por foto {money(image_cost)}. Prefira Reels nos anúncios."})
        elif image_cost * 1.2 <= video_cost:
            found.append({"tone": "good", "title": "Foto está vencendo vídeo",
                          "detail": f"Conversa por foto saiu {money(image_cost)}, por vídeo {money(video_cost)}."})
    conversations = sum(ad["conversations"] for ad in talking)
    leads = sum(ad["leads"] for ad in talking)
    if conversations >= 15 and leads / conversations < 0.2:
        found.append({"tone": "warn", "title": "Os anúncios trazem conversa, mas poucas viram lead",
                      "detail": f"{conversations} conversas e {leads} leads. O problema está no atendimento: responda rápido e peça o próximo passo."})
    if not found and ran and not any(_judged(ad, limit_cents) for ad in ran):
        found.append({"tone": "info", "title": "A Meta ainda está aprendendo",
                      "detail": f"Os primeiros {JUDGE_DAYS} dias variam muito. A Kiara só tira conclusões depois de gasto suficiente."})
    return found[:5]


def pacing(budget_cents: int, spent_cents: int, committed_cents: int, today: date) -> dict[str, Any]:
    """The month's budget: spent so far, already promised to running ads, what is left and whether spending is on pace."""
    days_in_month = (date(today.year + (today.month == 12), today.month % 12 + 1, 1) - date(today.year, today.month, 1)).days
    days_left = days_in_month - today.day + 1
    left = max(0, budget_cents - spent_cents - committed_cents) if budget_cents else None
    pace = ""
    if budget_cents:
        expected = budget_cents * (today.day - 1) / days_in_month
        pace = ("acima do ritmo" if spent_cents > expected * 1.2 and spent_cents > 2000
                else "abaixo do ritmo" if today.day > 7 and spent_cents + committed_cents < budget_cents * 0.5 else "no ritmo")
    return {"budget_cents": budget_cents, "spent_cents": spent_cents, "committed_cents": committed_cents,
            "left_cents": left, "days_left": days_left, "pace": pace}


def plan(ads: list[dict[str, Any]], settings: dict[str, Any], month: dict[str, Any], *, has_site: bool) -> list[dict[str, str]]:
    """Next steps for this company's traffic, in order. Short and concrete."""
    steps: list[dict[str, str]] = []
    running = [ad for ad in ads if ad["status"] in ("active", "review")]
    budget = int(month.get("budget_cents") or 0)
    if not budget:
        daily = int(settings.get("daily_budget_cents") or 2000)
        steps.append({"title": "Defina a verba do mês",
                      "detail": f"Com {money(daily)} por dia, um anúncio custa cerca de {money(daily * 30)} no mês. "
                                "Com a verba definida, a Kiara nunca passa dela."})
    total_daily = sum(int(ad["daily_budget_cents"]) for ad in running)
    if len(running) >= 3 and total_daily < SMALL_DAILY_CENTS * len(running) / 2:
        steps.append({"title": "Concentre a verba em menos anúncios",
                      "detail": "Com pouco dinheiro dividido em muitos anúncios, a Meta não aprende. Mantenha 1 ou 2 e pause o resto."})
    if not running:
        steps.append({"title": "Comece pelo post que mais engajou",
                      "detail": "Quem já gostou de graça responde mais quando o post aparece para gente perto de você. "
                                "Peça sugestões e aprove uma."})
    if not has_site:
        steps.append({"title": "Cadastre o site, se tiver",
                      "detail": "Libera anúncios que levam para a sua página de agendamento ou cardápio."})
    radius = float(settings.get("radius_km") or 5)
    if radius > 15:
        steps.append({"title": "Reduza o raio",
                      "detail": f"{radius:.0f} km é longe para um negócio local. Entre 3 e 10 km o custo por conversa costuma cair."})
    if month.get("pace") == "abaixo do ritmo" and budget:
        steps.append({"title": "Sobra verba neste mês",
                      "detail": f"Ainda há {money(int(month.get('left_cents') or 0))} livres. Aprove uma sugestão para aproveitar."})
    steps.append({"title": "Responda rápido quem chamar",
                  "detail": "Conversa de anúncio esfria em minutos. A KIARA WhatsApp responde na hora e leva o contato para o CRM."})
    return steps[:5]


# ------------------------------------------------------------------ traffic pilot
# With the pilot on, the owner approved a monthly budget once; inside it Kiara moves money on her own. Small steps only
# (Meta restarts its learning when an ad set's budget jumps): at most 30% of an ad's daily budget per move, one move per ad
# every 2 days, never below R$ 6/day, never past the month's budget.
PILOT_STEP = 0.3
PILOT_RAISE = 0.2
PILOT_COOLDOWN_HOURS = 48
PILOT_MIN_DAYS = 3
MIN_DAILY_CENTS = 600
MAX_DAILY_CENTS = 50_000


def _round(cents: float) -> int:
    return int(cents // 100 * 100)


def _hours_since(iso: str | None, now: datetime) -> float:
    if not iso:
        return 1e9
    then = datetime.fromisoformat(iso)
    return (now - then).total_seconds() / 3600


def pilot_moves(ads: list[dict[str, Any]], limit_cents: int, month: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """What the pilot does now, as a list of moves the service carries out:
    - shift: money from the most expensive ad to the cheapest (same total per day);
    - raise: more per day for an ad that is clearly cheap, only if the month's budget still has room for it;
    - replace: a tired ad (people saw it too often, or almost nobody clicks) gives its budget to a fresh post.
    Each move has a plain reason for the owner."""
    if not month.get("budget_cents"):
        return []
    moves: list[dict[str, Any]] = []
    live = [ad for ad in ads if ad["status"] == "active" and ad["goal"] != "reach"]
    ripe = [ad for ad in live if _hours_since(ad.get("starts_at"), now) >= PILOT_MIN_DAYS * 24
            and _hours_since(ad.get("pilot_changed_at"), now) >= PILOT_COOLDOWN_HOURS]
    judged = [ad for ad in ripe if _judged(ad, limit_cents) and ad["results"] > 0]
    touched: set[str] = set()
    for ad in ripe:
        tired = float(ad.get("frequency") or 0) >= TIRED_FREQUENCY
        ignored = ad["impressions"] >= 2 * MIN_IMPRESSIONS and ad["clicks"] / ad["impressions"] < WEAK_CTR
        if tired or ignored:
            moves.append({"kind": "replace", "ad": ad["id"], "daily_cents": int(ad["daily_budget_cents"]),
                          "reason": (f"As mesmas pessoas já viram {float(ad['frequency']):.1f} vezes".replace(".", ",") if tired
                                     else "Quase ninguém clica") + ": troquei por um post novo com a mesma verba."})
            touched.add(ad["id"])
    cost = {ad["id"]: ad["spend_cents"] / ad["results"] for ad in judged if ad["id"] not in touched}
    ranked = sorted((ad for ad in judged if ad["id"] in cost), key=lambda ad: cost[ad["id"]])
    if len(ranked) >= 2:
        best, worst = ranked[0], ranked[-1]
        if cost[worst["id"]] >= cost[best["id"]] * 1.4:
            amount = _round(min(PILOT_STEP * worst["daily_budget_cents"], PILOT_STEP * best["daily_budget_cents"],
                                worst["daily_budget_cents"] - MIN_DAILY_CENTS, MAX_DAILY_CENTS - best["daily_budget_cents"]))
            if amount >= 300:
                moves.append({"kind": "shift", "from": worst["id"], "to": best["id"], "cents": amount,
                              "reason": f"“{best['title'][:60]}” traz resultado por {money(int(cost[best['id']]))} e "
                                        f"“{worst['title'][:60]}” por {money(int(cost[worst['id']]))}: passei {money(amount)}/dia para o mais barato."})
                return moves
    if ranked and limit_cents:
        best = ranked[0]
        if cost[best["id"]] <= 0.6 * limit_cents:
            raise_by = _round(min(PILOT_RAISE * best["daily_budget_cents"], MAX_DAILY_CENTS - best["daily_budget_cents"]))
            days = _days_left(best, now)
            if raise_by >= 100 and month.get("left_cents") is not None and raise_by * days <= int(month["left_cents"]):
                moves.append({"kind": "raise", "ad": best["id"], "cents": raise_by,
                              "reason": f"Cada resultado sai por {money(int(cost[best['id']]))}, bem abaixo do seu limite de "
                                        f"{money(limit_cents)}: aumentei {money(raise_by)}/dia, dentro da verba do mês."})
    return moves


def _days_left(ad: dict[str, Any], now: datetime) -> int:
    end_of_month = datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=now.tzinfo)
    ends = datetime.fromisoformat(ad["ends_at"]) if ad.get("ends_at") else end_of_month
    seconds = (min(ends, end_of_month) - now).total_seconds()
    return max(0, -(-int(seconds) // 86_400))
