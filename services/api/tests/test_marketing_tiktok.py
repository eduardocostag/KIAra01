"""KIARA Marketing → TikTok: login, token refresh, video upload and status, with TikTok's API faked (nothing is sent)."""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from kiara_api import marketing_tiktok as tt
from kiara_api.http.errors import ApiError
from kiara_api.marketing_publishing import advance_post

VIDEO = b"\x00\x00\x00\x18ftypmp42" + b"x" * 2000


class FakeTikTok:
    def __init__(self, statuses=("PROCESSING_UPLOAD", "PUBLISH_COMPLETE"), init_error=None, options=("SELF_ONLY", "PUBLIC_TO_EVERYONE")):
        self.calls, self.statuses, self.init_error, self.options = [], list(statuses), init_error, list(options)

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        ok = {"error": {"code": "ok", "message": ""}}
        if url.startswith("https://storage.test/"):
            return 200, VIDEO
        if url.endswith("/creator_info/query/"):
            return 200, {**ok, "data": {"privacy_level_options": self.options, "creator_username": "kiara"}}
        if url.endswith("/video/init/"):
            if self.init_error:
                return 403, {"error": {"code": self.init_error, "message": "nope"}}
            return 200, {**ok, "data": {"publish_id": "v_pub_1", "upload_url": "https://upload.tiktok.test/x"}}
        if url.startswith("https://upload.tiktok.test/"):
            return 201, {}
        if url.endswith("/status/fetch/"):
            status = self.statuses.pop(0) if self.statuses else "PUBLISH_COMPLETE"
            return 200, {**ok, "data": {"status": status, "publicaly_available_post_id": [7300000000000000001] if status == "PUBLISH_COMPLETE" else []}}
        if url.endswith("/oauth/token/"):
            return 200, {"access_token": "act.new", "refresh_token": "rft.new", "expires_in": 86400, "scope": "user.info.basic,video.publish", "open_id": "o1"}
        if "/user/info/" in url:
            return 200, {**ok, "data": {"user": {"open_id": "o1", "display_name": "Kiara"}}}
        raise AssertionError(url)


MEDIA = [{"url": "https://storage.test/m/video.mp4", "type": "video"}]
SETTINGS = {"privacy": "SELF_ONLY", "own_brand": "1", "username": "kiara"}


def test_video_is_uploaded_once_then_followed_until_published():
    fake = FakeTikTok()
    client = tt.TikTokClient("act.1", http_call=fake)
    state = tt.advance_tiktok(client, MEDIA, "Legenda #kiara", SETTINGS, {}, http_call=fake)
    assert state["state"] == "waiting" and state["publish_id"] == "v_pub_1"
    init = next(json.loads(body) for method, url, headers, body in fake.calls if url.endswith("/video/init/"))
    assert init["post_info"]["privacy_level"] == "SELF_ONLY" and init["post_info"]["title"] == "Legenda #kiara"
    assert init["post_info"]["brand_organic_toggle"] is True
    assert init["source_info"] == {"source": "FILE_UPLOAD", "video_size": len(VIDEO), "chunk_size": len(VIDEO), "total_chunk_count": 1}
    upload = next(call for call in fake.calls if call[1].startswith("https://upload.tiktok.test/"))
    assert upload[0] == "PUT" and upload[2]["Content-Range"] == f"bytes 0-{len(VIDEO) - 1}/{len(VIDEO)}" and upload[3] == VIDEO
    before = len([call for call in fake.calls if call[1].endswith("/video/init/")])
    state = tt.advance_tiktok(client, MEDIA, "Legenda #kiara", SETTINGS, state, http_call=fake)
    assert state["state"] == "done" and state["permalink"] == "https://www.tiktok.com/@kiara/video/7300000000000000001"
    assert len([call for call in fake.calls if call[1].endswith("/video/init/")]) == before  # never sent twice


def test_tiktok_needs_a_video_and_the_owners_privacy_choice():
    fake = FakeTikTok()
    client = tt.TikTokClient("act.1", http_call=fake)
    with pytest.raises(tt.TikTokError, match="vídeo"):
        tt.advance_tiktok(client, [{"url": "https://storage.test/a.png", "type": "image"}], "", SETTINGS, {}, http_call=fake)
    with pytest.raises(tt.TikTokError, match="quem pode ver"):
        tt.advance_tiktok(client, MEDIA, "", {"privacy": ""}, {}, http_call=fake)
    with pytest.raises(tt.TikTokError, match="não está disponível"):
        only_private = FakeTikTok(options=("SELF_ONLY",))
        tt.advance_tiktok(tt.TikTokClient("act.1", http_call=only_private), MEDIA, "", {"privacy": "PUBLIC_TO_EVERYONE"}, {}, http_call=only_private)


def test_unaudited_app_error_says_what_to_do():
    fake = FakeTikTok(init_error="unaudited_client_can_only_post_to_private_accounts")
    with pytest.raises(tt.TikTokError, match="Só eu"):
        tt.advance_tiktok(tt.TikTokClient("act.1", http_call=fake), MEDIA, "", {"privacy": "PUBLIC_TO_EVERYONE"}, {}, http_call=fake)


def test_failed_status_and_post_routing():
    fake = FakeTikTok(statuses=("FAILED",))
    item = {"publish_targets": ["tiktok"], "media": MEDIA, "caption": "Oi", "publish_result": {}, "kind": "reels"}
    status, result, error = advance_post(None, item, {}, (tt.TikTokClient("act.1", http_call=fake), SETTINGS))
    assert status == "failed" and error.startswith("TikTok:") and result["tiktok"]["state"] == "error"


def test_access_token_is_refreshed_only_near_expiry(monkeypatch):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "key"); monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "secret")
    now = datetime(2026, 12, 7, 12, tzinfo=UTC)
    fresh = {"access_token": "act.1", "refresh_token": "rft.1", "expires_at": (now + timedelta(hours=5)).isoformat()}
    assert tt.refresh(fresh, now, http_call=FakeTikTok()) is None
    old = {**fresh, "expires_at": (now + timedelta(minutes=3)).isoformat(), "privacy": "SELF_ONLY"}
    renewed = tt.refresh(old, now, http_call=FakeTikTok())
    assert renewed["access_token"] == "act.new" and renewed["refresh_token"] == "rft.new" and renewed["privacy"] == "SELF_ONLY"


class Vault:
    def __init__(self):
        self.data = {}

    async def credentials_for(self, organization_id, provider):
        return self.data.get((organization_id, provider))

    async def save(self, organization_id, provider, credentials):
        self.data[(organization_id, provider)] = dict(credentials)

    async def disconnect(self, organization_id, provider):
        self.data.pop((organization_id, provider), None)


def test_login_flow_checks_state_and_keeps_tokens(monkeypatch):
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "key"); monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "secret")
    vault, org = Vault(), "00000000-0000-4000-8000-000000000001"
    connection = tt.TikTokConnection(vault, http_call=FakeTikTok(), now=lambda: datetime(2026, 12, 7, tzinfo=UTC))
    url = asyncio.run(connection.authorize(org))["auth_url"]
    assert url.startswith(tt.AUTH_URL) and "video.publish" in url and "client_key=key" in url
    with pytest.raises(ApiError):
        asyncio.run(connection.callback(org, tt.TikTokCallbackInput(code="abcd", state="x" * 20)))
    state = vault.data[(org, "tiktok")]["oauth_state"]
    status = asyncio.run(connection.callback(org, tt.TikTokCallbackInput(code="abcd", state=state)))
    assert status["connected"] and status["name"] == "Kiara" and status["privacy"] == ""
    saved = vault.data[(org, "tiktok")]
    assert saved["access_token"] == "act.new" and "oauth_state" not in saved
    status = asyncio.run(connection.settings(org, tt.TikTokSettingsInput(privacy="SELF_ONLY", own_brand=True)))
    assert status["privacy"] == "SELF_ONLY" and status["own_brand"] is True
