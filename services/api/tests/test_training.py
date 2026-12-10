"""Kiara's training notes (.md): every note is well formed and each answer gets the notes that fit the moment."""
from kiara_api import training


def test_every_note_is_well_formed():
    notes = training.load()
    assert len(notes) >= 30
    for note in notes:
        assert note.roles and note.title, note.path
        assert note.roles <= training.ROLES | {"todos"}, note.path
        assert note.always or note.triggers, f"{note.path}: sem 'quando'"
        if not note.path.startswith("90-checklists"):
            assert "## Princípio" in note.body and "## Checklist" in note.body, note.path
        assert len(note.body) < 4500, f"{note.path}: nota longa demais"


def test_the_closer_gets_the_price_objection_when_the_customer_says_it_is_expensive():
    chosen = [note.path for note in training.pick("closer", "Cliente: vi a proposta, achei bem caro")]
    assert "90-checklists/checklist-closer.md" in chosen  # the role's own checklist, always
    assert "20-closer/objecao-ta-caro.md" in chosen
    assert "90-checklists/checklist-sdr.md" not in chosen  # another role's checklist never comes along


def test_buying_signals_and_think_it_over_are_recognized():
    assert "20-closer/sinais-de-compra.md" in [note.path for note in training.pick("closer", "parcela no cartão?")]
    assert "20-closer/objecao-vou-pensar.md" in [note.path for note in training.pick("closer", "legal, vou pensar e te aviso")]
    assert "20-closer/objecao-falar-com-alguem.md" in [note.path for note in training.pick("closer", "preciso ver com meu marido")]


def test_niche_notes_only_come_for_their_niche_unless_the_conversation_names_it():
    dental = [note.path for note in training.pick("closer", "tenho medo do tratamento", niche="odontologia")]
    assert "60-nichos/saude-e-estetica.md" in dental
    garage = [note.path for note in training.pick("closer", "tenho medo do tratamento", niche="oficina")]
    assert "60-nichos/saude-e-estetica.md" not in garage


def test_the_block_fits_the_budget_and_is_empty_when_nothing_applies():
    text = training.block("closer", "achei caro, vou pensar, preciso falar com meu sócio", budget=3000)
    assert 0 < len(text) <= 3300 and "treinamento profissional" in text
    assert training.block("nenhum-papel", "oi") == ""


def test_the_exam_is_not_taught_but_can_be_read():
    assert not any(note.path.startswith("80-cenarios") for note in training.load())
    exam = training.scenarios("closer")
    assert len(exam) >= 5 and all(item["conversa"] and item["nota_10"] for item in exam)


def test_a_draft_or_broken_note_is_ignored():
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        _draft_and_broken(Path(folder))


def _draft_and_broken(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "_rascunho.md").write_text("---\npapel: closer\nquando: caro\n---\n# Rascunho\n", encoding="utf-8")
    (tmp_path / "a" / "sem-cabecalho.md").write_text("# Só título\n", encoding="utf-8")
    (tmp_path / "a" / "boa.md").write_text("---\npapel: closer\nquando: caro\n---\n# Boa\n## Princípio\nx\n", encoding="utf-8")
    assert [note.title for note in training.load(tmp_path)] == ["Boa"]


def test_every_marketing_task_gets_its_own_note():
    from kiara_api import training as t
    tasks = {
        "plano de marketing posicionamento público pilares de conteúdo metas": "plano-de-marketing",
        "legenda gancho chamada para ação reels": "legendas-que-vendem",
        "calendário editorial pilares datas comemorativas legenda reels": "calendario-editorial",
        "campanha completa lançamento oferta aquecimento reels roteiro": "campanha-completa",
        "revisar revisão antes de publicar": "revisao-antes-de-publicar",
        "relatório resultados métricas o que funcionou": "resultados-e-relatorio",
    }
    for moment, note in tasks.items():
        paths = [item.path for item in t.pick("marketing", moment)]
        assert paths[0].endswith("postura-do-marketing.md") and any(note in path for path in paths), moment
        assert len(t.teach("marketing", moment)) <= 4700
    assert any("anuncio-para-whatsapp" in item.path for item in t.pick("trafego", "impulsionar objetivo conversas no whatsapp"))
