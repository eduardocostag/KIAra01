"""Kiara learns which search tools pay off and which words find good profiles (no client data kept)."""
import asyncio
import random

from kiara_api import hunter
from kiara_api.learning import tools_note
from kiara_api.search_learning import bio_terms, niche_key, skip_paid_tools, tally, workspace_key


def _row(source, url, found_by, summary="", **data):
    return {"source": source, "url": url, "title": data.pop("title", "Perfil"), "summary": summary,
            "found_by": found_by, "public_data": data}


def test_niche_leaves_the_place_out():
    assert niche_key({"query": "Confeitarias em Campinas", "location": "Campinas"}) == "confeitarias"
    assert niche_key({"query": "dentista porto alegre", "location": "Porto Alegre"}) == "dentista"
    assert workspace_key("org-1") != workspace_key("org-2") and "org-1" not in workspace_key("org-1")


def test_tally_counts_what_each_tool_found_and_what_only_it_found():
    asked = {("instagram", "index"), ("instagram", "serpapi"), ("instagram", "exa")}
    a = _row("instagram", "https://www.instagram.com/a/", ["index", "serpapi"])
    b = _row("instagram", "https://www.instagram.com/b/", ["serpapi"])
    c = _row("instagram", "https://www.instagram.com/c/", ["index"])
    stats = {item["tool"]: item for item in tally(asked, [a, b, c], [a, b])}
    assert stats["serpapi"] == {"source": "instagram", "tool": "serpapi", "runs": 1, "candidates": 2, "kept": 2, "kept_only": 1}
    assert stats["index"]["kept"] == 1 and stats["index"]["kept_only"] == 0
    assert stats["exa"]["runs"] == 1 and stats["exa"]["kept"] == 0


def test_paid_tool_is_skipped_only_when_it_adds_nothing_and_still_rechecked():
    useless = {"source": "instagram", "niche": "confeitarias", "tool": "serpapi", "runs": 10, "kept_only": 1}
    useful = {"source": "facebook", "niche": "confeitarias", "tool": "serpapi", "runs": 10, "kept_only": 9}
    young = {"source": "instagram", "niche": "confeitarias", "tool": "exa", "runs": 3, "kept_only": 0}
    free = {"source": "instagram", "niche": "confeitarias", "tool": "index", "runs": 50, "kept_only": 0}
    rng = random.Random(1)
    rng.random = lambda: 0.9  # not an exploration search
    assert skip_paid_tools([useless, useful, young, free], rng) == frozenset({("instagram", "serpapi")})
    rng.random = lambda: 0.1  # one search in five asks every tool again
    assert skip_paid_tools([useless], rng) == frozenset()


def test_niche_numbers_win_over_the_general_ones():
    general = {"source": "instagram", "niche": "*", "tool": "serpapi", "runs": 40, "kept_only": 2}
    niche = {"source": "instagram", "niche": "pet shop", "tool": "serpapi", "runs": 9, "kept_only": 8}
    rng = random.Random(1)
    rng.random = lambda: 0.9
    assert skip_paid_tools([niche, general], rng) == frozenset()
    assert skip_paid_tools([general], rng) == frozenset({("instagram", "serpapi")})


def test_bio_words_skip_names_places_niche_and_boilerplate():
    search = {"query": "confeitaria em Campinas", "location": "Campinas"}
    rows = [
        _row("instagram", "https://www.instagram.com/docesdalua/", ["serpapi"], title="Doces da Lua",
             summary='1,284 Followers - Doces da Lua confeitaria Campinas: "Bolos decorados e encomendas para festas"',
             profile_handle="docesdalua"),
        _row("instagram", "https://www.instagram.com/enlace/", ["index"], title="Enlace",
             summary="Bolos decorados, brigadeiros gourmet. Encomendas pelo WhatsApp"),
        _row("web", "https://site.example", ["exa"], summary="decorados encomendas"),
    ]
    words = bio_terms(rows, search)
    assert set(words) == {"instagram"}
    assert words["instagram"]["decorados"] == 2 and words["instagram"]["encomendas"] == 2
    for banned in ("confeitaria", "campinas", "followers", "doces", "whatsapp", "docesdalua", "enlace"):
        assert banned not in words["instagram"]


def test_search_skips_learned_paid_tool_and_records_what_ran(monkeypatch):
    calls = []

    def provider(name):
        async def run(query, source, limit):
            calls.append((name, query))
            return [{"source": source, "title": name, "url": f"https://www.instagram.com/{name}x/", "summary": ""}]
        return run

    for name in ("exa_search", "firecrawl_search", "indexed_search", "serpapi_search", "website_social_search"):
        monkeypatch.setattr(hunter, name, provider(name.removesuffix("_search")))
    asked = set()
    hunter._SKIP_TOOLS.set(frozenset({("instagram", "serpapi")}))
    hunter._TOOLS_ASKED.set(asked)
    try:
        rows = asyncio.run(hunter.public_search("confeitaria Campinas", "instagram", 10))
    finally:
        hunter._SKIP_TOOLS.set(frozenset())
        hunter._TOOLS_ASKED.set(None)
    assert "serpapi" not in {name for name, _ in calls}
    assert ("instagram", "serpapi") not in asked and ("instagram", "index") in asked
    assert all(row["found_by"] for row in rows)


def test_duplicates_keep_every_tool_that_found_them():
    a = {"url": "https://www.instagram.com/a/", "found_by": ["index"], "summary": ""}
    again = {"url": "https://www.instagram.com/a/", "found_by": ["serpapi"], "summary": "Bolos decorados"}
    merged = hunter.interleave_unique([[a], [again]], 10)
    assert len(merged) == 1 and merged[0]["found_by"] == ["index", "serpapi"] and merged[0]["summary"] == "Bolos decorados"


def test_learned_words_replace_the_generic_contact_variant(monkeypatch):
    seen = {}

    async def fake_multi(queries, source, limit):
        seen["queries"] = queries
        return []

    monkeypatch.setattr(hunter, "multi_public_search", fake_multi)
    search = {"query": "confeitaria", "location": "Campinas", "sources": ["instagram"], "result_limit": 10}
    hunter._LEARNED_TERMS.set({"instagram": ["decorados", "encomendas"]})
    try:
        asyncio.run(hunter.web_search_cities(search, "instagram", 10))
    finally:
        hunter._LEARNED_TERMS.set(None)
    assert seen["queries"][-1].endswith("decorados encomendas")
    assert not any("contato telefone site" in query for query in seen["queries"])


def test_vault_note_shows_tools_and_words_without_client_data():
    note = tools_note({"tools": [{"source": "instagram", "tool": "serpapi", "runs": 10, "candidates": 40, "kept": 12,
                                  "kept_only": 3, "skipped": 2}],
                       "terms": [{"source": "instagram", "niche": "confeitaria", "term": "decorados", "profiles": 5}]})
    assert "SerpAPI (Google) (paga)" in note and "| 10 | 40 | 12 | 3 | 2 |" in note and "decorados (5)" in note
