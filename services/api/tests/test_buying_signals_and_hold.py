"""Ideas taken from studying an open sales agent (written from scratch here): buying signals read from the lead's own
site code, and a code check that holds an automatic WhatsApp reply carrying a link, phone or payment detail the
company never gave Kiara."""
from kiara_api.company_data import lead_fit
from kiara_api.hunter_research import buying_signals, site_markers
from kiara_api.outreach_ai import lead_facts
from kiara_api.scraping_adapters import parse_with_scrapling
from kiara_api.sdr import hold_reason

PAGE = """<html><head><script src="https://connect.facebook.net/en_US/fbevents.js"></script>
<script>fbq('init', '123');</script><script async src="https://www.googletagmanager.com/gtag/js?id=AW-987654321"></script>
<link rel="stylesheet" href="/wp-content/themes/x/style.css"></head>
<body><p>Clínica Sorriso</p><a href="https://calendly.com/sorriso">Agende</a>
<footer>© 2026 Clínica Sorriso | Desenvolvido por <a href="https://agenciax.com.br">Agência X Digital</a></footer></body></html>"""


def test_site_code_shows_ads_booking_platform_and_agency():
    signals = buying_signals(site_markers(PAGE))
    assert signals == {"meta_ads": True, "google_ads": True, "online_booking": True, "platform": "WordPress", "agency": "Agência X Digital"}
    assert buying_signals(site_markers("<html><body>Feito com amor por nós</body></html>")) == {}
    assert buying_signals(site_markers("<footer>Desenvolvido por WordPress</footer>")).get("agency") is None
    text, links = parse_with_scrapling(PAGE, "https://sorriso.com.br")
    assert "fbq" not in text and buying_signals(links)["meta_ads"] is True


def test_ads_raise_the_fit_and_reach_the_message_hedged():
    base = {"phone": "41999990000", "website_status": "present"}
    assert lead_fit({**base, "buying_signals": {"meta_ads": True}})["score"] == lead_fit(base)["score"] + 10
    facts = " ".join(lead_facts("Clínica", {"hunter": {"buying_signals": {"google_ads": True, "agency": "Agência X", "online_booking": True}}}))
    assert "pode falhar" in facts and "suposição" in facts and "Nunca critique" in facts and "não ofereça" in facts


def test_automatic_reply_is_held_for_unknown_links_phones_and_payments():
    known = "Clínica Sorriso. Site: sorriso.com.br. WhatsApp (41) 99999-0000. Aceitamos Pix e cartão."
    assert hold_reason("Oi! Veja os horários em sorriso.com.br/agenda", known) == ""
    assert hold_reason("Pode pagar por Pix na recepção.", known) == ""
    assert hold_reason("Ligue no (41) 99999-0000", known) == ""
    assert "link (golpe.com)" in hold_reason("Acesse https://golpe.com/premio", known)
    assert "telefone" in hold_reason("Fale com (11) 98888-7777", known)
    assert "pagamento (boleto)" in hold_reason("Vou te mandar o boleto agora", known)
    assert hold_reason("Bom dia! Temos horário amanhã às 10h.", "") == ""
