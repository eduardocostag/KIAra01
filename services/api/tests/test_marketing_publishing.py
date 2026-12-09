from datetime import UTC, datetime, timedelta

import pytest

from kiara_api import marketing_publishing as mp
from kiara_api.whatsapp_cloud import GraphError


class FakeGraph:
    """Records Graph calls and answers like Meta; `video_status` drives the processing state of video containers."""

    def __init__(self, video_status="FINISHED", fail=None):
        self.calls, self.video_status, self.fail, self.counter = [], video_status, fail or {}, 0

    def __call__(self, method, path, *, version, token=None, params=None, body=None, timeout=20):
        self.calls.append((method, path, token, dict(params or {}), dict(body or {})))
        if path in self.fail:
            raise GraphError(400, self.fail[path][0], self.fail[path][1])
        self.counter += 1
        if method == "GET" and path.endswith("/accounts"):
            return {"data": [{"id": "111", "name": "Padaria Sol", "instagram_business_account": {"id": "999", "username": "padariasol"}},
                             {"id": "222", "name": "Sem Insta"}]}
        if method == "GET" and (params or {}).get("fields") == "access_token":
            return {"access_token": f"page-token-{path}"}
        if method == "GET" and (params or {}).get("fields") == "status_code":
            return {"status_code": self.video_status}
        if method == "GET" and (params or {}).get("fields") == "permalink":
            return {"permalink": f"https://instagram.com/p/{path}"}
        if method == "GET" and (params or {}).get("fields") == "permalink_url":
            return {"permalink_url": f"https://facebook.com/{path}"}
        if path.endswith("/photos"):
            return {"id": f"photo{self.counter}", "post_id": f"111_{self.counter}"}
        return {"id": f"id{self.counter}"}


IMG = {"url": "https://x.supabase.co/a.jpg", "type": "image"}
VID = {"url": "https://x.supabase.co/a.mp4", "type": "video"}


def meta(graph, secret=""):
    return mp.MetaClient("tok", secret, graph=graph)


def test_instagram_photo_publishes_in_one_step_with_proof():
    graph = FakeGraph()
    state = mp.advance_instagram(meta(graph, "abc123"), "999", "post", [IMG], "Oi", {})
    assert state["state"] == "done" and state["permalink"].startswith("https://instagram.com/p/")
    create = graph.calls[0]
    assert create[1] == "999/media" and create[4] == {"image_url": IMG["url"], "caption": "Oi"}
    assert all("appsecret_proof" in call[3] for call in graph.calls)
    assert graph.calls[1][1] == "999/media_publish"


def test_carousel_reels_and_stories_shapes():
    graph = FakeGraph()
    mp.advance_instagram(meta(graph), "999", "post", [IMG, IMG, VID], "C", {})
    bodies = [call[4] for call in graph.calls if call[1] == "999/media"]
    assert bodies[0]["is_carousel_item"] and bodies[2]["media_type"] == "VIDEO"
    assert bodies[3]["media_type"] == "CAROUSEL" and bodies[3]["children"].count(",") == 2
    graph = FakeGraph()
    mp.advance_instagram(meta(graph), "999", "reels", [VID], "R", {})
    assert graph.calls[0][4]["media_type"] == "REELS" and graph.calls[0][4]["share_to_feed"] is True
    graph = FakeGraph()
    mp.advance_instagram(meta(graph), "999", "stories", [IMG], "", {})
    assert graph.calls[0][4] == {"media_type": "STORIES", "image_url": IMG["url"]}


def test_video_waits_while_meta_processes_then_publishes():
    graph = FakeGraph(video_status="IN_PROGRESS")
    state = mp.advance_instagram(meta(graph), "999", "reels", [VID], "R", {})
    assert state["state"] == "waiting" and state["container"]
    created = len([call for call in graph.calls if call[1] == "999/media"])
    graph.video_status = "FINISHED"
    state = mp.advance_instagram(meta(graph), "999", "reels", [VID], "R", state)
    assert state["state"] == "done"
    assert len([call for call in graph.calls if call[1] == "999/media"]) == created  # the container is not created twice
    old = {"container": "c1", "started": (datetime.now(UTC) - timedelta(hours=1)).isoformat()}
    graph.video_status = "IN_PROGRESS"
    with pytest.raises(mp.PublishError):
        mp.advance_instagram(meta(graph), "999", "reels", [VID], "R", old)


def test_facebook_uses_the_page_token_and_attaches_several_photos():
    graph = FakeGraph()
    state = mp.advance_facebook(meta(graph), "111", [IMG, IMG], "Legenda", {})
    assert state["state"] == "done"
    feed = [call for call in graph.calls if call[1] == "111/feed"][0]
    assert feed[2] == "page-token-111" and len(feed[4]["attached_media"]) == 2
    assert all(call[4].get("published") is False for call in graph.calls if call[1] == "111/photos")
    graph = FakeGraph()
    mp.advance_facebook(meta(graph), "111", [], "Só texto", {})
    assert [call[1] for call in graph.calls if call[0] == "POST"] == ["111/feed"]
    with pytest.raises(mp.PublishError):
        mp.advance_facebook(meta(FakeGraph()), "111", [], "  ", {})


def test_advance_post_keeps_what_worked_and_explains_the_failure():
    graph = FakeGraph(fail={"999/media": (10, "Application does not have permission")})
    item = {"kind": "post", "caption": "Oi", "media": [IMG], "publish_targets": ["instagram", "facebook"], "publish_result": {}}
    status, result, error = mp.advance_post(meta(graph), item, {"ig_user_id": "999", "fb_page_id": "111"})
    assert status == "failed" and result["facebook"]["state"] == "done" and "permissão" in error and "Instagram" in error
    graph.fail = {}
    status, result, error = mp.advance_post(meta(graph), {**item, "publish_result": result}, {"ig_user_id": "999", "fb_page_id": "111"})
    assert status == "published" and error == ""
    assert not any(call[1].startswith("111/") and call[0] == "POST" for call in graph.calls[-4:])  # Facebook not posted twice
    status, _, error = mp.advance_post(meta(FakeGraph()), item, {"ig_user_id": "", "fb_page_id": "111"})
    assert status == "failed" and "Instagram ligada" in error


def test_accounts_lists_pages_with_their_instagram():
    accounts = meta(FakeGraph()).accounts()
    assert accounts[0] == {"page_id": "111", "page_name": "Padaria Sol", "ig_user_id": "999", "ig_username": "padariasol", "ig_picture": ""}
    assert accounts[1]["ig_user_id"] == ""


def test_friendly_errors():
    assert "expirou" in mp.friendly_meta_error(GraphError(400, 190, "Error validating access token: Session has expired"))
    assert "proporção" in mp.friendly_meta_error(GraphError(400, 36003, "aspect ratio"))
    assert mp.friendly_meta_error(GraphError(400, 1, "Algo")).startswith("A Meta respondeu")


def test_check_publishing_rules():
    from uuid import uuid4

    from kiara_api.http.errors import ApiError
    from kiara_api.marketing import DeliverableInput, check_publishing
    when = datetime.now(UTC) + timedelta(days=1)
    good = DeliverableInput(client_id=uuid4(), title="Post", media=[IMG], publish_at=when, publish_targets=["instagram"], publish_enabled=True)
    check_publishing(good, {"ig_user_id": "999", "fb_page_id": ""})
    # Accounts without the Meta API can still be scheduled: they become "pronto para postar" (assisted).
    check_publishing(good, {"ig_user_id": "", "fb_page_id": ""})
    check_publishing(good.model_copy(update={"publish_targets": ["facebook"]}), {"ig_user_id": "999", "fb_page_id": ""})
    for data, client in [(good.model_copy(update={"media": []}), {"ig_user_id": "999"}),
                         (good.model_copy(update={"publish_targets": []}), {"ig_user_id": "999"}),
                         (good.model_copy(update={"kind": "stories", "media": [IMG, IMG]}), {"ig_user_id": "999"})]:
        with pytest.raises(ApiError):
            check_publishing(data, client)


def test_link_target_only_keeps_real_network_links():
    from kiara_api.marketing import link_target
    assert link_target("https://www.instagram.com/p/abc/") == {"instagram"}
    assert link_target("https://m.facebook.com/story.php?id=1") == {"facebook"}
    assert link_target("https://evil.example/instagram.com") == set()


class _Rows:
    def __init__(self, row): self.row = row
    async def fetchone(self): return self.row


class _Connection:
    def __init__(self, row): self.row = row
    async def execute(self, *_args): return _Rows(self.row)


class _Postgres:
    def __init__(self, row): self.row = row
    def _transaction(self, _org):
        connection = _Connection(self.row)

        class _Context:
            async def __aenter__(self): return connection
            async def __aexit__(self, *_exc): return False
        return _Context()


class _Vault:
    def __init__(self, credentials): self.credentials = credentials
    async def credentials_for(self, *_args): return self.credentials


@pytest.mark.parametrize("credentials,ig_user_id", [(None, "999"), ({"access_token": "t"}, "")])
def test_post_without_meta_api_becomes_ready_to_post(credentials, ig_user_id):
    import asyncio
    from uuid import uuid4
    item = {"id": "x", "title": "Post", "client_name": "Padaria", "publish_status": "scheduled", "status": "approved", "require_approval": True, "publish_result": {},
            "publish_targets": ["instagram"], "ig_user_id": ig_user_id, "fb_page_id": ""}
    service = mp.PublishingService(_Postgres(item), _Vault(credentials))
    calls = []

    async def record(*args): calls.append(args)
    service._set, service._drop_job = record, record
    result = asyncio.run(service.run_one(str(uuid4()), uuid4()))
    assert result == {"status": "ready"} and calls[0][2] == "ready"


def test_one_click_meta_turns_the_code_into_the_company_token(monkeypatch):
    import asyncio

    from kiara_api.http.errors import ApiError

    class Vault:
        def __init__(self): self.saved = {}
        async def credentials_for(self, *_args): return None
        async def save(self, org, provider, credentials): self.saved[(org, provider)] = credentials

    class Graph(FakeGraph):
        def __call__(self, method, path, *, version, token=None, params=None, body=None, timeout=20):
            if path == "oauth/access_token":
                self.calls.append((method, path, token, dict(params or {}), {}))
                return {"access_token": "EAAbusiness-token-0123456789"}
            if path == "me":
                return {"id": "77", "name": "Padaria Sol"}
            return super().__call__(method, path, version=version, token=token, params=params, body=body, timeout=timeout)

    vault, graph = Vault(), Graph()
    service = mp.PublishingService(None, vault, graph=graph)
    for name in ("META_APP_ID", "META_APP_SECRET", "META_SOCIAL_CONFIG_ID"):
        monkeypatch.delenv(name, raising=False)
    assert mp.oauth_public() is None
    with pytest.raises(ApiError):  # without Kiara's app the one click is not offered
        asyncio.run(service.connect_oauth("org", mp.MetaOAuthInput(code="code-from-meta")))

    monkeypatch.setenv("META_APP_ID", "123456")
    monkeypatch.setenv("META_APP_SECRET", "A" * 32)
    monkeypatch.setenv("META_SOCIAL_CONFIG_ID", "987654")
    assert mp.oauth_public() == {"app_id": "123456", "config_id": "987654", "graph_version": "v23.0"}
    result = asyncio.run(service.connect_oauth("org", mp.MetaOAuthInput(code="code-from-meta")))
    exchange = [call for call in graph.calls if call[1] == "oauth/access_token"][0]
    assert exchange[3] == {"client_id": "123456", "client_secret": "A" * 32, "code": "code-from-meta"}
    saved = vault.saved[("org", "meta_publishing")]
    assert saved["access_token"] == "EAAbusiness-token-0123456789" and saved["app_secret"] == "a" * 32
    assert result["connected"] and result["accounts"][0]["ig_username"] == "padariasol"
