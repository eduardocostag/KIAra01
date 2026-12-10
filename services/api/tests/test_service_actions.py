import asyncio

from kiara_api import attendance_engine as engine
from kiara_api.attendance import simulated
from kiara_api.service_actions import actions_prompt, enabled_actions, normalize_request, with_protocol
from kiara_api.service_setup import ServiceSetup, niche_catalog, stored_setup

from test_attendance import edge, node


def test_niche_gives_the_default_and_the_clients_choice_wins():
    assert enabled_actions(ServiceSetup(niche="odontologia")) == ["schedule"]
    assert enabled_actions(ServiceSetup(niche="varejo")) == ["order"]
    assert enabled_actions(ServiceSetup()) == []  # nothing configured yet: no bookings or orders anywhere
    assert enabled_actions(ServiceSetup(niche="outro")) == []  # unknown market: nothing until the client chooses
    assert enabled_actions(ServiceSetup(niche="odontologia", actions=[])) == []  # the client turned everything off
    assert enabled_actions(ServiceSetup(niche="varejo", actions=["ticket", "order"])) == ["order", "ticket"]
    assert stored_setup({"niche": "varejo"}).actions is None  # setups saved before this keep following the niche
    assert {item["id"]: item["actions"] for item in niche_catalog()}["oficina"] == ["schedule", "ticket"]


def test_the_ai_only_hears_about_the_actions_turned_on():
    text = actions_prompt(["schedule"])
    assert "schedule (pedido de agendamento)" in text and "order (pedido)" not in text and "ticket" not in text
    assert actions_prompt([]) == ""


def test_a_request_is_registered_only_when_complete_and_allowed():
    booking = {"kind": "schedule", "service": "Limpeza", "when": "quinta 15h", "name": "Joana"}
    assert normalize_request(booking, ["schedule"]) == {"kind": "schedule", "data": {"service": "Limpeza", "when": "quinta 15h", "name": "Joana"}}
    assert normalize_request(booking, ["order"]) is None  # not allowed by the client
    assert normalize_request({**booking, "when": ""}, ["schedule"]) is None  # still missing the day
    order = {"kind": "order", "items": "2 pizzas grandes", "delivery": "entrega", "name": "Rui"}
    assert normalize_request(order, ["order"]) is None  # delivery without address
    assert normalize_request({**order, "address": "Rua A, 10"}, ["order"])["data"]["address"] == "Rua A, 10"
    assert normalize_request({**order, "delivery": "retirada"}, ["order"]) is not None
    assert normalize_request("schedule", ["schedule"]) is None
    assert with_protocol("Registrei seu pedido!", "A-12345") == "Registrei seu pedido!\nProtocolo: A-12345"
    assert with_protocol("Registrei", None) == "Registrei"


def ai_flow():
    return {"id": "f1", "name": "IA", "definition": {"nodes": [node("s", "start", match="any"), node("a", "ai_answer")], "edges": [edge("s", "a")]}}


def test_attendant_registers_only_what_the_client_allows():
    async def ask(messages):
        return ('{"reply": "Perfeito, registrei seu pedido de agendamento!", "status": "continue", '
                '"request": {"kind": "schedule", "service": "Limpeza", "when": "quinta 15h", "name": "Joana"}}')

    async def talk(actions):
        env = engine.Env(ask=ask, knowledge="Clínica", actions=actions)
        return (await engine.on_message([ai_flow()], None, "pode ser quinta 15h, confirmo", env))[1]

    allowed = asyncio.run(talk(["schedule"]))
    assert [effect["type"] for effect in allowed] == ["request", "send"]
    assert allowed[0]["data"]["when"] == "quinta 15h"
    assert [effect["type"] for effect in asyncio.run(talk([]))] == ["send"]  # turned off: Kiara only answers
    shown = simulated(allowed)
    assert shown[0]["type"] == "notify" and "Limpeza · quinta 15h" in shown[0]["text"]
