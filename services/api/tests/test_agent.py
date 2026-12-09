"""Peça para a Kiara: she plans, calls the API's own routes as the person, and holds outside-reaching actions."""
import json
import re

import psycopg
import pytest
from fastapi.testclient import TestClient

from kiara_api import agent
from kiara_api.agent import compact, filtered, parse_plan
from kiara_api.http.context import RequestContext
from kiara_api.http.dependencies import authenticated_context

from test_attendance_db import OWNER_URL, URL, workspace


def test_plan_parsing_filtering_and_compacting():
    assert parse_plan('ok {"calls":[{"tool":"listar_leads"}],"say":"já vejo"} fim') == {"calls": [{"tool": "listar_leads"}], "say": "já vejo", "ok": True}
    assert parse_plan("só texto") == {"calls": [], "say": "só texto", "ok": True}
    data = {"items": [{"name": "Pizzaria Bella"}, {"name": "Clínica Sorriso"}]}
    assert filtered(data, ["clinica"]) == {"items": [{"name": "Clínica Sorriso"}]}
    assert len(compact(list(range(40)))) == 16 and compact({"a": "", "b": None, "c": 1}) == {"c": 1}


@pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
def test_kiara_acts_through_the_api_and_waits_to_confirm_what_reaches_people(monkeypatch):
    org = workspace()
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        consumer = db.execute("INSERT INTO consumers(organization_id,display_name) VALUES(%s,'Pizzaria Bella') RETURNING id", (org,)).fetchone()[0]
        entry = str(db.execute("INSERT INTO pipeline_entries(organization_id,consumer_id,stage) VALUES(%s,%s,'new') RETURNING id",
                               (org, consumer)).fetchone()[0])
    seen = []

    async def ask(conversation):
        seen.append(conversation[-1]["content"])
        if len(seen) == 1:
            return json.dumps({"calls": [{"tool": "listar_leads", "args": {"filtro": "bella"}}]})
        if len(seen) == 2:
            assert entry in conversation[-1]["content"]
            version = int(re.search(r'"version": (\d+)', conversation[-1]["content"]).group(1))
            return json.dumps({"calls": [
                {"tool": "atualizar_lead", "args": {"entry_id": entry, "stage": "contacted", "next_action": "Ligar sexta", "version": version}},
                {"tool": "responder_conversa", "args": {"thread_id": "abc", "text": "Oi!"}},
                {"tool": "apagar_tudo", "args": {}}]})
        return json.dumps({"calls": [], "say": "Movi a Pizzaria Bella para contatado. A mensagem espera sua confirmação."})

    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setattr(agent, "_default_ask", ask)
    from kiara_api.main import create_app

    app = create_app()
    app.dependency_overrides[authenticated_context] = lambda: RequestContext("00000000-0000-4000-8000-000000000001", org, "m", "owner", "c",
                                                                          modules=("leads", "whatsapp"))
    with TestClient(app) as client:
        answer = client.post("/v1/agent/ask", json={"message": "passa a pizzaria bella pra contatado e manda um oi"}).json()
        assert answer["reply"].startswith("Movi a Pizzaria Bella")
        assert [step["label"] for step in answer["steps"]] == ["Consultei os leads", "Atualizei o lead"]
        assert all(step["ok"] for step in answer["steps"]), answer["steps"]
        assert answer["pending"] == [{"tool": "responder_conversa", "args": {"thread_id": "abc", "text": "Oi!"}, "label": "Enviei a mensagem"}]
        assert "não disponível" in seen[2]
        confirmed = client.post("/v1/agent/confirm", json={"calls": [{"tool": p["tool"], "args": p["args"]} for p in answer["pending"]]}).json()
        assert confirmed["steps"][0]["ok"] is False  # no such conversation: nothing sent, said plainly
        assert client.post("/v1/agent/confirm", json={"calls": [{"tool": "apagar_tudo", "args": {}}]}).status_code == 422
        assert client.post("/v1/agent/ask", json={"message": "oi"}, headers={"x-kiara-agent": "1"}).status_code == 400
    with psycopg.connect(OWNER_URL) as db:
        stage, action = db.execute("SELECT stage,next_action FROM pipeline_entries WHERE id=%s", (entry,)).fetchone()
    assert (stage, action) == ("contacted", "Ligar sexta")


def test_native_tool_markup_is_read_and_never_shown():
    # What production returned on 2026-12-09 for "Crie um site demo para o último lead".
    seen = '<invoke name="listar_leads">\n</invoke>\n</invoke>\n\nWait, I need to respond in the required JSON format only.\n\n<invoke name="x">\n</invoke>'
    assert parse_plan(seen) == {"calls": [{"tool": "listar_leads", "args": {}}], "say": "", "ok": True}
    with_args = '<invoke name="criar_site_demo"><parameter name="pipeline_entry_id">abc</parameter><parameter name="fresh">true</parameter></invoke>'
    assert parse_plan(with_args)["calls"] == [{"tool": "criar_site_demo", "args": {"pipeline_entry_id": "abc", "fresh": True}}]
    assert parse_plan("Wait, I need to respond in the required JSON format only.")["ok"] is False
    assert parse_plan("Você tem 3 leads em contatado.") == {"calls": [], "say": "Você tem 3 leads em contatado.", "ok": True}


def test_wrong_shape_is_asked_again_not_shown():
    import asyncio

    answers = iter(["<invoke name=\"x\"></invoke> Wait, JSON only", '{"calls": [], "say": "Pronto."}'])
    asked = []

    async def ask(conversation):
        asked.append(conversation[-1]["content"])
        return next(answers)

    plan = asyncio.run(agent.plan_with_retry(ask, [{"role": "user", "content": "oi"}]))
    assert plan["say"] == "Pronto." and asked[1].startswith("Formato errado")


def test_what_kiara_offers_fits_the_client_and_admins_see_everything():
    from kiara_api.agent import BY_NAME, Profile, account_modules, suggestions_for

    store = Profile(False, frozenset({"leads", "whatsapp"}), frozenset({"actions", "action:order", "services"}))
    offered = suggestions_for(store)
    assert "Crie um site demo para o último lead" not in offered and "Quais pedidos estão em aberto?" in offered
    assert "Quais agendamentos estão para confirmar?" not in offered and len(offered) <= 4
    assert not store.allows(BY_NAME["criar_site_demo"]) and not store.allows(BY_NAME["pausar_anuncio"])
    assert store.allows(BY_NAME["listar_registros"]) and store.allows(BY_NAME["lembrar"])
    agency = Profile(False, frozenset({"leads"}), frozenset({"sells_sites"}))
    assert agency.allows(BY_NAME["criar_site_demo"]) and not agency.allows(BY_NAME["listar_conversas"])
    assert "Crie um site demo para o último lead" in suggestions_for(agency)
    admin = Profile(True, frozenset(), frozenset())
    assert all(admin.allows(tool) for tool in BY_NAME.values()) and len(suggestions_for(admin)) == 10
    context = RequestContext("u", "o", "m", "owner", "c")
    assert account_modules(context) == {"leads"}
    assert account_modules(RequestContext("u", "o", "m", "owner", "c", modules=("automation", "chat"))) == {"leads", "whatsapp"}


def test_site_seller_is_recognized_from_the_offer():
    from kiara_api.agent import SELLS_SITES

    assert SELLS_SITES.search("Criação de sites, Google Meu Negócio e anúncios")
    assert SELLS_SITES.search("Landing pages que vendem")
    assert not SELLS_SITES.search("Gestão de redes sociais e tráfego pago")
    assert not SELLS_SITES.search("Pizzas artesanais com entrega")


def test_guide_shows_only_the_modules_of_the_account():
    from kiara_api.product_guide import guide_text

    leads_only = guide_text({"leads"})
    assert "Buscar leads" in leads_only and "Campanha completa" not in leads_only and "Caixa de entrada" not in leads_only
    assert "Minha empresa" in leads_only and "Peça para a Kiara" in leads_only  # shared parts stay
    assert "Campanha completa" in guide_text(None)
