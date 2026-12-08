import asyncio

from kiara_api import hunter
from kiara_api.hunter import _PublicIndexParser, public_search, serpapi_search

_DDG = """
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.instagram.com%2Fdocesdalua%2F">Doces da Lua (@docesdalua)</a>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.instagram.com%2Fdocesdalua%2F">1,284 Followers - <b>Confeitaria</b> em Campinas | Encomendas</a>
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fblog.example%2Fpost">Um blog qualquer</a>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fblog.example%2Fpost">Texto do blog que não é bio</a>
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.instagram.com%2Fbolosdosol%2F">Bolos do Sol</a>
"""


def test_free_index_keeps_the_bio_excerpt_of_each_profile_and_never_borrows_another():
    parser = _PublicIndexParser("instagram", 10)
    parser.feed(_DDG)
    assert [row["url"] for row in parser.rows] == ["https://www.instagram.com/docesdalua/", "https://www.instagram.com/bolosdosol/"]
    assert parser.rows[0]["summary"] .startswith("1,284 Followers - Confeitaria em Campinas")
    assert parser.rows[1]["summary"] == ""  # the blog's text never lands on the next profile


def test_serpapi_is_skipped_without_key_and_outside_social_sources(monkeypatch):
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    try:
        asyncio.run(serpapi_search("confeitaria", "instagram", 5))
        raise AssertionError("expected not configured")
    except RuntimeError as exc:
        assert str(exc) == "serpapi_not_configured"
    monkeypatch.setenv("SERPAPI_API_KEY", "test-key")
    try:
        asyncio.run(serpapi_search("confeitaria", "web", 5))
        raise AssertionError("expected social only")
    except RuntimeError as exc:
        assert str(exc) == "serpapi_social_only"


def test_serpapi_results_join_instagram_discovery_with_their_snippets(monkeypatch):
    seen = {}

    def fake_read(query):
        seen["query"] = query
        return {"organic_results": [
            {"link": "https://www.instagram.com/docesdalua/", "title": "Doces da Lua", "snippet": "Confeitaria em Campinas"},
            {"link": "https://www.instagram.com/p/abc123/", "title": "post", "snippet": "um post"},
            {"link": "javascript:alert(1)", "title": "x"},
        ]}

    monkeypatch.setenv("SERPAPI_API_KEY", "test-key")
    monkeypatch.setattr(hunter, "_read_serpapi", fake_read)
    rows = asyncio.run(public_search("confeitaria Campinas", "instagram", 10))
    assert seen["query"].startswith("site:instagram.com")
    profile = [row for row in rows if row["url"] == "https://www.instagram.com/docesdalua/"]
    assert profile and profile[0]["summary"] == "Confeitaria em Campinas" and profile[0]["discovered_by"] == "serpapi"


def test_serpapi_error_reply_is_a_skipped_provider(monkeypatch):
    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, _):
            return b'{"error": "Your account has run out of searches."}'

    class Opener:
        def open(self, *_args, **_kwargs):
            return Reply()

    monkeypatch.setenv("SERPAPI_API_KEY", "test-key")
    monkeypatch.setattr(hunter, "build_opener", lambda *a: Opener())
    try:
        asyncio.run(serpapi_search("confeitaria", "instagram", 5))
        raise AssertionError("expected failure")
    except RuntimeError as exc:
        assert str(exc) == "serpapi_failed"
