from kiara_api.automation import DRAFT_KINDS, AutomationRepository, review_url
from kiara_api.outreach_ai import draft_prompt, proposal_prompt, shape_proposal
from kiara_api.service_setup import ServiceSetup, ServiceItem


def test_review_link_only_https():
    assert review_url("https://g.page/r/abc123/review") == "https://g.page/r/abc123/review"
    assert review_url(" https://search.google.com/local/writereview?placeid=X1 ") == "https://search.google.com/local/writereview?placeid=X1"
    assert review_url("http://g.page/r/abc") == ""
    assert review_url("javascript:alert(1)") == ""
    assert review_url("https://bad link") == ""
    assert review_url(None) == ""


def test_review_kind_registered():
    assert DRAFT_KINDS["review"] == "Pedir avaliação"
    query = AutomationRepository.DRAFT_QUERIES["review"]
    assert "p.stage='won'" in query and "Pedir avaliação" in query


def test_review_prompt_asks_for_review_without_link():
    system = draft_prompt("review", {"business_name": "Clínica Sorriso", "sender_name": "Ana"}, "", ["Nome do negócio: João"], [], "")[0]["content"]
    assert "avaliação no Google" in system and "Não escreva link" in system


SETUP = ServiceSetup(services=[ServiceItem(name="Limpeza", price="R$ 150"), ServiceItem(name="Clareamento", price="R$ 800")], payment="Pix ou cartão em 6x")


def test_proposal_prices_come_only_from_company_list():
    data = {"title": "Proposta", "intro": "Olá!", "items": [
        {"name": "Limpeza", "description": "Completa", "price": "R$ 99"},       # model changed the price: company price wins
        {"name": "Implante", "description": "x", "price": "R$ 3.000"},          # invented service and price: no price
    ], "conditions": "", "closing": "Posso agendar?"}
    result = shape_proposal(data, SETUP, "João", {"business_name": "Clínica Sorriso", "sender_name": "Ana"})
    assert result["items"][0]["price"] == "R$ 150"
    assert result["items"][1]["price"] == ""
    assert result["conditions"] == "Pix ou cartão em 6x"
    assert result["company"] == "Clínica Sorriso" and result["lead"] == "João"


def test_proposal_without_model_uses_service_list():
    result = shape_proposal({}, SETUP, "João", {})
    assert [item["name"] for item in result["items"]] == ["Limpeza", "Clareamento"]
    assert result["title"] == "Proposta para João"


def test_proposal_hides_prices_when_company_asks():
    hidden = SETUP.model_copy(update={"hide_prices": True})
    result = shape_proposal({"items": [{"name": "Limpeza", "price": "R$ 150"}]}, hidden, "João", {})
    assert result["items"][0]["price"] == ""
    prompt = proposal_prompt({}, hidden, "", ["Nome do negócio: João"], "", "")[1]["content"]
    assert "R$ 150" not in prompt
