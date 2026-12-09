from kiara_api.hunter_research import (
    audit_findings, is_page_audit_marker, page_audit_markers, site_markers, slow_marker, website_opportunity,
)

GOOD = ("<html><head><title>Clínica Sorriso | Dentista em Porto Alegre</title>"
        '<meta name="viewport" content="width=device-width"><meta name="description" content="Dentista no centro.">'
        "</head><body>" + "conteúdo " * 100 + "</body></html>")
BAD = "<html><head><title></title></head><body>" + "texto " * 200 + "</body></html>"


def test_a_well_built_page_has_no_findings():
    assert page_audit_markers(GOOD) == []
    assert audit_findings(site_markers(GOOD)) == []


def test_a_page_without_viewport_title_and_description_is_flagged_in_plain_words():
    texts = [text for _, text in audit_findings(site_markers(BAD))]
    assert "Site não se adapta ao celular" in texts
    assert "Sem título e descrição para aparecer no Google" in texts


def test_description_written_with_content_first_still_counts():
    page = GOOD.replace('<meta name="description" content="Dentista no centro.">',
                        '<meta content="Dentista no centro." name="description">')
    assert page_audit_markers(page) == []


def test_slowness_is_measured_not_guessed():
    assert slow_marker(1.2) == []
    texts = [text for _, text in audit_findings(slow_marker(6.4))]
    assert texts == ["Site lento: levou 6,4 s para abrir"]


def test_fragments_are_never_audited():
    assert page_audit_markers("<div>oi</div>") == []


def test_only_the_home_page_counts_and_score_drops():
    home = site_markers(GOOD)
    child = site_markers(BAD)
    combined = home + [link for link in child if not is_page_audit_marker(link)]
    assert audit_findings(combined) == []
    score_good, _ = website_opportunity("https://a.com.br", "x " * 200 + " contato@a.com.br https://wa.me/5551999999999",
                                        ["https://a.com.br/a", "https://a.com.br/b", *home])
    score_bad, signals = website_opportunity("https://a.com.br", "x " * 200 + " contato@a.com.br https://wa.me/5551999999999",
                                             ["https://a.com.br/a", "https://a.com.br/b", *child])
    assert score_bad < score_good
    assert "Site não se adapta ao celular" in signals
