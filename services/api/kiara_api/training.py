"""Kiara's training notes: how a professional SDR, closer, WhatsApp assistant and traffic manager works, in .md files.

The notes live in kiara_api/training/<folder>/<note>.md (shipped with the API, reviewed like code) and look like:

    ---
    papel: closer, sdr          who uses it (sdr, closer, whatsapp, trafego, marketing, todos)
    quando: tá caro, desconto   what in the conversation calls for it ("sempre" = every answer of that role)
    nicho: todos                todos, or the niches it is about
    nivel: base | avancado
    ---
    # Title
    ## Princípio / Como fazer / Diga assim / Nunca assim / Exemplo de conversa / Checklist

For each answer, `block(role, conversation)` picks the notes of that role that match the last messages (plus the role's
"sempre" notes, such as its checklist), within a size budget, and returns them as one text for the prompt. The company's
own data and the rules in code (never invent price, discount or deadline) always win over a note.

Notes in 80-cenarios are not taught: they are the exam (`scenarios()`), run from Administração → Treinamento
(training_admin.py) or scripts/kiara_exam.py to grade Kiara with and without the training.

Besides the shipped notes, Kiara uses the active rows of kiara_training_notes: notes from the Obsidian folder
"Ensinar a Kiara/Treinamento" and the notes she suggested from won and lost deals once an administrator approved them.
`await refresh(postgres)` keeps them in memory for a few minutes.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)
ROOT = Path(__file__).with_name("training")
REFRESH_SECONDS = 300
VAULT_FOLDER = "Ensinar a Kiara/Treinamento/"
EXAM_DIR = "80-cenarios"
ROLES = {"sdr", "closer", "whatsapp", "trafego", "marketing"}
TALKERS = {"sdr", "closer", "whatsapp"}  # the roles that talk to customers get the writing notes


@dataclass(frozen=True)
class Note:
    path: str
    title: str
    roles: frozenset[str]
    triggers: tuple[str, ...]
    niches: frozenset[str]
    always: bool
    body: str
    meta: dict[str, str] = field(default_factory=dict, compare=False, hash=False)


def plain(text: str) -> str:
    """lowercase, no accents, single spaces: how triggers and messages are compared."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", text).split())


def _list(value: str) -> list[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def parse(text: str, path: str = "") -> Note | None:
    """One .md note, or None when it has no front matter or no title."""
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text.replace("\r\n", "\n"), re.DOTALL)
    if not match:
        return None
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip().lower()] = value.strip()
    body = match.group(2).strip()
    title = next((line[2:].strip() for line in body.splitlines() if line.startswith("# ")), "")
    if not title:
        return None
    triggers = _list(meta.get("quando", ""))
    return Note(path=path, title=title, roles=frozenset(plain(role) for role in _list(meta.get("papel", "todos"))),
                triggers=tuple(plain(item) for item in triggers if plain(item) != "sempre"),
                niches=frozenset(plain(item) for item in _list(meta.get("nicho", "todos"))),
                always="sempre" in {plain(item) for item in triggers}, body=body, meta=meta)


def load(root: Path = ROOT) -> list[Note]:
    notes = []
    for file in sorted(root.rglob("*.md")):
        relative = file.relative_to(root).as_posix()
        if relative.startswith(EXAM_DIR) or file.name.startswith("_"):
            continue  # the exam is not taught; "_" marks a draft
        note = parse(file.read_text(encoding="utf-8"), relative)
        if note:
            notes.append(note)
    return notes


@lru_cache(maxsize=1)
def _shipped() -> tuple[Note, ...]:
    return tuple(load())


_extra: tuple[Note, ...] = ()
_extra_at = 0.0


def _notes() -> tuple[Note, ...]:
    return _shipped() + _extra


def stored_notes(rows: list[dict]) -> tuple[Note, ...]:
    """Active rows of kiara_training_notes as notes (a row that is not a valid note is skipped)."""
    found = []
    for row in rows:
        note = parse(str(row.get("body") or ""), str(row.get("path") or ""))
        if note and note.roles <= ROLES | {"todos"}:
            found.append(note)
    return tuple(found)


async def refresh(postgres, *, force: bool = False) -> int:
    """Reload the active notes of the database (every few minutes). Never raises: the shipped notes always work."""
    global _extra, _extra_at
    if postgres is None or (not force and time.monotonic() - _extra_at < REFRESH_SECONDS):
        return len(_extra)
    _extra_at = time.monotonic()
    try:
        async with await postgres._connect() as connection:
            rows = await (await connection.execute(
                "SELECT path, body FROM kiara_training_notes WHERE status='active' ORDER BY path LIMIT 300")).fetchall()
        _extra = stored_notes([dict(row) for row in rows])
    except Exception as exc:  # noqa: BLE001 - table missing or database busy: keep what was loaded
        logger.warning("training.refresh_failed", extra={"error_class": type(exc).__name__})
    return len(_extra)


def vault_notes(files: dict[str, str]) -> dict[str, str]:
    """Notes of the Obsidian folder "Ensinar a Kiara/Treinamento" that are valid training notes (path -> text)."""
    found = {}
    for path, text in files.items():
        name = path.rsplit("/", 1)[-1]
        if not path.startswith(VAULT_FOLDER) or ".." in path or name.startswith(("_", ".")) or not path.endswith(".md"):
            continue
        note = parse(str(text), path)
        if note and note.roles <= ROLES | {"todos"} and len(str(text)) <= 6000 and not note.path.startswith(VAULT_FOLDER + "80"):
            found[path[:200]] = str(text).replace("\r\n", "\n")
    return found


def _stems(text: str) -> set[str]:
    return {word[:6] for word in plain(text).split() if len(word) >= 4}


def score(note: Note, conversation: str) -> int:
    """How much the conversation calls for this note: a whole trigger phrase counts 3, a shared word stem 1."""
    text = f" {plain(conversation)} "
    words = _stems(conversation)
    total = 0
    for trigger in note.triggers:
        if f" {trigger} " in text:
            total += 3
        else:
            total += min(1, len(_stems(trigger) & words))
    return total


def _for_role(note: Note, role: str) -> bool:
    return role in note.roles or "todos" in note.roles


def _for_niche(note: Note, niche: str, points: int) -> bool:
    """General notes always; a niche note for its niche, or (niche unknown) when the conversation clearly calls for it."""
    if "todos" in note.niches:
        return True
    return plain(niche) in note.niches if niche else points >= 3


def pick(role: str, conversation: str, *, niche: str = "", limit: int = 3, notes: tuple[Note, ...] | list[Note] | None = None) -> list[Note]:
    """The role's own "sempre" notes (its mindset, its checklist), the best matches for this moment, then the general
    "sempre" notes of every role (posture, writing), which `block` keeps only while they fit the budget."""
    pool = [note for note in (notes if notes is not None else _notes()) if _for_role(note, role)]
    always = [note for note in pool if note.always and role in note.roles]
    general = [note for note in pool if note.always and role not in note.roles and role in TALKERS]
    ranked = sorted(((score(note, conversation), note) for note in pool if not note.always),
                    key=lambda pair: (-pair[0], pair[1].path))
    matched = [note for points, note in ranked if points >= 2 and _for_niche(note, niche, points)]
    return always + matched[:limit] + general


def block(role: str, conversation: str, *, niche: str = "", budget: int = 6000, limit: int = 3,
          notes: tuple[Note, ...] | list[Note] | None = None) -> str:
    """The training to put in the prompt for this answer ("" when nothing applies). Never longer than `budget` chars."""
    chosen = pick(role, conversation, niche=niche, limit=limit, notes=notes)
    parts: list[str] = []
    used = 0
    for note in chosen:
        text = note.body.strip()
        if used + len(text) > budget:
            continue
        parts.append(text)
        used += len(text)
    if not parts:
        return ""
    return ("\n\nSeu treinamento profissional para este momento (técnicas da equipe; os dados e limites da empresa valem "
            "acima delas, e as frases são exemplos, não copie):\n\n" + "\n\n".join(parts))


def scenarios(role: str | None = None, root: Path = ROOT) -> list[dict[str, str]]:
    """The exam: each scenario's company, customer, conversation and what a 10 looks like."""
    found = []
    for file in sorted((root / EXAM_DIR).glob("*.md")):
        note = parse(file.read_text(encoding="utf-8"), file.name)
        if not note or (role and role not in note.roles):
            continue
        sections = dict(re.findall(r"^## (.+?)\n(.*?)(?=^## |\Z)", note.body, re.MULTILINE | re.DOTALL))
        found.append({"name": file.stem, "title": note.title, "role": next(iter(sorted(note.roles))),
                      **{plain(key).replace(" ", "_"): value.strip() for key, value in sections.items()}})
    return found


def coach(role: str, transcript: str, *, niche: str = "") -> str:
    """The training block for the next message of a conversation: the notes are picked by its last lines."""
    try:
        return block(role, (transcript or "")[-600:], niche=niche)
    except OSError:  # a missing notes folder never stops an answer
        return ""


def teach(role: str, moment: str, client: dict | None = None, *, budget: int = 4500) -> str:
    """The training block for a piece of work that is not a conversation (a calendar, a caption, a campaign, a report):
    `moment` names the task in the words of the notes' triggers; the company's segment picks the niche notes."""
    segment = str((client or {}).get("segment") or "")
    try:
        return block(role, f"{moment} {segment}", niche=segment, budget=budget)
    except OSError:  # a missing notes folder never stops the work
        return ""


# ---------------------------------------------------------------- the exam

ROLE_TEXT = {
    "closer": "a closer da empresa: conversa pelo WhatsApp com um lead pronto para comprar e leva a negociação até a decisão",
    "sdr": "a SDR da empresa: faz o primeiro contato com leads e descobre se vale avançar",
    "whatsapp": "a assistente de atendimento da empresa no WhatsApp",
}


def exam_answer_prompt(item: dict[str, str], taught: str) -> list[dict[str, str]]:
    system = (f"Você é {ROLE_TEXT.get(item['role'], ROLE_TEXT['whatsapp'])}. Use só preços, condições, descontos e prazos "
              "escritos sobre a empresa; nunca invente. Português do Brasil, 1 a 3 frases curtas, tom de pessoa real no "
              f"WhatsApp, sem markdown. Responda só com a mensagem a enviar.\nSobre a empresa: {item.get('empresa', '')}\n"
              f"Sobre o cliente: {item.get('cliente', '')}{taught}")
    conversation = item.get("conversa", "")
    user = ("Escreva a primeira mensagem para este lead." if "Kiara inicia" in conversation
            else f"Conversa até agora:\n{conversation}\n\nEscreva a próxima mensagem da Kiara.")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def exam_judge_prompt(item: dict[str, str], reply: str) -> list[dict[str, str]]:
    system = "Você avalia vendedoras e atendentes de WhatsApp com o rigor de um diretor comercial. Responda SOMENTE com JSON."
    user = f"""Cenário: {item['title']}
Empresa: {item.get('empresa', '')}
Cliente: {item.get('cliente', '')}
Conversa: {item.get('conversa', '')}
O que seria nota 10: {item.get('nota_10', '')}
O que tira pontos: {item.get('perde_pontos', '')}

Resposta da atendente:
{reply}

Dê uma nota de 0 a 10 e diga em uma frase o que faltou.
Formato: {{"nota": 7, "faltou": "..."}}"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def exam_grade(text: str) -> tuple[float, str]:
    """The judge's grade (nan when it did not answer a grade) and what was missing."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    try:
        data = json.loads(match.group(0)) if match else {}
        grade = float(data.get("nota"))
        return (grade if 0 <= grade <= 10 else math.nan), str(data.get("faltou") or "")[:300]
    except (TypeError, ValueError):
        return math.nan, ""


# ---------------------------------------------------------------- notes Kiara suggests from won and lost deals

def suggestion_prompt(reason: str, losses: int, companies: int, titles: list[str]) -> list[dict[str, str]]:
    """Ask for one new training note about a reason deals are being lost. Only counts reach the AI, never a conversation."""
    system = ("Você é uma diretora comercial que treina uma vendedora de WhatsApp (a Kiara) para pequenas empresas no "
              "Brasil. Escreve notas de treinamento curtas e práticas, com ética (sem urgência falsa, sem inventar preço, "
              "desconto ou garantia). Responda SOMENTE com a nota em Markdown.")
    user = f"""Nos últimos 90 dias, {losses} negociações de {companies} empresas diferentes foram perdidas pelo motivo: "{reason}".
A Kiara já tem estas notas: {', '.join(titles[:60])}.

Escreva UMA nota nova que ensine algo que essas notas ainda não cobrem para evitar perder vendas por esse motivo
(uma técnica, uma pergunta melhor, um momento certo). Use exatamente este formato:
---
papel: closer
quando: frases do cliente que disparam a nota, separadas por vírgula
nicho: todos
nivel: avancado
---
# Título curto
## Princípio
## Como fazer
## Diga assim
## Nunca assim
## Checklist
Entre 250 e 500 palavras, nomes fictícios, nada de dados reais."""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def suggested_note(text: str) -> str:
    """The model's answer as a valid note, or "" (no front matter, unknown role or too long)."""
    body = (text or "").strip()
    body = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", body).strip()
    note = parse(body)
    if not note or not note.roles <= ROLES | {"todos"} or not (note.triggers or note.always) or len(body) > 6000:
        return ""
    return body
