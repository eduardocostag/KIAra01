"""Second look at Maps panels that timed out, social links from sites, and no site reading spent on repeats."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from kiara_api import cdp_maps, hunter
from kiara_api.hunter import SearchCreate, execute_research
from kiara_api.hunter_crm import _hunter_metadata
from kiara_api.hunter_research import extract_contacts, maps_detail_result, social_profile_links


def place(name, loaded=True, phone="(51) 99988-7766"):
    item = {"title": name, "url": f"https://www.google.com/maps/place/{name}/data=!1s{name}"}
    detail = {"title": name, "category": "Academia", "loaded": True, "website": None, "website_button": False,
              "phone": phone, "address": "Rua das Flores, 10 - Centro, Lajeado - RS", "links": []} if loaded else {}
    return maps_detail_result(item, detail)


def test_social_profiles_come_from_links_but_not_share_buttons_or_posts():
    links = ["https://www.facebook.com/sharer.php?u=x", "https://instagram.com/p/Cxyz/", "https://www.instagram.com/academiaforte/",
             "https://pt-br.facebook.com/academiaforte", "https://www.instagram.com/explore/"]
    assert social_profile_links(links) == {"instagram_url": "https://www.instagram.com/academiaforte/",
                                           "facebook_url": "https://www.facebook.com/academiaforte"}
    assert social_profile_links(["https://www.facebook.com/profile.php?id=1234"]) == {"facebook_url": "https://www.facebook.com/profile.php?id=1234"}
    assert social_profile_links(["https://www.instagram.com/reel/abc/", "https://www.facebook.com/plugins/page.php"]) == {}
    contacts = extract_contacts("Fale conosco", ["https://www.instagram.com/academiaforte"])
    assert contacts["instagram_url"] == "https://www.instagram.com/academiaforte/"


def test_social_profile_reaches_the_crm_metadata():
    result = {"source": "google_maps", "url": "https://www.google.com/maps/place/x", "title": "X",
              "public_data": {"instagram_url": "https://www.instagram.com/academiaforte/", "facebook_url": "https://evil.example/x"}}
    metadata = _hunter_metadata({"id": "s", "query": "academia"}, result)
    assert metadata["instagram_url"] == "https://www.instagram.com/academiaforte/" and "facebook_url" not in metadata


def test_timed_out_panels_get_a_second_look_and_count(monkeypatch):
    first = [place("Forte"), place("Lenta", loaded=False), place("Devagar", loaded=False)]
    assert [row["public_data"]["detail_inspected"] for row in first] == [True, False, False]
    looked = []

    async def maps(_query, _limit):
        return [dict(row, public_data=dict(row["public_data"])) for row in first]

    async def read_panels(_endpoint, items, _script, to_result, **_kwargs):
        looked.extend(item["title"] for item in items)
        return [to_result(item, {"title": item["title"], "category": "Academia", "loaded": True, "website": None,
                                 "website_button": False, "phone": "(51) 99911-2233",
                                 "address": "Rua B, 20 - Centro, Lajeado - RS", "links": []}) for item in items]

    async def enrich(_rows):
        return None

    monkeypatch.setattr(hunter, "maps_search", maps)
    monkeypatch.setattr(hunter, "enrich_results", enrich)
    monkeypatch.setattr(hunter, "_obscura_connection", lambda: ("wss://browser.test/cdp", {}))
    monkeypatch.setattr(cdp_maps, "read_panels", read_panels)
    search = SearchCreate(market="b2b", query="academia", location="Lajeado", sources=["google_maps"], result_limit=5).model_dump()
    outcome = asyncio.run(execute_research(search))
    assert looked == ["Lenta", "Devagar"]
    assert {row["title"] for row in outcome["results"]} == {"Forte", "Lenta", "Devagar"}
    assert all(row["public_data"]["detail_inspected"] is True for row in outcome["results"])


def test_no_second_look_without_time(monkeypatch):
    called = []

    async def read_panels(*_args, **_kwargs):
        called.append(1)
        return []

    monkeypatch.setattr(hunter, "_obscura_connection", lambda: ("wss://browser.test/cdp", {}))
    monkeypatch.setattr(cdp_maps, "read_panels", read_panels)
    assert asyncio.run(hunter.recheck_maps_panels([place("Lenta", loaded=False)], budget=5)) == 0
    assert called == []


def test_repeats_are_dropped_before_reading_sites(monkeypatch):
    known_row, new_row = place("Antiga", phone="(51) 98877-6655"), place("Nova")
    for row in (known_row, new_row):
        row["public_data"]["website_url"] = f"https://{row['title'].lower()}.example/"
    enriched = []

    async def maps(_query, _limit):
        return [known_row, new_row]

    async def enrich(rows):
        enriched.extend(row["title"] for row in rows)

    monkeypatch.setattr(hunter, "maps_search", maps)
    monkeypatch.setattr(hunter, "enrich_results", enrich)
    search = SearchCreate(market="b2b", query="academia", location="Lajeado", sources=["google_maps"], result_limit=5).model_dump()
    outcome = asyncio.run(execute_research(search, known={"phone:51988776655"}))
    assert enriched == ["Nova"]
    assert any("já tinha encontrado" in warning for warning in outcome["warnings"])


def test_google_block_pauses_maps_reading(monkeypatch):
    import time

    monkeypatch.setattr(cdp_maps, "_blocked_until", time.monotonic() + 60)
    monkeypatch.setattr(hunter, "_obscura_connection", lambda: ("wss://browser.test/cdp", {}))
    assert cdp_maps.maps_paused()
    assert asyncio.run(hunter.recheck_maps_panels([place("Lenta", loaded=False)], budget=60)) == 0
    try:
        asyncio.run(cdp_maps.read_maps("wss://browser.test/cdp", "https://maps.test", 5, "", maps_detail_result))
    except cdp_maps.CdpError as error:
        assert str(error) == "maps_rate_limited"
    else:
        raise AssertionError("expected a pause")
