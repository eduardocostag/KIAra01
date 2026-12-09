import asyncio
import time
from datetime import datetime, UTC

import pytest

from kiara_api import attendance_engine as engine
from kiara_api import whatsapp_health, whatsapp_media
from kiara_api.whatsapp_cloud import GraphError, cloud_messages

CREDS = {"access_token": "EAAG-token", "waba_id": "999", "phone_number_id": "123", "verify_token": "vt",
         "app_secret": "0" * 32, "base_url": "https://api.kiara.example"}


def run(coroutine):
    return asyncio.run(coroutine)


# ---------------------------------------------------------------- voice notes and photos

def test_webhook_keeps_the_media_id_of_voice_notes_and_photos():
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "123"}, "messages": [
            {"from": "5511988887777", "id": "wamid.a", "timestamp": "1700000000", "type": "audio",
             "audio": {"id": "4455667788", "mime_type": "audio/ogg; codecs=opus", "voice": True}},
            {"from": "5511988887777", "id": "wamid.i", "timestamp": "1700000001", "type": "image",
             "image": {"id": "1122334455", "mime_type": "image/jpeg", "caption": "Tem nessa cor?"}},
            {"from": "5511988887777", "id": "wamid.v", "timestamp": "1700000002", "type": "video", "video": {"id": "99"}},
            {"from": "5511988887777", "id": "wamid.t", "timestamp": "1700000003", "type": "text", "text": {"body": "oi"}}]}}]}]}
    audio, image, video, text = cloud_messages(payload, "123")
    assert audio["text"] == "[áudio]" and audio["media"] == {"id": "4455667788", "kind": "audio", "mime": "audio/ogg; codecs=opus", "caption": ""}
    assert image["text"] == "Tem nessa cor?" and image["media"]["kind"] == "image" and image["media"]["caption"] == "Tem nessa cor?"
    assert "media" not in video and "media" not in text


class FakeResponse:
    def __init__(self, raw):
        self.raw = raw

    def read(self, limit):
        return self.raw[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def media_graph(url="https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1", mime="audio/ogg", size=100):
    calls = []

    def call(method, path, *, version, token=None, params=None, body=None, timeout=20):
        calls.append((method, path, token))
        return {"url": url, "mime_type": mime, "file_size": size}
    return call, calls


def test_download_only_follows_meta_hosts_with_the_clients_token(monkeypatch):
    opened = []
    monkeypatch.setattr(whatsapp_media._opener, "open", lambda request, timeout: opened.append(request) or FakeResponse(b"OggS-audio"))
    call, calls = media_graph()
    assert whatsapp_media.download(CREDS, "4455667788", 1000, call) == (b"OggS-audio", "audio/ogg")
    assert calls == [("GET", "4455667788", "EAAG-token")] and opened[0].headers["Authorization"] == "Bearer EAAG-token"

    evil, _ = media_graph(url="https://evil.example.com/a.ogg")
    assert whatsapp_media.download(CREDS, "1", 1000, evil) is None
    big, _ = media_graph(size=5000)
    assert whatsapp_media.download(CREDS, "1", 1000, big) is None
    assert len(opened) == 1  # nothing was fetched for the two refused ones


def test_voice_note_becomes_what_was_said_and_photo_what_it_shows(monkeypatch):
    monkeypatch.setattr(whatsapp_media._opener, "open", lambda request, timeout: FakeResponse(b"bytes"))
    call, _ = media_graph()

    async def transcriber(raw, mime):
        assert raw == b"bytes"
        return "queria saber o preço do clareamento"

    async def describer(raw, mime):
        return "Comprovante de Pix de R$ 150,00 em 08/12."

    deadline = time.monotonic() + 10
    audio = {"id": "1", "kind": "audio", "mime": "audio/ogg", "caption": ""}
    assert run(whatsapp_media.understand(CREDS, audio, deadline=deadline, graph_call=call, transcriber=transcriber)) == \
        "[áudio] queria saber o preço do clareamento"
    photo = {"id": "2", "kind": "image", "mime": "image/jpeg", "caption": "paguei"}
    assert run(whatsapp_media.understand(CREDS, photo, deadline=deadline, graph_call=call, describer=describer)) == \
        "[imagem] Comprovante de Pix de R$ 150,00 em 08/12.\nLegenda: paguei"

    async def silent(raw, mime):
        return ""
    assert run(whatsapp_media.understand(CREDS, audio, deadline=deadline, graph_call=call, transcriber=silent)) == ""
    assert run(whatsapp_media.understand(CREDS, audio, deadline=time.monotonic() + 1, graph_call=call, transcriber=transcriber)) == ""


# ---------------------------------------------------------------- messages in a row

def ai_flow():
    return {"id": "f1", "definition": {"nodes": [{"id": "s", "type": "start"}, {"id": "ai", "type": "ai_answer"},
                                                 {"id": "m", "type": "menu"}], "edges": []}}


def test_messages_in_a_row_are_one_question_only_while_talking_with_the_ai():
    flows = [ai_flow()]
    at_ai = {"status": "waiting", "flow_id": "f1", "node": "ai"}
    assert engine.group_burst(flows, at_ai, ["oi", "quanto custa o clareamento?"]) == ["oi\nquanto custa o clareamento?"]
    assert engine.group_burst(flows, {**at_ai, "node": "m"}, ["1", "obrigado"]) == ["1", "obrigado"]  # a menu answer stays alone
    assert engine.group_burst(flows, None, ["oi", "tudo bem?"]) == ["oi\ntudo bem?"]  # a new conversation starts once
    assert engine.group_burst(flows, {"status": "handoff"}, ["oi", "alô"]) == ["oi", "alô"]
    assert engine.group_burst(flows, at_ai, ["só uma"]) == ["só uma"]


def test_attendant_knows_voice_notes_and_photos():
    assert "[áudio] texto" in engine.AI_RULES and "[imagem] descrição" in engine.AI_RULES


# ---------------------------------------------------------------- connection health

def health_graph(*, info=None, apps=None, fail=None, subscribe_fails=False):
    calls = []

    def call(method, path, *, version, token=None, params=None, body=None, timeout=20):
        calls.append((method, path, body))
        if fail and fail[0] in path and method == "GET":
            raise GraphError(*fail[1])
        if path.endswith("subscribed_apps"):
            if method == "POST":
                if subscribe_fails:
                    raise GraphError(400, 100, "Sem permissão")
                return {"success": True}
            return {"data": apps if apps is not None else [{"whatsapp_business_api_data": {"id": "1"}}]}
        return info or {"quality_rating": "GREEN"}
    return call, calls


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(whatsapp_health, "platform_settings",
                        lambda: {"graph_version": "v23.0", "public_url": "", "app_secret": "", "app_id": "", "config_id": ""})


def test_healthy_connection_stays_quiet():
    call, calls = health_graph()
    assert whatsapp_health.diagnose("org-1", CREDS, call) == {"state": "ok", "detail": "", "quality_rating": "GREEN", "resubscribed": False}
    assert all(method == "GET" for method, _path, _body in calls)


def test_revoked_token_is_a_problem_for_the_client():
    call, _ = health_graph(fail=("123", (400, 190, "Error validating access token")))
    assert whatsapp_health.diagnose("org-1", CREDS, call)["state"] == "token"


def test_meta_down_is_not_the_clients_problem():
    call, _ = health_graph(fail=("123", (0, None, "A Meta não respondeu.")))
    assert whatsapp_health.diagnose("org-1", CREDS, call)["state"] == "unreachable"
    assert whatsapp_health.public_health({"state": "unreachable", "checked_at": datetime.now(UTC)}) is None


def test_webhook_that_fell_off_is_subscribed_again_by_kiara():
    call, calls = health_graph(apps=[])
    result = whatsapp_health.diagnose("org-1", CREDS, call)
    assert result["state"] == "ok" and result["resubscribed"] is True
    post = [body for method, path, body in calls if method == "POST"][0]
    assert post == {"override_callback_uri": "https://api.kiara.example/v1/channels/whatsapp-cloud/org-1/webhook", "verify_token": "vt"}

    failing, _ = health_graph(apps=[], subscribe_fails=True)
    assert whatsapp_health.diagnose("org-1", CREDS, failing)["state"] == "webhook"


def test_low_quality_number_is_warned():
    call, _ = health_graph(info={"quality_rating": "RED"})
    assert whatsapp_health.diagnose("org-1", CREDS, call)["state"] == "quality"
    shown = whatsapp_health.public_health({"state": "quality", "checked_at": datetime.now(UTC)})
    assert shown["title"] == "A qualidade do seu número de WhatsApp caiu" and "token" not in shown["text"]
