from datetime import UTC, datetime, timedelta

import pytest

from kiara_api import whatsapp_costs as costs

NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)


def test_the_24_hour_window():
    assert costs.window(None, NOW) == {"open": False, "closes_at": None}
    assert costs.window(NOW - timedelta(hours=23), NOW)["open"] is True
    assert costs.window(NOW - timedelta(hours=25), NOW)["open"] is False


def test_window_followup_goes_out_before_the_free_window_closes():
    inbound = NOW - timedelta(hours=22)
    assert costs.window_followup_due(inbound, NOW - timedelta(hours=10), NOW)  # 2 h left, Kiara quiet for 10 h
    assert not costs.window_followup_due(inbound, NOW - timedelta(minutes=30), NOW)  # Kiara just wrote
    assert not costs.window_followup_due(NOW - timedelta(hours=10), NOW - timedelta(hours=9), NOW)  # too early
    assert not costs.window_followup_due(NOW - timedelta(hours=23, minutes=55), NOW - timedelta(hours=5), NOW)  # too close to the end
    assert not costs.window_followup_due(NOW - timedelta(hours=30), NOW - timedelta(hours=20), NOW)  # closed


def test_only_approved_text_templates_with_at_most_the_first_name():
    payload = {"data": [
        {"name": "kiara_retomada", "language": "pt_BR", "category": "MARKETING", "status": "APPROVED",
         "components": [{"type": "BODY", "text": "Oi {{1}}! Ainda posso ajudar?"}]},
        {"name": "pendente", "language": "pt_BR", "category": "UTILITY", "status": "PENDING", "components": [{"type": "BODY", "text": "x"}]},
        {"name": "com_imagem", "language": "pt_BR", "category": "MARKETING", "status": "APPROVED",
         "components": [{"type": "HEADER", "format": "IMAGE"}, {"type": "BODY", "text": "Promo"}]},
        {"name": "dois_campos", "language": "pt_BR", "category": "UTILITY", "status": "APPROVED",
         "components": [{"type": "BODY", "text": "{{1}} seu pedido {{2}}"}]},
        {"name": "lembrete", "language": "pt_BR", "category": "UTILITY", "status": "APPROVED",
         "components": [{"type": "BODY", "text": "Seu atendimento continua aberto."}]},
    ]}
    items = costs.parse_templates(payload)
    assert [item["name"] for item in items] == ["kiara_retomada", "lembrete"]
    assert items[0]["params"] == 1 and items[0]["category"] == "marketing" and items[1]["params"] == 0
    body = costs.template_payload(items[0], "5511999990000", "Ana Paula Lima")
    assert body["template"]["components"][0]["parameters"] == [{"type": "text", "text": "Ana"}]
    assert "components" not in costs.template_payload(items[1], "5511999990000", "Ana")["template"]
    assert costs.render(items[0], "") == "Oi tudo bem! Ainda posso ajudar?"
    with pytest.raises(ValueError):
        costs.template_payload({"name": "Bad Name", "language": "pt_BR"}, "1", "a")


def test_month_summary_counts_real_cost_and_what_was_saved():
    rows = [
        {"kind": "message", "category": "service", "pricing_type": "free_customer_service", "billable": False, "n": 600},
        {"kind": "message", "category": "service", "pricing_type": "regular", "billable": True, "n": 10},
        {"kind": "message", "category": "marketing", "pricing_type": "regular", "billable": True, "n": 5},
        {"kind": "message", "category": "marketing", "pricing_type": "free_entry_point", "billable": False, "n": 3},
        {"kind": "merged", "category": "", "pricing_type": "", "billable": False, "n": 200},
        {"kind": "window_followup", "category": "", "pricing_type": "", "billable": False, "n": 40},
    ]
    result = costs.summarize(rows)
    rates = costs.rates()
    assert result["paid"] == 15 and result["free_service"] == 600 and result["free_entry_point"] == 3
    assert result["cost"] == round(10 * rates["service"] + 5 * rates["marketing"], 2)
    saved = 600 * rates["service"] + 3 * rates["marketing"] + 200 * rates["service"] + 40 * (rates["marketing"] - rates["service"])
    assert result["saved"] == round(saved, 2) and result["saved_percent"] > 80
    assert result["free_service_left"] == 1000 - 600 - 10
    assert costs.summarize([])["saved_percent"] == 0


def test_rates_can_be_updated_without_a_deploy(monkeypatch):
    monkeypatch.setenv("KIARA_META_RATES_BRL", '{"marketing": 0.4, "unknown": 9, "service": "x"}')
    assert costs.rates()["marketing"] == 0.4 and costs.rates()["service"] == 0.035
    monkeypatch.setenv("KIARA_META_RATES_BRL", "not json")
    assert costs.rates()["marketing"] == 0.3217
    assert costs.rate_for("marketing_lite") == 0.3217 and costs.rate_for("") == 0.035


def test_status_events_read_only_this_number():
    def payload(number):
        return {"entry": [{"changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": number}, "statuses": [
            {"id": "wamid.1", "status": "sent", "pricing": {"billable": True, "category": "utility", "type": "regular"}},
            {"id": "wamid.2", "status": "read"}]}}]}]}
    assert costs.status_events(payload("123"), "123") == [{"message_id": "wamid.1", "category": "utility", "pricing_type": "regular", "billable": True}]
    assert costs.status_events(payload("999"), "123") == []
