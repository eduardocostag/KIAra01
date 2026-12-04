"""Kiara Atendimento: the flow engine, the simulator and the WhatsApp menu plumbing."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from kiara_api import attendance_engine as engine
from kiara_api.attendance import AttendanceService, FlowDefinition, FlowSave, Simulation
from kiara_api.http.context import RequestContext
from kiara_api.http.errors import ApiError

BRT = timezone(timedelta(hours=-3))
MONDAY_10H = datetime(2026, 12, 7, 10, 0, tzinfo=BRT)
SUNDAY_10H = datetime(2026, 12, 6, 10, 0, tzinfo=BRT)


def node(identifier, block, **config):
    return {"id": identifier, "type": block, "x": 0, "y": 0, "config": config}


def edge(source, target, port=None):
    return {"id": f"{source}-{target}-{port or 'out'}", "from": source, "to": target, **({"port": port} if port else {})}


def support_flow():
    """Menu → Suporte (collect name → AI) | Financeiro (transfer) | Falar com atendente (transfer N1)."""
    nodes = [
        node("start", "start", match="any"),
        node("hello", "send", text="Olá, {{contato.primeiro_nome}}! Protocolo {{protocolo}}."),
        node("menu", "menu", text="Como posso ajudar?", options=[{"id": "sup", "label": "Suporte técnico"},
                                                                  {"id": "fin", "label": "Financeiro"},
                                                                  {"id": "human", "label": "Falar com atendente"}], timeout_minutes=10),
        node("name", "collect", question="Qual o seu nome completo?", kind="name", variable="nome_cliente"),
        node("ai", "ai_answer", instructions="Ajude com problemas de acesso."),
        node("n2", "transfer", queue="Suporte N2", message="Vou te passar para o time técnico, {{nome_cliente}}."),
        node("fin", "transfer", queue="Financeiro", message="Um especialista do financeiro já vai falar com você."),
        node("n1", "transfer", queue="Suporte N1", message="Já chamo um atendente."),
        node("bye", "end", message="Que bom que resolveu! Protocolo {{protocolo}}."),
        node("late", "end", message="Encerrei por falta de resposta. É só chamar de novo."),
    ]
    edges = [edge("start", "hello"), edge("hello", "menu"), edge("menu", "name", "sup"), edge("menu", "fin", "fin"),
             edge("menu", "n1", "human"), edge("name", "ai"), edge("ai", "bye", "resolved"), edge("ai", "n2", "human"),
             edge("menu", "late", "timeout")]
    return {"id": "f1", "name": "Suporte", "definition": {"nodes": nodes, "edges": edges}}


def env(ask=None, now=MONDAY_10H, **kwargs):
    return engine.Env(ask=ask, knowledge="Reset de senha: Configurações > Segurança.", contact={"name": "Maria Souza", "phone": "+5511999990000"},
                      now=now, **kwargs)


def texts(effects):
    return [effect["text"] for effect in effects if effect["type"] == "send"]


def run(coroutine):
    return asyncio.run(coroutine)


def test_first_message_greets_with_variables_and_shows_numbered_menu():
    state, effects = run(engine.on_message([support_flow()], None, "oi", env()))
    said = texts(effects)
    assert said[0].startswith("Olá, Maria! Protocolo 20261207-")
    assert said[1] == "Como posso ajudar?\n\n1. Suporte técnico\n2. Financeiro\n3. Falar com atendente"
    assert effects[1]["menu"] == {"body": "Como posso ajudar?", "options": ["Suporte técnico", "Financeiro", "Falar com atendente"]}
    assert state["status"] == "waiting" and state["node"] == "menu" and state["timeout_at"]


@pytest.mark.parametrize("answer", ["2", "opção 2", "financeiro", "FINANCEIRO!", "Financeiro"])
def test_menu_understands_number_label_and_button_text(answer):
    state, _ = run(engine.on_message([support_flow()], None, "oi", env()))
    state, effects = run(engine.on_message([support_flow()], state, answer, env()))
    assert [effect["type"] for effect in effects] == ["send", "transfer"]
    assert effects[1]["queue"] == "Financeiro" and state["status"] == "handoff"
    assert state["vars"]["opcao"] == "Financeiro"


def test_invalid_menu_answer_repeats_then_hands_over():
    flow = support_flow()
    state, _ = run(engine.on_message([flow], None, "oi", env()))
    for _ in range(2):
        state, effects = run(engine.on_message([flow], state, "quero pizza", env()))
        assert texts(effects)[0].startswith("Não entendi.") and state["status"] == "waiting"
    state, effects = run(engine.on_message([flow], state, "banana", env()))
    assert any(effect["type"] == "transfer" for effect in effects) and state["status"] == "handoff"


def test_collect_validates_and_ai_resolves_the_problem():
    calls = []

    async def ask(conversation):
        calls.append(conversation)
        last = conversation[-1]["content"]
        if "obrigad" in last.lower().split("cliente:")[-1]:
            return json.dumps({"reply": "Por nada!", "status": "resolved"})
        return json.dumps({"reply": "Vá em Configurações > Segurança e clique em Redefinir senha.", "status": "continue"})

    flow = support_flow()
    state, _ = run(engine.on_message([flow], None, "oi", env(ask)))
    state, effects = run(engine.on_message([flow], state, "1", env(ask)))
    assert texts(effects) == ["Qual o seu nome completo?"]
    state, effects = run(engine.on_message([flow], state, "123", env(ask)))
    assert texts(effects)[0].startswith("Não consegui validar") and state["node"] == "name"
    state, effects = run(engine.on_message([flow], state, "meu nome é joão da silva", env(ask)))
    assert state["vars"]["nome_cliente"] == "João Da Silva"
    assert texts(effects) == ["Vá em Configurações > Segurança e clique em Redefinir senha."]  # AI answered the current message
    assert "Reset de senha" in calls[0][0]["content"] and "nome_cliente: João Da Silva" in calls[0][0]["content"]
    state, effects = run(engine.on_message([flow], state, "deu certo, obrigado!", env(ask)))
    assert texts(effects)[-1].startswith("Que bom que resolveu! Protocolo") and state["status"] == "done"


def test_ai_that_cannot_answer_transfers_to_n2_with_collected_data():
    async def ask(_conversation):
        return '```json\n{"reply": "", "status": "human"}\n```'

    flow = support_flow()
    state, _ = run(engine.on_message([flow], None, "oi", env(ask)))
    state, _ = run(engine.on_message([flow], state, "1", env(ask)))
    state, effects = run(engine.on_message([flow], state, "Ana Lima", env(ask)))
    transfer = next(effect for effect in effects if effect["type"] == "transfer")
    assert transfer["queue"] == "Suporte N2" and "nome_cliente: Ana Lima" in transfer["summary"] and "Protocolo" in transfer["summary"]
    assert texts(effects) == ["Vou te passar para o time técnico, Ana Lima."]


def test_ai_failure_never_leaves_the_customer_without_a_path():
    async def broken(_conversation):
        raise RuntimeError("provider down")

    flow = support_flow()
    state, _ = run(engine.on_message([flow], None, "oi", env(broken)))
    state, _ = run(engine.on_message([flow], state, "1", env(broken)))
    state, effects = run(engine.on_message([flow], state, "Ana Lima", env(broken)))
    assert any(effect["type"] == "transfer" and effect["queue"] == "Suporte N2" for effect in effects)


def test_timeout_follows_the_timeout_wire_or_ends_quietly():
    flow = support_flow()
    state, _ = run(engine.on_message([flow], None, "oi", env()))
    state, effects = run(engine.on_timeout([flow], state, env()))
    assert texts(effects) == ["Encerrei por falta de resposta. É só chamar de novo."] and state["status"] == "done"
    state, _ = run(engine.on_message([flow], None, "oi", env()))
    state, _ = run(engine.on_message([flow], state, "1", env()))  # waiting at "name", no timeout wire
    state, effects = run(engine.on_timeout([flow], state, env()))
    assert effects == [] and state["status"] == "done"


def test_handoff_keeps_the_bot_quiet_and_a_finished_flow_starts_again():
    flow = support_flow()
    state, _ = run(engine.on_message([flow], None, "oi", env()))
    state, _ = run(engine.on_message([flow], state, "3", env()))
    assert state["status"] == "handoff"
    _, effects = run(engine.on_message([flow], state, "alô?", env()))
    assert effects == []
    state["status"] = "done"
    state, effects = run(engine.on_message([flow], state, "oi de novo", env()))
    assert state["node"] == "menu" and len(texts(effects)) == 2


def test_keyword_flow_wins_over_the_general_one_and_hours_branch():
    general = support_flow()
    clinic = {"id": "f2", "name": "Agendamento", "definition": {
        "nodes": [node("s", "start", match="keywords", keywords="consulta, agendar, marcar"), node("h", "hours"),
                  node("open", "collect", question="Para qual dia? (dd/mm)", kind="date", variable="dia"),
                  node("closed", "end", message="Estamos fechados agora. Atendemos de segunda a sexta, das 8h às 18h.")],
        "edges": [edge("s", "h"), edge("h", "open", "open"), edge("h", "closed", "closed")]}}
    state, effects = run(engine.on_message([general, clinic], None, "Quero marcar uma consulta", env()))
    assert state["flow_id"] == "f2" and texts(effects) == ["Para qual dia? (dd/mm)"]
    state, _ = run(engine.on_message([general, clinic], state, "dia 31/02", env()))
    assert state["node"] == "open"  # 31/02 does not exist
    state, _ = run(engine.on_message([general, clinic], state, "15/12", env()))
    assert state["vars"]["dia"] == "15/12" and state["status"] == "done"
    _, effects = run(engine.on_message([general, clinic], None, "agendar", env(now=SUNDAY_10H, settings={"hours": {"days": [1, 2, 3, 4, 5], "start": "08:00", "end": "18:00"}})))
    assert texts(effects) == ["Estamos fechados agora. Atendemos de segunda a sexta, das 8h às 18h."]


def test_ai_route_matches_categories_and_falls_back_to_other():
    async def ask(conversation):
        return "2" if "boleto" in conversation[-1]["content"] else "0"

    flow = {"id": "f3", "name": "Triagem", "definition": {
        "nodes": [node("s", "start"), node("r", "ai_route", categories=[{"id": "tec", "label": "Problema técnico"}, {"id": "fin", "label": "Cobrança"}]),
                  node("a", "send", text="técnico"), node("b", "send", text="cobrança"), node("c", "send", text="outro")],
        "edges": [edge("s", "r"), edge("r", "a", "tec"), edge("r", "b", "fin"), edge("r", "c", "other")]}}
    assert texts(run(engine.on_message([flow], None, "Meu boleto veio errado", env(ask)))[1]) == ["cobrança"]
    assert texts(run(engine.on_message([flow], None, "bom dia", env(ask)))[1]) == ["outro"]
    assert texts(run(engine.on_message([flow], None, "problema técnico", env(None)))[1]) == ["técnico"]


def test_a_loop_without_questions_stops_instead_of_spamming():
    flow = {"id": "f4", "name": "Laço", "definition": {"nodes": [node("s", "start"), node("a", "send", text="eco"), node("b", "set", variable="x", value="1")],
                                                      "edges": [edge("s", "a"), edge("a", "b"), edge("b", "a")]}}
    state, effects = run(engine.on_message([flow], None, "oi", env()))
    assert len(texts(effects)) <= engine.MAX_STEPS and effects[-1]["type"] == "warning" and state["status"] == "done"


@pytest.mark.parametrize("kind, raw, value", [
    ("email", "é joao.silva@Empresa.com.br obrigado", "joao.silva@empresa.com.br"),
    ("phone", "(51) 99876-5432", "+5551998765432"),
    ("cpf", "529.982.247-25", "529.982.247-25"),
    ("cpf", "111.111.111-11", None),
    ("cnpj", "11222333000181", "11.222.333/0001-81"),
    ("date", "pode ser 5/1/27?", "05/01/2027"),
    ("number", "uns 3,5 kg", "3.5"),
    ("name", "Boa tarde, me chamo carla", "Carla"),
    ("name", "quero cancelar meu plano agora mesmo por favor", None),
])
def test_validation_of_collected_data(kind, raw, value):
    assert engine.validate(kind, raw) == value


def test_problems_explain_what_blocks_activation():
    assert engine.problems({"nodes": [], "edges": []}) == ["O fluxo precisa de exatamente um bloco Início."]
    found = engine.problems({"nodes": [node("s", "start", match="keywords"), node("m", "menu", text="?")], "edges": [edge("s", "m")]})
    assert found == ["Informe as palavras que iniciam o fluxo no bloco Início.", "O bloco Menu precisa de pelo menos uma opção."]
    assert engine.problems(support_flow()["definition"]) == []


CONTEXT = RequestContext(user_id="00000000-0000-0000-0000-000000000001", organization_id="00000000-0000-0000-0000-0000000000aa",
                         membership_id="m", role="owner", correlation_id="c")


def test_simulator_runs_the_draft_flow_without_storage():
    service = AttendanceService(None, ask=None)
    definition = FlowDefinition.model_validate(support_flow()["definition"])
    first = run(service.simulate(CONTEXT, Simulation(definition=definition, text="oi")))
    assert first["state"]["node"] == "menu" and len(first["effects"]) == 2
    second = run(service.simulate(CONTEXT, Simulation(definition=definition, state=first["state"], text="3")))
    assert second["effects"][-1] == {"type": "transfer", "queue": "Suporte N1", "summary": second["effects"][-1]["summary"]}
    with pytest.raises(ApiError):
        run(service.simulate(CONTEXT, Simulation(definition=FlowDefinition(nodes=[], edges=[]), text="oi")))


def test_activation_needs_owner_and_a_complete_flow():
    service = AttendanceService(None, ask=None)
    operator = RequestContext(**{**CONTEXT.__dict__, "role": "operator"}) if hasattr(CONTEXT, "__dict__") else None
    incomplete = FlowSave(name="x", definition=FlowDefinition(nodes=[], edges=[]), enabled=True)
    with pytest.raises(ApiError) as error:
        run(service.save_flow(CONTEXT, None, incomplete))
    assert error.value.code == "flow_incomplete"
    viewer = RequestContext(user_id=CONTEXT.user_id, organization_id=CONTEXT.organization_id, membership_id="m", role="viewer", correlation_id="c")
    with pytest.raises(ApiError) as error:
        run(service.save_flow(viewer, None, FlowSave(name="x", definition=FlowDefinition(nodes=[], edges=[]))))
    assert error.value.code == "attendance_forbidden"
    del operator


def test_unknown_blocks_are_rejected():
    with pytest.raises(ValueError):
        FlowDefinition.model_validate({"nodes": [{"id": "a", "type": "machine.command", "x": 0, "y": 0}], "edges": []})


def test_cloud_menu_uses_buttons_or_list_and_taps_come_back_as_text(monkeypatch):
    from kiara_api import whatsapp_cloud

    sent = []

    def graph(method, path, **kwargs):
        sent.append(kwargs["body"])
        return {"messages": [{"id": "wamid.1"}]}

    monkeypatch.setattr(whatsapp_cloud, "graph", graph)
    monkeypatch.setattr(whatsapp_cloud, "platform_settings", lambda: {"graph_version": "v21.0"})
    credentials = {"phone_number_id": "123", "access_token": "token"}
    whatsapp_cloud.send_menu(credentials, "5511999990000", "Como posso ajudar?", ["Suporte", "Financeiro"])
    whatsapp_cloud.send_menu(credentials, "5511999990000", "Escolha", ["Suporte técnico", "Financeiro", "Comercial", "Falar com atendente"])
    assert sent[0]["interactive"]["type"] == "button" and [b["reply"]["title"] for b in sent[0]["interactive"]["action"]["buttons"]] == ["Suporte", "Financeiro"]
    assert sent[1]["interactive"]["type"] == "list" and len(sent[1]["interactive"]["action"]["sections"][0]["rows"]) == 4
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "123"}, "contacts": [{"wa_id": "5511999990000", "profile": {"name": "Maria"}}],
        "messages": [{"from": "5511999990000", "id": "wamid.2", "timestamp": "1765000000", "type": "interactive",
                      "interactive": {"type": "button_reply", "button_reply": {"id": "opt2", "title": "Financeiro"}}},
                     {"from": "5511999990000", "id": "wamid.3", "timestamp": "1765000001", "type": "interactive",
                      "interactive": {"type": "list_reply", "list_reply": {"id": "opt4", "title": "Falar com atendente"}}}]}}]}]}
    assert [item["text"] for item in whatsapp_cloud.cloud_messages(payload, "123")] == ["Financeiro", "Falar com atendente"]
