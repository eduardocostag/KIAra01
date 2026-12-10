"""Administração → Treinamento against the disposable test database: Obsidian notes, the exam and suggested notes."""
import asyncio
import json
import os
from datetime import UTC, datetime

import pytest
from kiara_api import training
from kiara_api.adapters.postgres import PostgresRepository
from kiara_api.training_admin import TrainingService, loss_totals

URL = os.getenv("KIARA_PG_APP_TEST_URL", "")
OWNER_URL = os.getenv("KIARA_PG_TEST_URL", "")
NOTE = """---
papel: closer
quando: frete, entrega, prazo de entrega
nicho: todos
---
# Objeção de frete
## Princípio
Frete pesa mais quando aparece no fim.
## Checklist
- Falei do frete antes do total?
"""


def run(coroutine):
    return asyncio.run(coroutine)


def test_loss_reasons_are_merged_as_counts_per_company():
    totals = loss_totals([{"preco": 3, "prazo": 1}, {"preco": 2}, {"concorrente": 0}])
    assert totals == [{"reason": "preco", "losses": 5, "companies": 2}, {"reason": "prazo", "losses": 1, "companies": 1}]


def test_vault_notes_keep_only_valid_training_notes():
    files = {"Ensinar a Kiara/Treinamento/frete.md": NOTE, "Ensinar a Kiara/Treinamento/_rascunho.md": NOTE,
             "Ensinar a Kiara/Outra pasta/frete.md": NOTE, "Ensinar a Kiara/Treinamento/sem-cabecalho.md": "# Só título"}
    assert list(training.vault_notes(files)) == ["Ensinar a Kiara/Treinamento/frete.md"]
    assert training.suggested_note("```markdown\n" + NOTE + "```").startswith("---")
    assert training.suggested_note("# sem cabeçalho") == ""


@pytest.mark.skipif(not URL or "55432" not in URL or "55432" not in OWNER_URL, reason="needs the disposable test database")
def test_obsidian_notes_suggestions_and_the_exam():
    import psycopg

    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        db.execute("DELETE FROM kiara_training_notes")
        db.execute("DELETE FROM kiara_training_exams")
    asked = []

    async def ask(messages):
        prompt = messages[-1]["content"]
        asked.append(prompt)
        if "negociações de" in prompt:
            return NOTE.replace("Objeção de frete", "Preço no fim da conversa").replace("frete, entrega, prazo de entrega", "achei caro no fim")
        if "Resposta da atendente" in prompt:
            return json.dumps({"nota": 9 if "parcel" in prompt.split("Resposta da atendente:")[1] else 4, "faltou": "pedir a decisão"})
        return "Entendo! Dá pra parcelar em 3x sem juros. Fechamos?" if "treinamento profissional" in messages[0]["content"] else "Ok."

    service = TrainingService(PostgresRepository(URL), ask=ask, now=lambda: datetime(2026, 12, 9, tzinfo=UTC))
    assert run(service.save_vault({"Ensinar a Kiara/Treinamento/frete.md": NOTE})) == 1
    assert "Ensinar a Kiara/Treinamento/frete.md" in [note.path for note in training.pick("closer", "e o frete? qual o prazo de entrega")]

    # only counts reach the AI; a reason needs 2 companies and 3 losses
    assert run(service.suggest([{"preco": 2}]))["suggested"] == 0
    assert run(service.suggest([{"preco": 2}, {"preco": 1, "prazo": 5}]))["suggested"] == 1
    assert "3 negociações de 2 empresas" in asked[-1]
    assert run(service.suggest([{"preco": 2}, {"preco": 1}]))["suggested"] == 0  # not again within two weeks
    overview = run(service.overview())
    suggestion = overview["suggestions"][0]
    assert suggestion["title"] == "Preço no fim da conversa" and "2 empresas" in suggestion["reason"]
    assert "Preço no fim da conversa" not in [note.title for note in training.pick("closer", "achei caro no fim")]
    run(service.decide(suggestion["id"], True))
    assert "Preço no fim da conversa" in [note.title for note in training.pick("closer", "achei caro no fim")]

    result = run(service.exam("closer-ta-caro"))
    assert result["without"]["grade"] == 4 and result["with"]["grade"] == 9 and result["notes"] >= 2
    last = next(item for item in run(service.overview())["scenarios"] if item["name"] == "closer-ta-caro")["last"]
    assert last["with_grade"] == 9.0 and last["without_grade"] == 4.0
