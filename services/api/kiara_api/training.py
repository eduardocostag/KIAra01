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

Notes in 80-cenarios are not taught: they are the exam (`scenarios()`), used by scripts/kiara_exam.py to grade Kiara.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).with_name("training")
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
def _notes() -> tuple[Note, ...]:
    return tuple(load())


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
