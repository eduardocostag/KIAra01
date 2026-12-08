"""Google Maps listings through DataForSEO (the provider is faked; nothing is called)."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from kiara_api import hunter
from kiara_api.hunter import dataforseo_maps_search, dataforseo_place, maps_search


def item(n, **extra):
    return {"type": "maps_search", "title": f"Oficina {n}", "address": f"Rua {n}, 10 - Centro, Caxias do Sul - RS",
            "phone": f"+55 54 3222-00{n:02d}", "url": f"https://oficina{n}.com.br/", "domain": f"oficina{n}.com.br",
            "rating": {"value": 4.6, "votes_count": 120}, "category": "Oficina mecânica",
            "place_id": f"ChIJ{n}", "cid": f"1234{n}", "feature_id": f"0x951e:0x{n:04x}", "is_claimed": n % 2 == 0, **extra}


def answer(items, status=20000):
    return {"status_code": 20000, "tasks": [{"status_code": status, "result": [{"items": items}]}]}


def test_listing_becomes_a_confirmed_maps_row():
    row = dataforseo_place(item(3))
    data = row["public_data"]
    assert row["source"] == "google_maps" and row["url"] == "https://maps.google.com/?cid=12343"
    assert data["place_id"] == "0x951e:0x0003" and data["detail_inspected"] is True
    assert data["phone"] and "54" in data["phone"] and data["website_url"] == "https://oficina3.com.br/"
    assert data["rating"] == 4.6 and data["user_rating_count"] == 120 and data["listing_claimed"] is False
    assert dataforseo_place({"type": "maps_paid_item", "title": "Anúncio"}) is None
    assert dataforseo_place({"type": "maps_search", "title": "Sem id"}) is None


def test_search_sends_the_query_and_reads_items(monkeypatch):
    sent = {}

    def post(url, headers, body):
        sent.update(url=url, auth=headers["Authorization"], body=body)
        return answer([item(1), {"type": "maps_paid_item"}, item(2)])

    monkeypatch.setenv("DATAFORSEO_LOGIN", "login")
    monkeypatch.setenv("DATAFORSEO_PASSWORD", "senha")
    monkeypatch.setattr(hunter, "_post_json", post)
    rows = asyncio.run(dataforseo_maps_search("oficina mecânica Caxias do Sul, RS", 15))
    assert [row["title"] for row in rows] == ["Oficina 1", "Oficina 2"]
    assert sent["auth"].startswith("Basic ") and sent["body"][0]["keyword"] == "oficina mecânica Caxias do Sul, RS"
    assert sent["body"][0]["location_name"] == "Brazil" and sent["body"][0]["language_code"] == "pt"


def test_provider_errors_raise(monkeypatch):
    monkeypatch.setenv("DATAFORSEO_LOGIN", "login")
    monkeypatch.setenv("DATAFORSEO_PASSWORD", "senha")
    monkeypatch.setattr(hunter, "_post_json", lambda *_: answer([], status=40200))
    try:
        asyncio.run(dataforseo_maps_search("x", 5))
    except RuntimeError as error:
        assert str(error) == "dataforseo_failed"
    else:
        raise AssertionError("expected a failure")
    monkeypatch.delenv("DATAFORSEO_LOGIN")
    try:
        asyncio.run(dataforseo_maps_search("x", 5))
    except RuntimeError as error:
        assert str(error) == "dataforseo_not_configured"


def test_enough_new_listings_skip_the_browser_and_known_ones_do_not_count(monkeypatch):
    monkeypatch.setenv("DATAFORSEO_LOGIN", "login")
    monkeypatch.setenv("DATAFORSEO_PASSWORD", "senha")
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    monkeypatch.setattr(hunter, "_post_json", lambda *_: answer([item(n) for n in range(1, 7)]))
    browser_calls = []

    async def browser(query, limit, unverified):
        browser_calls.append(limit)
        return []

    monkeypatch.setattr(hunter, "_maps_browser_search", browser)
    rows = asyncio.run(maps_search("oficina Caxias do Sul", 5))
    assert len(rows) == 5 and browser_calls == []

    token = hunter._KNOWN_PLACES.set(frozenset({"place:0x951e:0x0001", "place:0x951e:0x0002"}))
    try:
        rows = asyncio.run(maps_search("oficina Caxias do Sul", 5))
    finally:
        hunter._KNOWN_PLACES.reset(token)
    assert len(rows) == 4 and browser_calls == [5]  # only 4 new: the browser is asked for the rest
    assert all(row["public_data"]["place_id"] not in {"0x951e:0x0001", "0x951e:0x0002"} for row in rows)


def test_without_credentials_nothing_changes(monkeypatch):
    monkeypatch.delenv("DATAFORSEO_LOGIN", raising=False)
    monkeypatch.delenv("DATAFORSEO_PASSWORD", raising=False)
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    monkeypatch.setattr(hunter, "_post_json", lambda *_: (_ for _ in ()).throw(AssertionError("must not call")))

    async def browser(query, limit, unverified):
        return [dataforseo_place(item(9))]

    monkeypatch.setattr(hunter, "_maps_browser_search", browser)
    assert len(asyncio.run(maps_search("oficina", 5))) == 1
