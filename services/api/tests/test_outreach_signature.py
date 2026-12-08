"""The first message is signed by a real name (or not at all) and never turns a missing review count into "0 reviews"."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from kiara_api.outreach_ai import account_sender, draft_prompt, google_rating, lead_facts


def test_rating_without_count_is_not_zero_reviews():
    assert google_rating({"rating": 5.0}) == "Nota nas avaliações: 5.0 (número de avaliações não informado)"
    assert google_rating({"rating": 4.7, "user_rating_count": 132}) == "Nota nas avaliações: 4.7 com 132 avaliações"
    facts = lead_facts("Pet Shop", {"hunter": {"rating": 5.0}})
    assert not any("0 avaliações" in fact for fact in facts)


def test_signature_uses_sender_then_business_and_never_a_generic_team():
    signed = draft_prompt("first_contact", {"sender_name": "Ana"}, "", [], [], "")[0]["content"]
    assert "'Aqui é Ana.'" in signed
    business = draft_prompt("first_contact", {"business_name": "Studio Pixel"}, "", [], [], "")[0]["content"]
    assert "'Aqui é Studio Pixel.'" in business
    nobody = draft_prompt("first_contact", {}, "", [], [], "")[0]["content"]
    assert "Não assine" in nobody and "equipe" not in nobody.lower()


class Cursor:
    def __init__(self, row):
        self.row = row

    async def fetchone(self):
        return self.row


class Savepoint:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False


class Connection:
    def __init__(self, row=None, fail=False):
        self.row, self.fail = row, fail

    def transaction(self):
        return Savepoint()

    async def execute(self, *_args):
        if self.fail:
            raise PermissionError("no access to auth.users")
        return Cursor(self.row)


def test_account_name_signs_when_the_sales_profile_has_none():
    assert asyncio.run(account_sender(Connection({"meta": {"first_name": "Eduardo", "full_name": "Eduardo G"}}), "org")) == "Eduardo"
    assert asyncio.run(account_sender(Connection({"meta": {}}), "org")) == ""
    assert asyncio.run(account_sender(Connection(fail=True), "org")) == ""


def test_cold_message_rules_follow_what_gets_replies():
    rules = draft_prompt("first_contact", {"sender_name": "Ana"}, "", ["Sem site informado"], [], "")[0]["content"]
    for must in ("Comece pelo negócio do lead", "UMA pergunta de interesse", "nunca pedindo reunião", "sem travessão", "'fonte consultada'"):
        assert must in rules
    second = draft_prompt("follow_up", {"sender_name": "Ana"}, "", [], ["Oi! Vi..."], "")[0]["content"]
    assert "UM motivo novo" in second and "última tentativa" not in second
    last = draft_prompt("follow_up", {"sender_name": "Ana"}, "", [], ["1", "2", "3"], "")[0]["content"]
    assert "última tentativa" in last


def test_old_default_templates_are_upgraded_but_custom_ones_stay():
    from kiara_api.sales import DEFAULT_TEMPLATES, _OLD_DEFAULT_TEMPLATES, current_templates

    old = next(iter(_OLD_DEFAULT_TEMPLATES))
    templates = current_templates({"first_contact": old, "follow_up": "Meu texto próprio"})
    assert templates["first_contact"] == DEFAULT_TEMPLATES["first_contact"] and templates["follow_up"] == "Meu texto próprio"
    assert not any("fonte consultada" in text or "Meu nome é" in text or "—" in text for text in DEFAULT_TEMPLATES.values())


def test_customers_message_uses_the_topic_and_is_not_a_cold_opener():
    from kiara_api.outreach_ai import draft_prompt
    messages = draft_prompt("customers", {"business_name": "Ana Doces", "sender_name": "Ana"}, "", ["Cliente: Padaria Sol"], [],
                            "10% de desconto até sexta")
    assert "já conhece você" in messages[0]["content"]
    assert "Assunto da mensagem, pedido por quem vai enviar: 10% de desconto até sexta" in messages[1]["content"]
