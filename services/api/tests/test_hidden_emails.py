"""E-mails sites hide from robots but show people: mailto links, Cloudflare protection, spelled-out addresses."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from kiara_api.hunter import _PublicHtmlParser
from kiara_api.hunter_research import decode_cfemail, extract_contacts
from kiara_api.scraping_adapters import parse_with_scrapling


def protect(address: str, key: int = 0x2B) -> str:
    return (bytes([key]) + bytes(byte ^ key for byte in address.encode())).hex()


def test_cloudflare_protection_is_decoded():
    assert decode_cfemail(protect("contato@padaria.com.br")) == "contato@padaria.com.br"
    assert decode_cfemail("zz") is None and decode_cfemail(protect("nao-e-email")) is None
    link = "https://padaria.com.br/cdn-cgi/l/email-protection#" + protect("vendas@padaria.com.br")
    assert extract_contacts("", [link])["email"] == "vendas@padaria.com.br"


def test_protected_attribute_is_read_by_both_parsers():
    page = (f'<body><p>E-mail: <a href="/cdn-cgi/l/email-protection" data-cfemail="{protect("oi@clinica.com.br")}">'
            "[email&#160;protected]</a></p></body>")
    text, links = parse_with_scrapling(page, "https://clinica.com.br/")
    assert extract_contacts(text, links)["email"] == "oi@clinica.com.br"
    parser = _PublicHtmlParser("https://clinica.com.br/")
    parser.feed(page)
    assert extract_contacts(" ".join(parser.text), parser.links)["email"] == "oi@clinica.com.br"


def test_mailto_and_spelled_addresses():
    assert extract_contacts("", ["mailto:Atendimento@Loja.com.br?subject=Oi"])["email"] == "atendimento@loja.com.br"
    assert extract_contacts("contato [at] padaria [dot] com [dot] br", [])["email"] == "contato@padaria.com.br"
    assert extract_contacts("Escreva: vendas(arroba)padaria.com.br.", [])["email"] == "vendas@padaria.com.br"


def test_ordinary_text_never_becomes_an_email():
    for text in ("Contact us at padaria.com.br today", "Vamos ao ponto: abrimos às 7", "logo [at] 2x.png"):
        assert "email" not in extract_contacts(text, [])
    assert "email" not in extract_contacts("", ["mailto:logo@2x.png", "https://site.com.br/cdn-cgi/l/email-protection#ff"])


def test_visible_address_still_comes_first():
    found = extract_contacts("Fale com comercial@empresa.com.br", ["mailto:outro@empresa.com.br"])
    assert found["email"] == "comercial@empresa.com.br"
