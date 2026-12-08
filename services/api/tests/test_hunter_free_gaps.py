"""Free fixes for weak spots measured on 2026-12-07: known Maps places skipped before their panel is opened,
a web backup while Google pauses Maps, and own-site contacts kept for Instagram profiles found on that site."""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from kiara_api import cdp_maps, hunter
from kiara_api.hunter import SearchCreate, execute_research, known_place, website_social_search

PLACE = "https://www.google.com/maps/place/Oficina+X/data=!4m7!3m6!1s0x951c:0xabc123!8m2"


def test_known_places_are_recognised_from_the_list_link():
    token = hunter._KNOWN_PLACES.set(frozenset({"place:0x951c:0xabc123"}))
    try:
        assert known_place({"url": PLACE})
        assert not known_place({"url": PLACE.replace("abc123", "def456")})
        assert not known_place({"url": "https://www.google.com/maps/place/Sem+id"})
    finally:
        hunter._KNOWN_PLACES.reset(token)
    assert not known_place({"url": PLACE})  # outside a search nothing is skipped


def test_search_publishes_the_known_places_for_the_maps_reader(monkeypatch):
    seen = []

    async def maps(_search, _limit):
        seen.append(known_place({"url": PLACE}))
        return []

    monkeypatch.setattr(hunter, "maps_search_cities", maps)
    search = SearchCreate(market="b2b", query="oficina mecânica", location="Caxias do Sul, RS",
                          sources=["google_maps"], result_limit=5).model_dump()
    asyncio.run(execute_research(search, {"place:0x951c:0xabc123", "phone:54999990000"}))
    assert seen == [True]


def site_row(name, url):
    return {"source": "web", "title": name, "url": url, "summary": "", "public_data": {}}


def test_profile_found_on_the_business_own_site_keeps_its_contacts(monkeypatch):
    pages = {
        "https://kitutes.com.br/": ("Kitutes Panificadora. Telefone: (41) 3333-4444 contato@kitutes.com.br",
                                     ["https://www.instagram.com/kitutespanificadora/"]),
        "https://guia.com.br/docerias": ("As 23 melhores docerias. Telefone: (41) 3000-0000",
                                         ["https://www.instagram.com/damarate/", "https://www.instagram.com/piegel/"]),
    }

    async def exa(_query, _source, _limit):
        return [site_row("Kitutes Panificadora e Confeitaria", "https://kitutes.com.br/"),
                site_row("Guia: as 23 melhores docerias", "https://guia.com.br/docerias")]

    monkeypatch.setattr(hunter, "exa_search", exa)
    monkeypatch.setattr(hunter, "_fetch_public_page", lambda url: (*pages[url], "test"))
    rows = {row["url"]: row for row in asyncio.run(website_social_search("confeitaria Curitiba", "instagram", 10))}
    own = rows["https://www.instagram.com/kitutespanificadora/"]
    assert own["title"] == "Kitutes Panificadora e Confeitaria"
    data = own["public_data"]
    assert data["website_url"] == "https://kitutes.com.br/" and data["site_owned_profile"] is True
    assert "4133334444" in data["phone"].replace("+55", "") and data["email"] == "contato@kitutes.com.br"
    listed = rows["https://www.instagram.com/damarate/"]
    assert listed["title"] == "@damarate"  # never the guide's title
    assert "phone" not in listed["public_data"] and "website_url" not in listed["public_data"]


def test_web_backup_when_google_pauses_maps(monkeypatch):
    async def maps(_search, _limit):
        cdp_maps._note_block()
        raise RuntimeError("maps_rate_limited")

    asked = []

    async def web(_search, source, _limit):
        asked.append(source)
        return []

    monkeypatch.setattr(hunter, "maps_search_cities", maps)
    monkeypatch.setattr(hunter, "web_search_cities", web)
    monkeypatch.setattr(cdp_maps, "_blocked_until", 0.0)
    search = SearchCreate(market="b2b", query="oficina mecânica", location="Caxias do Sul, RS",
                          sources=["google_maps"], result_limit=5).model_dump()
    try:
        outcome = asyncio.run(execute_research(search))
    finally:
        cdp_maps._blocked_until = 0.0
    assert asked == ["web"]
    assert any("busquei também nos sites das empresas" in warning for warning in outcome["warnings"])
    assert time.monotonic() > cdp_maps._blocked_until
