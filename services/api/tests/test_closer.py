"""Kiara Closer rules (no database): the deal sheet, when to follow up a proposal, and what she may promise."""
from datetime import UTC, datetime, timedelta

import pytest

from kiara_api.closer import (_shape_edited, closer_prompt, followup_for_view, proposal_state, proposal_url, shape_sheet,
                              sheet_lines, token_hash)
from kiara_api.http.errors import ApiError
from kiara_api.whatsapp_web import WhatsAppConfig


def test_sheet_keeps_what_was_known_and_lists_what_is_missing():
    current = {"need": "Clareamento", "objections": ["achou caro"]}
    sheet = shape_sheet({"budget": "até R$ 900 no cartão", "objections": ["vai ver com o marido", "achou caro"],
                         "summary": "Quer fazer antes do casamento.", "next_step": "Mandar a proposta"}, current)
    assert sheet["need"] == "Clareamento" and sheet["budget"] == "até R$ 900 no cartão"
    assert sheet["objections"] == ["vai ver com o marido", "achou caro"]
    assert sheet["missing"] == ["Quem decide", "Prazo"]
    lines = sheet_lines(sheet)
    assert "Orçamento: até R$ 900 no cartão" in lines and "Ainda falta saber: Quem decide, Prazo" in lines


def test_follow_up_only_when_the_lead_opened_the_proposal_and_went_quiet():
    now = datetime(2026, 12, 9, 18, tzinfo=UTC)
    sent = now - timedelta(hours=6)
    opened = {"last_viewed_at": now - timedelta(hours=4)}
    assert followup_for_view(opened, last_inbound=sent - timedelta(hours=1), last_outbound=sent, now=now)
    assert not followup_for_view({"last_viewed_at": now - timedelta(hours=1)}, sent - timedelta(hours=1), sent, now)  # too soon
    assert not followup_for_view(opened, last_inbound=now - timedelta(hours=2), last_outbound=sent, now=now)  # answered after
    assert not followup_for_view({"last_viewed_at": sent - timedelta(hours=1)}, None, sent, now)  # seen before the last message
    assert not followup_for_view({"last_viewed_at": None}, None, sent, now)
    assert not followup_for_view(None, None, sent, now)


def test_closer_only_offers_what_the_company_wrote():
    prompt = closer_prompt("Clínica Sorriso. Clareamento R$ 900.", "Ana", "Ana: quanto fica?", notes="Garantia de 30 dias.",
                           sheet={"need": "Clareamento", "missing": ["Prazo"]}, proposal=proposal_state(None))[0]["content"]
    assert "nunca invente desconto" in prompt and "Garantia de 30 dias." in prompt
    assert "Necessidade: Clareamento" in prompt and "ainda não enviada" in prompt
    assert proposal_state({"first_viewed_at": datetime.now(UTC), "views": 2}).startswith("enviada e aberta 2 vez")


def test_edited_proposal_needs_a_title_and_content():
    content = _shape_edited({"title": "Clareamento", "items": [{"name": "Sessão", "price": "R$ 900,00"}, {"name": " "}]})
    assert content["items"] == [{"name": "Sessão", "description": "", "price": "R$ 900,00"}]
    with pytest.raises(ApiError):
        _shape_edited({"title": "", "intro": "oi"})


def test_proposal_link_and_settings():
    assert proposal_url("a" * 32).endswith("/proposta/" + "a" * 32)
    assert len(token_hash("x")) == 64
    config = WhatsAppConfig()
    assert config.closer_enabled is False and config.closer_notes == ""


def test_discount_limits():
    from kiara_api.closer import discount_over, loss_entry, negotiation_rules
    assert "não pode oferecer desconto" in negotiation_rules(0, True)
    assert "até 10%" in negotiation_rules(10, True) and "não ofereça você mesma" in negotiation_rules(10, False)
    assert discount_over("Consigo 15% para você!", 10, "") == "oferece 15% e o limite é 10%"
    assert discount_over("Consigo 10% para você!", 10, "") == ""
    assert discount_over("Parcelamos com 20% de entrada", 0, "20% de entrada") == ""  # written by the company
    assert loss_entry("preco", "achou caro")["label"] == "Preço" and loss_entry("inventado") is None


def test_the_sheet_keeps_the_loss_reason():
    sheet = shape_sheet({"need": "x"}, {"loss": {"reason": "preco", "label": "Preço"}})
    assert sheet["loss"]["reason"] == "preco"
