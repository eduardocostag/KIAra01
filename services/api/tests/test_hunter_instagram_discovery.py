"""Instagram as a lead source through Meta's official Business Discovery API (Meta is faked; nothing is sent)."""
import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from kiara_api import hunter
from kiara_api.hunter import SearchCreate, apply_instagram_profile, execute_research
from kiara_api.hunter_research import lead_requirement_gaps
from kiara_api.instagram_discovery import InstagramDiscovery, profile_facts
from kiara_api.marketing_publishing import PROVIDER

RECENT = (datetime.now(UTC) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S+0000")
PROFILES = {
    "docesdaana": {"username": "docesdaana", "name": "Doces da Ana | Confeitaria em Curitiba",
                   "biography": "Bolos e doces finos 🎂 Encomendas pelo WhatsApp (41) 99876-5432", "website": "https://linktr.ee/docesdaana",
                   "followers_count": 3200, "media_count": 410, "media": {"data": [{"timestamp": RECENT}]}},
    "bolosdolu": {"username": "bolosdolu", "name": "Bolos da Lu", "biography": "Confeitaria artesanal",
                  "website": "https://wa.me/5541991112222", "followers_count": 800, "media_count": 90, "media": {"data": []}},
}


def candidate(handle):
    return {"source": "instagram", "title": f"{handle} • Instagram", "url": f"https://www.instagram.com/{handle}/",
            "summary": "", "public_data": {"source_url": f"https://www.instagram.com/{handle}/"}}


def test_profile_facts_read_activity():
    facts = profile_facts(PROFILES["docesdaana"])
    assert facts["followers_count"] == 3200 and facts["days_since_post"] <= 3 and facts["bio_link"].startswith("https://linktr.ee")


def test_official_profile_brings_contact_site_and_signals():
    row = candidate("docesdaana")
    row["public_data"]["profile_handle"] = "docesdaana"
    apply_instagram_profile(row, PROFILES["docesdaana"])
    data = row["public_data"]
    assert data["phone"] == "41998765432" and data["website_url"] == "https://linktr.ee/docesdaana"
    assert data["official_profile"] is True and data["bio_status"] == "verified_public_profile"
    assert "Postou nesta semana" in data["profile_signals"] and row["title"].startswith("Doces da Ana")
    other = candidate("bolosdolu")
    other["public_data"]["profile_handle"] = "bolosdolu"
    apply_instagram_profile(other, PROFILES["bolosdolu"])
    assert other["public_data"]["whatsapp_url"] and not other["public_data"].get("website_url")


def test_official_profile_counts_as_a_way_to_reach_the_business():
    row = candidate("semcontato")
    row["public_data"].update({"profile_handle": "semcontato"})
    apply_instagram_profile(row, {"username": "semcontato", "name": "Confeitaria X Curitiba", "biography": "Doces"})
    search = {"query": "confeitaria", "location": "Curitiba, PR"}
    assert "phone_or_whatsapp" not in lead_requirement_gaps(row, search)
    public_only = candidate("publico")
    public_only["public_data"].update({"profile_handle": "publico", "bio_status": "verified_public_profile", "profile_bio": "Doces"})
    assert "phone_or_whatsapp" in lead_requirement_gaps(public_only, search)


def test_search_uses_the_official_lookup(monkeypatch):
    asked = []

    async def lookup(handle):
        asked.append(handle)
        return PROFILES.get(handle)

    async def web(_search, _source, _limit):
        return [candidate("docesdaana"), candidate("perfilpessoal")]

    async def enrich(_rows):
        return None

    async def nobody(_results, lookup=None):
        return 0

    monkeypatch.setattr(hunter, "web_search_cities", web)
    monkeypatch.setattr(hunter, "enrich_results", enrich)
    monkeypatch.setattr(hunter, "identify_decision_makers", nobody)
    monkeypatch.setattr(hunter, "_read_public_instagram_bio", lambda _url: "")
    search = SearchCreate(market="b2b", query="confeitaria", location="Curitiba, PR", sources=["instagram"], result_limit=5).model_dump()
    outcome = asyncio.run(execute_research(search, None, lookup))
    assert sorted(asked) == ["docesdaana", "perfilpessoal"]
    found = {row["public_data"].get("profile_handle"): row for row in outcome["results"]}
    assert "docesdaana" in found
    lead = found["docesdaana"]["public_data"]
    assert lead["lead_tier"] == "confirmed" and lead["phone"] == "+5541998765432"
    assert "Postou nesta semana" in lead["temperature_reasons"]


class Vault:
    def __init__(self, credentials):
        self.credentials = credentials

    async def credentials_for(self, _org, provider):
        return self.credentials if provider == PROVIDER else None


def test_lookup_goes_through_the_connected_instagram_and_stops_when_refused():
    calls = []

    def graph(method, path, **kwargs):
        calls.append((method, path, (kwargs.get("params") or {}).get("fields", "")))
        if path == "me/accounts":
            return {"data": [{"id": "1", "name": "Kiara", "instagram_business_account": {"id": "17841", "username": "kiara"}}]}
        if "docesdaana" in (kwargs.get("params") or {}).get("fields", ""):
            return {"business_discovery": PROFILES["docesdaana"]}
        from kiara_api.whatsapp_cloud import GraphError
        raise GraphError(400, 10, "permission")

    discovery = InstagramDiscovery(Vault({"access_token": "EAAtoken"}), graph=graph)
    lookup = asyncio.run(discovery.for_organization("org"))
    assert asyncio.run(lookup("docesdaana"))["followers_count"] == 3200
    assert calls[-1][1] == "17841" and "business_discovery.username(docesdaana)" in calls[-1][2]
    assert asyncio.run(lookup("outro")) is None
    before = len(calls)
    assert asyncio.run(lookup("maisum")) is None and len(calls) == before  # refused: no more calls this search
    assert asyncio.run(InstagramDiscovery(Vault(None)).for_organization("org")) is None


class SplitVault:
    def __init__(self, by_org):
        self.by_org = by_org

    async def credentials_for(self, org, provider):
        return self.by_org.get(org) if provider == PROVIDER else None


def test_subscriber_without_meta_uses_kiaras_platform_account():
    seen = []

    def graph(method, path, **kwargs):
        seen.append(kwargs.get("token"))
        if path == "me/accounts":
            return {"data": [{"id": "1", "name": "Kiara", "instagram_business_account": {"id": "17841", "username": "kiara"}}]}
        return {"business_discovery": PROFILES["docesdaana"]}

    async def platform():
        return ["admin-org"]

    vault = SplitVault({"admin-org": {"access_token": "EAAkiara"}, "own-org": {"access_token": "EAAown"}})
    discovery = InstagramDiscovery(vault, graph=graph, platform_organizations=platform)
    lookup = asyncio.run(discovery.for_organization("client-org"))
    assert asyncio.run(lookup("docesdaana"))["username"] == "docesdaana" and set(seen) == {"EAAkiara"}
    seen.clear()
    own = asyncio.run(discovery.for_organization("own-org"))
    asyncio.run(own("docesdaana"))
    assert set(seen) == {"EAAown"}  # a workspace with its own connection keeps using it
    assert asyncio.run(InstagramDiscovery(SplitVault({}), graph=graph, platform_organizations=platform).for_organization("x")) is None
