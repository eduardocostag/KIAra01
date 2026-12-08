"""Kiara learns from every lead search which search tools pay off and which words find good profiles.

Two things are kept, both without any client data (no names, phones, links or workspace ids):

1. Tool scoreboard (kiara_tool_stats), per source and niche: how many searches each tool answered, how many
   candidates it brought, how many became delivered leads and how many of those only that tool found.
   Paid search tools (SerpAPI, Exa, Firecrawl) that keep bringing nothing the free ones do not already find are
   skipped for that niche, so the free quota and the bills go where they matter. One search in five still asks
   them, so the scoreboard stays current and a tool comes back on its own when it starts to make a difference.
   Google Maps tools are only measured: skipping them would push the searches onto the browser path, which
   Google limits.
2. Search vocabulary (kiara_search_terms), per social source and niche: words that appear in the bios of the
   profiles delivered as leads (for confectioners: "encomendas", "decorados"...). A word is used in the free
   searches only after it showed up in at least 3 profiles from at least 2 workspaces, so it describes the
   market, never one client's search. Business names, handles, cities and the niche itself are never counted.
"""
from __future__ import annotations

import hashlib
import random
import re
import unicodedata
from typing import Any

PAID_SEARCH_TOOLS = frozenset({"serpapi", "exa", "firecrawl"})
MIN_RUNS = 8                 # searches a tool must have answered before Kiara judges it
MIN_EXCLUSIVE_PER_RUN = 0.5  # below one lead only it found every two searches, the free tools are enough
EXPLORE_SHARE = 0.2          # a skipped tool is still asked in one search out of five
MIN_TERM_PROFILES = 3
MIN_TERM_WORKSPACES = 2
TERMS_PER_SEARCH = 2
MAX_TERMS_PER_PROFILE = 12
ALL_NICHES = "*"

_STOP = frozenset("""
para como mais porque quando onde qual quais sobre esta este isso essa esse voce voces pode fazer temos nossa nosso
nossos nossas minha meus minhas seus suas umas todos todas toda todo tudo muito aqui agora ainda tambem desde entre
followers following posts seguidores seguindo publicacoes instagram photos videos fotos facebook pagina perfil curtidas
pessoas falando sobre contato whatsapp telefone email endereco link abaixo clique acesse site online oficial atendimento
segunda terca quarta quinta sexta sabado domingo horario horas aberto fechado janeiro fevereiro marco abril maio junho
julho agosto setembro outubro novembro dezembro brasil cidade centro bairro regiao estado
""".split())


def _plain(text: Any) -> str:
    value = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", value)).strip()


def niche_key(search: dict[str, Any]) -> str:
    """The niche without the place: 'Confeitarias em Campinas' -> 'confeitarias'."""
    plain = _plain(search.get("query"))
    head, separator, _place = plain.rpartition(" em ")
    niche = head if separator and head else plain
    for city in re.split(r"[,;/]| e ", _plain(search.get("location"))):
        city = city.strip()
        if city and niche.endswith(" " + city):
            niche = niche[: -len(city) - 1]
    return niche[:80].strip() or "geral"


def workspace_key(organization_id: str) -> str:
    """Counts distinct workspaces without storing who they are."""
    return hashlib.sha256(f"kiara-terms:{organization_id}".encode()).hexdigest()[:16]


def _tools_of(row: dict[str, Any]) -> list[str]:
    found = row.get("found_by")
    if isinstance(found, list) and found:
        return [str(item) for item in found if item]
    data = row.get("public_data") or {}
    providers = row.get("providers") or [row.get("discovered_by") or data.get("provider")]
    return [str(item) for item in providers if item]


def tally(asked: set[tuple[str, str]], candidates: list[dict[str, Any]], results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per (source, tool): answered, candidates, delivered leads, delivered leads no other tool found."""
    stats: dict[tuple[str, str], dict[str, Any]] = {}

    def entry(source: str, tool: str) -> dict[str, Any]:
        return stats.setdefault((source, tool), {"source": source, "tool": tool, "runs": 0, "candidates": 0, "kept": 0, "kept_only": 0})

    for source, tool in asked:
        entry(source, tool)["runs"] = 1
    for row in candidates:
        for tool in _tools_of(row):
            entry(str(row.get("source") or ""), tool)["candidates"] += 1
    for row in results:
        tools = _tools_of(row)
        for tool in tools:
            item = entry(str(row.get("source") or ""), tool)
            item["kept"] += 1
            item["kept_only"] += int(len(tools) == 1)
    for item in stats.values():
        item["runs"] = max(item["runs"], int(item["candidates"] > 0))
    return [item for item in stats.values() if item["source"]]


def skip_paid_tools(stats: list[dict[str, Any]], rng: random.Random | None = None) -> frozenset[tuple[str, str]]:
    """Paid tools that, for this niche (or overall when the niche is new), add nothing the free tools miss."""
    if (rng or random).random() < EXPLORE_SHARE:
        return frozenset()
    chosen: dict[tuple[str, str], dict[str, Any]] = {}
    for row in stats:  # the niche's own numbers win over the general ones
        key = (row["source"], row["tool"])
        if row["tool"] in PAID_SEARCH_TOOLS and row["runs"] >= MIN_RUNS and (key not in chosen or row["niche"] != ALL_NICHES):
            chosen[key] = row
    return frozenset(key for key, row in chosen.items() if row["kept_only"] / row["runs"] < MIN_EXCLUSIVE_PER_RUN)


def bio_terms(results: list[dict[str, Any]], search: dict[str, Any]) -> dict[str, dict[str, int]]:
    """Market words from the bios of delivered social profiles: one vote per profile, no names or places."""
    banned = set(_plain(search.get("query")).split()) | set(_plain(search.get("location")).split())
    banned |= {word.rstrip("s") for word in banned}
    found: dict[str, dict[str, int]] = {}
    for row in results:
        source = row.get("source")
        if source not in {"instagram", "facebook"}:
            continue
        data = row.get("public_data") or {}
        own = set(_plain(" ".join(str(value or "") for value in (
            row.get("title"), data.get("display_name"), data.get("profile_handle"), data.get("source_title"), row.get("url"),
        ))).split())
        words: list[str] = []
        for word in _plain(f"{data.get('profile_bio') or ''} {row.get('summary') or ''}").split():
            if (len(word) < 5 or len(word) > 24 or not word.isalpha() or word in _STOP or word in banned
                    or word.rstrip("s") in banned or word in own or word in words):
                continue
            words.append(word)
        counts = found.setdefault(source, {})
        for word in words[:MAX_TERMS_PER_PROFILE]:
            counts[word] = counts.get(word, 0) + 1
    return {source: counts for source, counts in found.items() if counts}


def learned_query(base: str, terms: list[str]) -> str:
    return " ".join([base, *terms[:TERMS_PER_SEARCH]]).strip()
