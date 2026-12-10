"""Kiara keeps learning: lessons per workspace and general patterns without personal data.

Every few hours the Debian worker calls POST /v1/learning/internal/tick (worker token). For each workspace in
the registry (learning_workspaces) it reads, inside that workspace's own RLS transaction, how its lead searches
turned out: per niche and city, how many results came, how many became leads in the funnel and how many
advanced (contacted, qualified, opportunity, won). From that:

- the workspace gets up to 5 short lessons in kiara_memories (source 'learned'), e.g. which niches work best
  for it and which ones waste searches. They reach the chat with the other memories and show on "Minha empresa";
- the general table kiara_patterns gets only counts per niche and city and how many workspaces contributed.
  Patterns from at least MIN_WORKSPACES workspaces are shown to everyone (chat and the Obsidian vault).

GET /v1/learning/internal/vault returns the Obsidian notes (Markdown with [[links]]) the worker writes on Debian.
PUT /v1/learning/internal/guides receives the notes the Kiara team writes in the vault folder "Ensinar a Kiara"
(the whole folder each time: notes that disappeared are removed). The chat reads them as general guidance for
every workspace, after that workspace's own memory. Notes directly in the folder go to every conversation; notes
in subfolders are skills: their titles are always listed and the full text goes only to conversations about them.
Chat history stays in each person's browser; what Kiara learns from chats comes from [[LEMBRAR]] (memory.py).
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import re
import time
import unicodedata
from collections import defaultdict
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from .adapters.postgres import PostgresRepository, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .lead_model import MODEL_NAME, NEGATIVE_AFTER_DAYS
from .lead_model import features as lead_features
from .lead_model import fit as fit_lead_model
from .search_learning import (
    ALL_NICHES,
    MIN_TERM_PROFILES,
    MIN_TERM_WORKSPACES,
    PAID_SEARCH_TOOLS,
    TERMS_PER_SEARCH,
    niche_key,
    skip_paid_tools,
    workspace_key,
)

logger = logging.getLogger(__name__)
MIN_WORKSPACES = 2          # a general pattern needs at least this many workspaces (no single client is exposed)
MAX_WORKSPACES = 300        # per tick
LESSONS = 5
ADVANCED = ("contacted", "qualified", "opportunity", "won")
_UUID = r"^[0-9a-fA-F-]{36}$"
GUIDES_DIR = "Ensinar a Kiara"
MAX_GUIDES = 150
GUIDE_CHARS = 3000          # per note, after cleaning
GUIDES_TOTAL = 12000        # all notes together in one chat prompt
CHAT_CACHE_SECONDS = 300    # patterns + guides kept in memory for the chat
SKILLS_PER_CHAT = 4         # skill notes (subfolders) chosen by relevance to the conversation
_STOPWORDS = frozenset("""para como mais porque quando onde qual quais sobre esta este isso essa esse estou voce voces
pode posso fazer tenho temos minha meu meus minhas seus suas uma umas uns dos das nos nas com sem que kiara favor
agora aqui ainda tambem muito pouco tudo todo toda todos todas preciso quero queria""".split())
_GUIDE_PATH = re.compile(r"^Ensinar a Kiara/[^/][^\\]{0,150}\.md$")
# Lines with what looks like a real secret value are dropped (a note may still talk about passwords in general).
_SECRET_VALUE = re.compile(r"\b(?:\d[ .-]?){13,19}\b|\bsk-[A-Za-z0-9_-]{8,}|\bhf_[A-Za-z0-9]{8,}|\bgh[pousr]_[A-Za-z0-9]{8,}|"
                           r"\b(?:senha|password|token|api[\s_-]?key)\s*[:=]\s*\S+", re.IGNORECASE)

SEARCH_STATS = f"""
SELECT s.query, coalesce(s.location, '') AS location, count(DISTINCT s.id) AS searches, count(r.id) AS results,
       count(r.id) FILTER (WHERE coalesce(r.public_data->>'whatsapp_url', '') <> '') AS with_whatsapp,
       count(r.id) FILTER (WHERE r.public_data->>'website_status' = 'not_listed') AS without_website,
       count(p.id) AS added,
       count(p.id) FILTER (WHERE p.stage IN ('contacted', 'qualified', 'opportunity', 'won')) AS advanced,
       count(p.id) FILTER (WHERE p.stage = 'won') AS won
FROM hunter_searches s
LEFT JOIN hunter_results r ON r.organization_id = s.organization_id AND r.search_id = s.id
LEFT JOIN pipeline_entries p ON p.organization_id = s.organization_id
     AND (r.public_data->>'pipeline_entry_id') ~ '{_UUID}'
     AND p.id = (r.public_data->>'pipeline_entry_id')::uuid
WHERE s.organization_id = %s AND s.status = 'completed' AND s.created_at > now() - interval '180 days'
GROUP BY s.query, coalesce(s.location, '')
"""


# Leads found by Kiara that a salesperson approached, with what happened next (lead_model). Read per workspace,
# inside its own RLS transaction; only the business traits and the outcome leave it.
LEAD_OUTCOMES = f"""
WITH touched AS (
  SELECT pipeline_entry_id, min(created_at) AS first_at FROM outreach_activities
   WHERE organization_id=%(org)s AND status IN ('sent', 'replied', 'no_response') GROUP BY pipeline_entry_id
  UNION ALL
  SELECT pipeline_entry_id, min(created_at) FROM pipeline_stage_events
   WHERE organization_id=%(org)s AND to_stage='contacted' GROUP BY pipeline_entry_id
), first_touch AS (SELECT pipeline_entry_id, min(first_at) AS first_at FROM touched GROUP BY pipeline_entry_id),
answered AS (
  SELECT pipeline_entry_id FROM outreach_activities WHERE organization_id=%(org)s AND status='replied'
  UNION
  SELECT e.pipeline_entry_id FROM pipeline_stage_events e JOIN first_touch f USING (pipeline_entry_id)
   WHERE e.organization_id=%(org)s AND (e.to_stage IN ('opportunity', 'won') OR (e.to_stage='qualified' AND e.created_at >= f.first_at))
)
SELECT DISTINCT ON (f.pipeline_entry_id) r.source, r.public_data, f.first_at, (a.pipeline_entry_id IS NOT NULL) AS answered
FROM first_touch f
JOIN hunter_results r ON r.organization_id=%(org)s AND r.public_data->>'pipeline_entry_id' = f.pipeline_entry_id::text
LEFT JOIN answered a ON a.pipeline_entry_id = f.pipeline_entry_id
WHERE r.created_at > now() - interval '365 days'
  AND (a.pipeline_entry_id IS NOT NULL OR f.first_at < now() - interval '{NEGATIVE_AFTER_DAYS} days')
ORDER BY f.pipeline_entry_id, r.created_at DESC
LIMIT 3000
"""


def lead_examples(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Outcome rows -> model examples: traits, replied or not, and the score the fixed rules gave."""
    examples = []
    for row in rows:
        data = row.get("public_data") if isinstance(row.get("public_data"), dict) else {}
        rule = data.get("rule_score", data.get("lead_score"))
        examples.append({"at": str(row.get("first_at") or ""), "features": lead_features(data, str(row.get("source") or "")),
                         "label": int(bool(row.get("answered"))), "rule": rule if isinstance(rule, (int, float)) else 0})
    return examples


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text.lower())).strip()


def niche_of(query: str) -> str:
    """'Dentistas sem site em Porto Alegre' -> 'dentistas sem site' (the place lives in `city`)."""
    plain = _plain(query)
    head, separator, _place = plain.rpartition(" em ")
    return ((head if separator and head else plain)[:80].strip()) or "geral"


def city_of(location: str) -> str:
    first = re.split(r"[-,/]", location or "")[0]
    return _plain(first)[:80]


def lessons(rows: list[dict[str, Any]]) -> list[str]:
    """Up to LESSONS short facts for this workspace, best first, then what wastes searches."""
    good = sorted((row for row in rows if row["advanced"] > 0), key=lambda row: (row["advanced"], row["added"]), reverse=True)
    facts = []
    for row in good[:3]:
        where = f" em {row['location']}" if row["location"] else ""
        facts.append(f"Buscas por \"{row['query']}\"{where} trouxeram {row['added']} leads para o funil e {row['advanced']} "
                     f"avançaram ({row['won']} vendas): é um dos nichos que mais funcionam para este negócio.")
    weak = [row for row in rows if row["searches"] >= 2 and row["results"] >= 10 and row["added"] == 0]
    for row in sorted(weak, key=lambda row: row["results"], reverse=True)[:2]:
        where = f" em {row['location']}" if row["location"] else ""
        facts.append(f"Buscas por \"{row['query']}\"{where} trouxeram {row['results']} resultados, mas nenhum virou lead: "
                     "vale ajustar o nicho, a região ou os filtros.")
    total_results = sum(row["results"] for row in rows)
    if total_results >= 30 and len(facts) < LESSONS:
        rate = round(100 * sum(row["with_whatsapp"] for row in rows) / total_results)
        facts.append(f"Nas buscas deste negócio, {rate}% dos resultados têm WhatsApp público.")
    return [fact[:300] for fact in facts[:LESSONS]]


def aggregate(per_workspace: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """General patterns: counts per niche and city, plus how many workspaces contributed. No ids, no names."""
    totals: dict[tuple[str, str], dict[str, Any]] = defaultdict(lambda: {"searches": 0, "results": 0, "with_whatsapp": 0, "without_website": 0,
                                                                          "added": 0, "advanced": 0, "won": 0, "workspaces": 0})
    for rows in per_workspace:
        seen = set()
        for row in rows:
            key = (niche_of(row["query"]), city_of(row["location"]))
            for field in ("searches", "results", "with_whatsapp", "without_website", "added", "advanced", "won"):
                totals[key][field] += int(row[field] or 0)
            seen.add(key)
        for key in seen:
            totals[key]["workspaces"] += 1
    return [{"niche": niche, "city": city, **values} for (niche, city), values in totals.items()]


def pattern_lines(patterns: list[dict[str, Any]], limit: int = 8) -> list[str]:
    shared = [item for item in patterns if item["workspaces"] >= MIN_WORKSPACES and item["results"] >= 10]
    ranked = sorted(shared, key=lambda item: (item["advanced"] / max(1, item["added"]), item["added"]), reverse=True)
    lines = []
    for item in ranked[:limit]:
        where = f" em {item['city'].title()}" if item["city"] else ""
        whatsapp = round(100 * item["with_whatsapp"] / max(1, item["results"]))
        lines.append(f"\"{item['niche']}\"{where}: {item['added']} leads no funil, {item['advanced']} avançaram, "
                     f"{whatsapp}% com WhatsApp público ({item['workspaces']} empresas)")
    return lines


def prompt_block(patterns: list[dict[str, Any]]) -> str:
    lines = pattern_lines(patterns)
    if not lines:
        return ""
    return ("\n\nPadrões gerais de prospecção que a Kiara aprendeu com várias empresas (só números, sem dados pessoais; use "
            "para sugerir nichos e regiões, sem citar outras empresas):\n" + "\n".join(f"- {line}" for line in lines) + "\n")


def clean_guide(text: str) -> str:
    """Note text for the prompt: no front matter, comments, [[link]] brackets or secret-looking lines."""
    text = text.replace("\r\n", "\n").lstrip("\ufeff")
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        text = text[end + 4:] if end != -1 else text
    text = re.sub(r"<!--.*?-->|%%.*?%%", "", text, flags=re.DOTALL)
    text = re.sub(r"!?\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", lambda match: match.group(2) or match.group(1), text)
    lines = [line.rstrip() for line in text.split("\n") if not _SECRET_VALUE.search(line)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:GUIDE_CHARS].strip()


def guide_items(files: dict[str, str]) -> list[dict[str, str]]:
    """Valid notes of the "Ensinar a Kiara" folder. Files starting with "_" are drafts and are skipped."""
    items = []
    for path in sorted(files):
        name = path.rsplit("/", 1)[-1]
        if ".." in path or not _GUIDE_PATH.match(path) or name.startswith(("_", ".")):
            continue
        body = clean_guide(str(files[path]))
        if body:
            items.append({"path": path, "title": name[:-3].strip()[:120] or "Nota", "body": body})
        if len(items) == MAX_GUIDES:
            break
    return items


def _words(text: str) -> set[str]:
    """Content words cut to a 6-letter stem, so "suspeito" meets "suspeitas" and "instavel" meets "instabilidade"."""
    text = re.sub(r"\bwi[\s-]?fi\b", "wifi", text or "", flags=re.IGNORECASE)
    return {word[:6] for word in _plain(text).split() if len(word) >= 4 and word not in _STOPWORDS}


def _skill_area(guide: dict[str, Any]) -> str:
    parts = guide["path"].split("/")
    return parts[1] if len(parts) > 2 else ""


def relevant_skills(guides: list[dict[str, Any]], query: str, limit: int = SKILLS_PER_CHAT) -> list[dict[str, Any]]:
    """Skill notes that match the conversation: title words weigh more than body words."""
    words = _words(query)
    if not words:
        return []
    scored = []
    for guide in guides:
        if not _skill_area(guide):
            continue
        title = _words(guide["title"] + " " + _skill_area(guide))
        score = 3 * len(words & title) + len(words & _words(guide["body"]))
        if score >= 2:
            scored.append((score, guide["path"], guide))
    return [guide for _, _, guide in sorted(scored, key=lambda item: (-item[0], item[1]))[:limit]]


def guides_block(guides: list[dict[str, Any]], query: str = "") -> str:
    if not guides:
        return ""
    core = [guide for guide in guides if not _skill_area(guide)]
    chosen = core + relevant_skills(guides, query)
    parts, used = [], 0
    for guide in chosen:
        part = f"### {guide['title']}\n{guide['body']}"
        if used + len(part) > GUIDES_TOTAL:
            continue
        parts.append(part)
        used += len(part)
    areas: dict[str, list[str]] = defaultdict(list)
    for guide in guides:
        if _skill_area(guide):
            areas[_skill_area(guide)].append(guide["title"])
    index = "; ".join(f"{area}: {', '.join(sorted(titles))}" for area, titles in sorted(areas.items()))[:2500]
    block = ""
    if parts:
        block += ("\n\nOrientações do time da Kiara (valem para todas as empresas; siga quando fizer sentido, com naturalidade, sem dizer "
                  "que vieram de notas; a memória e os dados da empresa da pessoa têm prioridade):\n" + "\n\n".join(parts) + "\n")
    if index:
        block += ("\nAssuntos em que o time da Kiara já te ensinou um procedimento (quando a pessoa pedir ajuda com um deles, guie passo a "
                  "passo; o texto completo aparece acima quando a conversa é sobre ele): " + index + "\n")
    return block


def vault_notes(patterns: list[dict[str, Any]], workspaces: int, now: datetime | None = None,
                guides: list[dict[str, Any]] | None = None) -> dict[str, str]:
    """Obsidian notes (path -> Markdown). Only general patterns: no workspace data ever goes to the vault."""
    stamp = (now or datetime.now(UTC)).strftime("%d/%m/%Y %H:%M UTC")
    shared = [item for item in patterns if item["workspaces"] >= MIN_WORKSPACES]
    notes: dict[str, str] = {}
    by_niche: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in shared:
        by_niche[item["niche"]].append(item)
    for niche, items in by_niche.items():
        rows = "\n".join(f"| {item['city'].title() or '—'} | {item['searches']} | {item['results']} | {item['added']} | {item['advanced']} | {item['won']} | "
                         f"{round(100 * item['with_whatsapp'] / max(1, item['results']))}% | {item['workspaces']} |" for item in sorted(items, key=lambda i: -i["added"]))
        title = niche.title()
        notes[f"Kiara/Nichos/{title}.md"] = (
            f"---\ntags: [kiara, nicho]\natualizado: {stamp}\n---\n# {title}\n\nVoltar para [[Padrões gerais]].\n\n"
            "| Cidade | Buscas | Resultados | No funil | Avançaram | Vendas | Com WhatsApp | Empresas |\n|---|---|---|---|---|---|---|---|\n"
            f"{rows}\n")
    lines = pattern_lines(patterns, limit=20)
    index = "\n".join(f"- [[{item.title()}]]" for item in sorted(by_niche)) or "- Ainda não há nichos com dados de pelo menos duas empresas."
    notes["Kiara/Padrões gerais.md"] = (
        f"---\ntags: [kiara]\natualizado: {stamp}\n---\n# Padrões gerais\n\nO que a Kiara aprendeu com as buscas de {workspaces} empresas "
        f"(só números; um padrão aparece quando pelo menos {MIN_WORKSPACES} empresas buscaram o mesmo nicho).\n\n"
        "## O que mais funciona\n" + ("\n".join(f"- {line}" for line in lines) or "- Ainda aprendendo.") + "\n\n## Nichos\n" + index + "\n\n"
        "Veja também [[Como a Kiara aprende]].\n")
    notes["Kiara/Como a Kiara aprende.md"] = (
        "---\ntags: [kiara]\n---\n# Como a Kiara aprende\n\n"
        "- **Por empresa:** a cada poucas horas, a Kiara olha as buscas de leads de cada empresa (o que virou lead, o que avançou, "
        "o que não deu certo) e guarda até 5 lições na memória daquela empresa. Cada cliente vê as suas em *Minha empresa → O que a Kiara lembra*.\n"
        "- **No chat:** quando a pessoa conta algo que vale lembrar, a Kiara guarda na memória da empresa dela.\n"
        "- **Geral:** só números por nicho e cidade, sem nomes, telefones ou conversas. Um padrão só aparece quando vem de pelo menos "
        f"{MIN_WORKSPACES} empresas.\n"
        f"- **Com você:** escreva notas na pasta *{GUIDES_DIR}* (como atender, o que oferecer, tom de voz, respostas para dúvidas comuns). "
        "A Kiara lê essas notas em toda conversa do chat, de todas as empresas. Não coloque dados de clientes nem senhas. "
        "Notas que começam com _ são rascunhos e ela ignora.\n"
        "- A pasta *Kiara* é reescrita sozinha pelo servidor: não edite as notas dela.\n\n[[Padrões gerais]] · [[O que a Kiara leu]]\n")
    read = "\n".join(f"- {_skill_area(guide) + ' › ' if _skill_area(guide) else 'Sempre: '}{guide['title']} ({len(guide['body'])} caracteres)"
                     for guide in guides or []) or f"- Nenhuma nota ainda. Escreva a primeira na pasta *{GUIDES_DIR}*."
    notes["Kiara/O que a Kiara leu.md"] = (
        f"---\ntags: [kiara]\natualizado: {stamp}\n---\n# O que a Kiara leu\n\nNotas da pasta *{GUIDES_DIR}* que a Kiara está usando no chat "
        f"(até {MAX_GUIDES} notas). As notas soltas na pasta entram em toda conversa; as de subpastas são habilidades: a Kiara conhece todos os títulos e lê o texto completo só quando a conversa é sobre aquele assunto (até {SKILLS_PER_CHAT} por vez).\n\n{read}\n\nVeja também [[Como a Kiara aprende]].\n")
    return notes


class LearningService:
    def __init__(self, postgres: PostgresRepository | None) -> None:
        self.postgres = postgres
        self.training = None  # TrainingService (training_admin.py): Obsidian training notes and suggested notes
        self._cache: tuple[float, list[dict[str, Any]], list[dict[str, Any]]] | None = None

    async def touch(self, organization_id: str) -> None:
        """Puts the workspace in the learning registry (called when it searches for leads)."""
        if self.postgres is None:
            return
        try:
            async with self.postgres._transaction(organization_id) as connection:
                await connection.execute(
                    """INSERT INTO learning_workspaces(organization_id) VALUES(%s)
                       ON CONFLICT (organization_id) DO UPDATE SET last_activity_at=now()""",
                    (_uuid("organization", organization_id),))
        except Exception:  # noqa: BLE001 - learning never breaks a search
            pass

    async def patterns(self) -> list[dict[str, Any]]:
        if self.postgres is None:
            return []
        async with await self.postgres._connect() as connection:
            rows = await (await connection.execute(
                "SELECT niche,city,searches,results,with_whatsapp,without_website,added,advanced,won,workspaces FROM kiara_patterns")).fetchall()
        return [dict(row) for row in rows]

    async def tick(self) -> dict[str, Any]:
        if self.postgres is None:
            raise ApiError(503, "learning_store_unavailable", "Banco de dados não configurado.")
        async with await self.postgres._connect() as connection:
            registry = await (await connection.execute(
                "SELECT organization_id FROM learning_workspaces ORDER BY last_activity_at DESC LIMIT %s", (MAX_WORKSPACES,))).fetchall()
        per_workspace, taught = [], 0
        losses: list[dict[str, int]] = []
        examples: list[dict[str, Any]] = []
        contributors = 0
        for row in registry:
            organization_id = str(row["organization_id"])
            try:
                async with self.postgres._transaction(organization_id) as connection:
                    org = _uuid("organization", organization_id)
                    rows = [dict(item) for item in await (await connection.execute(SEARCH_STATS, (org,))).fetchall()]
                    facts = lessons(rows)
                    await connection.execute("DELETE FROM kiara_memories WHERE organization_id=%s AND source='learned'", (org,))
                    for fact in facts:
                        await connection.execute(
                            """INSERT INTO kiara_memories(organization_id,fact,source) VALUES(%s,%s,'learned')
                               ON CONFLICT (organization_id, lower(btrim(fact))) DO UPDATE SET updated_at=now()""", (org, fact))
                    await connection.execute("UPDATE learning_workspaces SET learned_at=now() WHERE organization_id=%s", (org,))
                    try:
                        async with connection.transaction():  # savepoint: a missing table never undoes the lessons
                            outcomes = [dict(item) for item in await (await connection.execute(LEAD_OUTCOMES, {"org": org})).fetchall()]
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("learning.lead_outcomes_failed", extra={"error_class": type(exc).__name__})
                        outcomes = []
                    if self.training is not None:
                        from .training_admin import LOSS_COUNTS

                        try:
                            async with connection.transaction():  # why deals were lost here: counts only
                                losses.append({str(item["reason"]): int(item["total"]) for item in
                                               await (await connection.execute(LOSS_COUNTS, (org,))).fetchall() if item["reason"]})
                        except Exception:  # noqa: BLE001 - no Closer tables yet
                            pass
                    found = lead_examples(outcomes)
                    examples.extend(found)
                    contributors += int(bool(found))
                per_workspace.append(rows)
                taught += int(bool(facts))
            except Exception:  # noqa: BLE001 - one workspace never stops the others
                continue
        patterns = aggregate(per_workspace)
        async with await self.postgres._connect() as connection, connection.transaction():
            await connection.execute("DELETE FROM kiara_patterns")
            for item in patterns:
                await connection.execute(
                    """INSERT INTO kiara_patterns(niche,city,searches,results,with_whatsapp,without_website,added,advanced,won,workspaces)
                       VALUES(%(niche)s,%(city)s,%(searches)s,%(results)s,%(with_whatsapp)s,%(without_website)s,%(added)s,%(advanced)s,%(won)s,%(workspaces)s)""",
                    item)
        model = await self._train_lead_model(examples, contributors)
        suggested: dict[str, Any] = {}
        if self.training is not None:
            try:
                suggested = await self.training.suggest(losses)  # a new training note from the most common loss reason
            except Exception as exc:  # noqa: BLE001
                logger.warning("learning.training_suggest_failed", extra={"error_class": type(exc).__name__})
        return {"training_suggested": suggested.get("suggested", 0),"workspaces": len(registry), "learned": len(per_workspace), "with_lessons": taught, "patterns": len(patterns),
                "shared_patterns": sum(1 for item in patterns if item["workspaces"] >= MIN_WORKSPACES),
                "lead_model": model}

    async def _train_lead_model(self, examples: list[dict[str, Any]], contributors: int) -> dict[str, Any]:
        """Retrains Kiara's lead model on every tick; stores progress even while there is too little to learn from."""
        model = await asyncio.to_thread(fit_lead_model, examples, contributors) or {
            "name": MODEL_NAME, "status": "collecting", "weights": {}, "metrics": {},
            "samples": len(examples), "positives": sum(item["label"] for item in examples), "workspaces": contributors}
        try:
            async with await self.postgres._connect() as connection, connection.transaction():
                await connection.execute(
                    """INSERT INTO kiara_models(name,status,weights,metrics,samples,positives,workspaces,trained_at)
                       VALUES(%(name)s,%(status)s,%(weights)s,%(metrics)s,%(samples)s,%(positives)s,%(workspaces)s,now())
                       ON CONFLICT (name) DO UPDATE SET status=EXCLUDED.status, weights=EXCLUDED.weights, metrics=EXCLUDED.metrics,
                         samples=EXCLUDED.samples, positives=EXCLUDED.positives, workspaces=EXCLUDED.workspaces, trained_at=now()""",
                    {**model, "weights": json.dumps(model["weights"]), "metrics": json.dumps(model["metrics"])})
        except Exception as exc:  # noqa: BLE001 - the lessons and patterns above are already saved
            logger.warning("learning.lead_model_save_failed", extra={"error_class": type(exc).__name__})
        return {key: model[key] for key in ("status", "samples", "positives", "workspaces", "metrics")}

    async def lead_model(self) -> dict[str, Any] | None:
        if self.postgres is None:
            return None
        async with await self.postgres._connect() as connection:
            row = await (await connection.execute(
                "SELECT status,weights,metrics,samples,positives,workspaces,trained_at FROM kiara_models WHERE name=%s", (MODEL_NAME,))).fetchone()
        return dict(row) if row else None

    async def guides(self) -> list[dict[str, Any]]:
        if self.postgres is None:
            return []
        async with await self.postgres._connect() as connection:
            rows = await (await connection.execute("SELECT path,title,body FROM kiara_guides ORDER BY path LIMIT %s", (MAX_GUIDES,))).fetchall()
        return [dict(row) for row in rows]

    async def save_guides(self, files: dict[str, str]) -> dict[str, Any]:
        """Replaces every guide with the notes of the folder (a note removed in Obsidian stops being used)."""
        if self.postgres is None:
            raise ApiError(503, "learning_store_unavailable", "Banco de dados não configurado.")
        items = guide_items(files)
        async with await self.postgres._connect() as connection, connection.transaction():
            await connection.execute("DELETE FROM kiara_guides")
            for item in items:
                await connection.execute("INSERT INTO kiara_guides(path,title,body) VALUES(%(path)s,%(title)s,%(body)s)", item)
        trained = 0
        if self.training is not None:
            try:
                trained = await self.training.save_vault(files)
            except Exception as exc:  # noqa: BLE001 - the chat guides are saved even if the training table is missing
                logger.warning("learning.training_vault_failed", extra={"error_class": type(exc).__name__})
        return {"received": len(files), "saved": len(items), "training": trained}

    async def chat_block(self, query: str = "") -> str:
        """General patterns plus the team's guidance (skills chosen by the conversation), for every workspace's chat.
        Both change a few times a day, so they are kept for CHAT_CACHE_SECONDS instead of read on every message."""
        now = time.monotonic()
        if self._cache is None or now - self._cache[0] > CHAT_CACHE_SECONDS:
            patterns = await self.patterns()
            try:
                guides = await self.guides()
            except Exception:  # noqa: BLE001 - patterns still reach the chat if the guides table is missing
                guides = []
            self._cache = (now, patterns, guides)
        _, patterns, guides = self._cache
        return prompt_block(patterns) + guides_block(guides, query)

    async def search_hints(self, search: dict[str, Any]) -> dict[str, Any]:
        """What earlier searches taught for this niche: paid tools to skip and words that find good profiles."""
        if self.postgres is None:
            return {}
        sources = [str(source) for source in search.get("sources") or []]
        niche = niche_key(search)
        try:
            async with await self.postgres._connect() as connection:
                stats = await (await connection.execute(
                    """SELECT source,niche,tool,runs,kept_only FROM kiara_tool_stats
                       WHERE niche = ANY(%s) AND source = ANY(%s)""", ([niche, ALL_NICHES], sources))).fetchall()
                words = await (await connection.execute(
                    """SELECT source,term FROM kiara_search_terms
                       WHERE niche=%s AND source = ANY(%s) AND profiles >= %s AND cardinality(workspaces) >= %s
                       ORDER BY profiles DESC, term""", (niche, sources, MIN_TERM_PROFILES, MIN_TERM_WORKSPACES))).fetchall()
        except Exception as exc:  # noqa: BLE001 - learning never breaks a search
            logger.warning("learning.search_hints_failed", extra={"error_class": type(exc).__name__})
            return {}
        terms: dict[str, list[str]] = {}
        for row in words:
            if len(terms.setdefault(row["source"], [])) < TERMS_PER_SEARCH:
                terms[row["source"]].append(row["term"])
        try:
            model = await self.lead_model()
        except Exception as exc:  # noqa: BLE001 - the rules alone still score the leads
            logger.warning("learning.lead_model_unavailable", extra={"error_class": type(exc).__name__})
            model = None
        return {"skip": skip_paid_tools([dict(row) for row in stats]), "terms": terms,
                "lead_model": model if model and model.get("status") == "active" else None}

    async def record_search(self, organization_id: str, search: dict[str, Any], learned: dict[str, Any] | None) -> None:
        """Adds one search to the tool scoreboard and the search vocabulary (numbers and market words only)."""
        if self.postgres is None or not learned:
            return
        niche, member = niche_key(search), workspace_key(organization_id)
        skipped = {tuple(item.split(":", 1)) for item in learned.get("skipped") or [] if ":" in item}
        try:
            async with await self.postgres._connect() as connection, connection.transaction():
                for item in learned.get("tools") or []:
                    for key in (niche, ALL_NICHES):
                        await connection.execute(
                            """INSERT INTO kiara_tool_stats(source,niche,tool,runs,candidates,kept,kept_only)
                               VALUES(%s,%s,%s,%s,%s,%s,%s)
                               ON CONFLICT (source,niche,tool) DO UPDATE SET runs=kiara_tool_stats.runs+EXCLUDED.runs,
                                 candidates=kiara_tool_stats.candidates+EXCLUDED.candidates, kept=kiara_tool_stats.kept+EXCLUDED.kept,
                                 kept_only=kiara_tool_stats.kept_only+EXCLUDED.kept_only, updated_at=now()""",
                            (item["source"][:40], key, item["tool"][:60], item["runs"], item["candidates"], item["kept"], item["kept_only"]))
                for source, tool in skipped:
                    for key in (niche, ALL_NICHES):
                        await connection.execute(
                            """INSERT INTO kiara_tool_stats(source,niche,tool,skipped) VALUES(%s,%s,%s,1)
                               ON CONFLICT (source,niche,tool) DO UPDATE SET skipped=kiara_tool_stats.skipped+1, updated_at=now()""",
                            (source[:40], key, tool[:60]))
                for source, counts in (learned.get("terms") or {}).items():
                    for term, profiles in sorted(counts.items(), key=lambda pair: -pair[1])[:30]:
                        await connection.execute(
                            """INSERT INTO kiara_search_terms(source,niche,term,profiles,workspaces) VALUES(%s,%s,%s,%s,ARRAY[%s])
                               ON CONFLICT (source,niche,term) DO UPDATE SET profiles=kiara_search_terms.profiles+EXCLUDED.profiles,
                                 workspaces=CASE WHEN EXCLUDED.workspaces[1] = ANY(kiara_search_terms.workspaces)
                                                   OR cardinality(kiara_search_terms.workspaces) >= 20
                                                 THEN kiara_search_terms.workspaces
                                                 ELSE kiara_search_terms.workspaces || EXCLUDED.workspaces END,
                                 updated_at=now()""",
                            (source, niche, term, profiles, member))
        except Exception as exc:  # noqa: BLE001 - learning never breaks a search
            logger.warning("learning.record_search_failed", extra={"error_class": type(exc).__name__})

    async def tool_report(self) -> dict[str, Any]:
        """General scoreboard (all niches together) and the words already in use, for the team's vault."""
        async with await self.postgres._connect() as connection:
            tools = await (await connection.execute(
                "SELECT source,tool,runs,candidates,kept,kept_only,skipped FROM kiara_tool_stats WHERE niche=%s ORDER BY source,kept DESC",
                (ALL_NICHES,))).fetchall()
            terms = await (await connection.execute(
                """SELECT source,niche,term,profiles FROM kiara_search_terms
                   WHERE profiles >= %s AND cardinality(workspaces) >= %s ORDER BY niche,profiles DESC LIMIT 200""",
                (MIN_TERM_PROFILES, MIN_TERM_WORKSPACES))).fetchall()
        return {"tools": [dict(row) for row in tools], "terms": [dict(row) for row in terms]}

    async def vault(self) -> dict[str, Any]:
        patterns = await self.patterns()
        async with await self.postgres._connect() as connection:
            row = await (await connection.execute("SELECT count(*) AS total FROM learning_workspaces")).fetchone()
        try:
            guides = await self.guides()
        except Exception:  # noqa: BLE001
            guides = []
        files = vault_notes(patterns, int(row["total"]), guides=guides)
        try:
            files["Kiara/Modelo de leads.md"] = model_note(await self.lead_model())
        except Exception as exc:  # noqa: BLE001
            logger.warning("learning.model_note_failed", extra={"error_class": type(exc).__name__})
        try:
            files["Kiara/Ferramentas de busca.md"] = tools_note(await self.tool_report())
        except Exception as exc:  # noqa: BLE001 - the other notes still go out if the scoreboard is missing
            logger.warning("learning.tool_report_failed", extra={"error_class": type(exc).__name__})
        return {"files": files}


_TOOL_NAMES = {"serpapi": "SerpAPI (Google)", "exa": "Exa", "firecrawl": "Firecrawl", "index": "Busca grátis (DuckDuckGo)",
               "website_links": "Links nos sites das empresas", "google_places": "Google Places", "dataforseo_maps": "DataForSEO"}


def tools_note(report: dict[str, Any], now: datetime | None = None) -> str:
    """Vault note: which search tools bring leads, which ones Kiara stopped paying for, the words she learned."""
    stamp = (now or datetime.now(UTC)).strftime("%d/%m/%Y %H:%M UTC")
    rows = "\n".join(
        f"| {item['source']} | {_TOOL_NAMES.get(item['tool'], item['tool'])}{' (paga)' if item['tool'] in PAID_SEARCH_TOOLS else ''} | "
        f"{item['runs']} | {item['candidates']} | {item['kept']} | {item['kept_only']} | {item['skipped']} |"
        for item in report.get("tools") or []) or "| — | Ainda sem buscas registradas | | | | | |"
    by_niche: dict[str, list[str]] = defaultdict(list)
    for item in report.get("terms") or []:
        by_niche[f"{item['niche']} ({item['source']})"].append(f"{item['term']} ({item['profiles']})")
    words = "\n".join(f"- **{niche}:** {', '.join(terms[:8])}" for niche, terms in sorted(by_niche.items())) or \
        f"- Ainda nenhuma: uma palavra entra depois de aparecer em {MIN_TERM_PROFILES} perfis de {MIN_TERM_WORKSPACES} empresas."
    return (
        f"---\ntags: [kiara]\natualizado: {stamp}\n---\n# Ferramentas de busca\n\n"
        "A cada busca de leads a Kiara anota quantos leads cada ferramenta trouxe e quantos só ela encontrou. Uma ferramenta paga "
        "que, num nicho, só acha o que as grátis já acham passa a ser pulada (uma busca em cada cinco ainda pergunta a ela, para "
        "conferir). Assim a Kiara depende cada vez menos de API paga.\n\n"
        "| Fonte | Ferramenta | Buscas | Candidatos | Viraram lead | Só ela achou | Vezes pulada |\n|---|---|---|---|---|---|---|\n"
        f"{rows}\n\n## Palavras que acham bons perfis\n\nTiradas das bios dos perfis entregues como lead e usadas nas buscas grátis "
        f"(entre parênteses, em quantos perfis apareceram).\n\n{words}\n\nVeja também [[Como a Kiara aprende]].\n")


def model_note(model: dict[str, Any] | None, now: datetime | None = None) -> str:
    """Vault note: how far Kiara's own lead model got and whether it beats the fixed rules."""
    from .lead_model import AUC_MARGIN, MIN_POSITIVES, MIN_SAMPLES
    from .lead_model import MIN_WORKSPACES as MODEL_WORKSPACES

    stamp = (now or datetime.now(UTC)).strftime("%d/%m/%Y %H:%M UTC")
    model = model or {"status": "collecting", "samples": 0, "positives": 0, "workspaces": 0, "metrics": {}, "weights": {}}
    metrics = model.get("metrics") if isinstance(model.get("metrics"), dict) else {}
    status = {"collecting": "Juntando exemplos", "shadow": "Treinado, em teste (ainda não mexe nas notas)",
              "active": "Em uso: ajusta as notas dos leads"}.get(model.get("status"), "—")
    weights = model.get("weights") if isinstance(model.get("weights"), dict) else {}
    ranked = sorted(((name, value) for name, value in weights.items() if name != "_bias"), key=lambda pair: -abs(pair[1]))[:8]
    traits = "\n".join(f"- {name}: {'+' if value >= 0 else ''}{value:.2f}" for name, value in ranked) or "- Ainda sem pesos."
    compare = (f"Nos leads mais recentes ({metrics.get('test_samples')} testados), o modelo acertou {metrics.get('model_auc')} "
               f"contra {metrics.get('rule_auc')} das regras fixas (1,0 = perfeito, 0,5 = sorte). Ele só entra em uso quando "
               f"supera as regras por {AUC_MARGIN}.") if metrics.get("model_auc") is not None else \
        f"Precisa de {MIN_SAMPLES} leads abordados ({MIN_POSITIVES} que responderam) de {MODEL_WORKSPACES} empresas para treinar."
    return (
        f"---\ntags: [kiara]\natualizado: {stamp}\n---\n# Modelo de leads\n\n"
        "Modelo próprio da Kiara que aprende, com os leads que os vendedores abordaram, quais respondem. "
        "Só usa características do negócio (WhatsApp, avaliações, site, anúncios, fonte), nunca nomes ou mensagens.\n\n"
        f"- **Situação:** {status}\n- **Exemplos:** {model.get('samples', 0)} leads abordados, {model.get('positives', 0)} responderam, "
        f"de {model.get('workspaces', 0)} empresas\n\n{compare}\n\n## O que mais pesa\n\n{traits}\n\nVeja também [[Como a Kiara aprende]].\n")


def _worker(request: Request) -> None:
    expected = os.getenv("KIARA_WORKER_TOKEN") or os.getenv("CRON_SECRET")
    supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not expected or not supplied or not hmac.compare_digest(supplied, expected):
        raise ApiError(401, "worker_unauthorized", "Worker não autorizado.")


def create_learning_router(service: LearningService) -> APIRouter:
    router = APIRouter(prefix="/v1/learning", tags=["learning"])

    @router.post("/internal/tick")
    async def tick(request: Request) -> dict[str, Any]:
        _worker(request)
        return await service.tick()

    @router.get("/internal/vault")
    async def vault(request: Request) -> dict[str, Any]:
        _worker(request)
        return await service.vault()

    @router.put("/internal/guides")
    async def guides(request: Request) -> dict[str, Any]:
        _worker(request)
        raw = await request.body()
        if len(raw) > 400_000:
            raise ApiError(413, "guides_too_large", "Notas grandes demais.")
        try:
            files = json.loads(raw or b"{}").get("files")
        except (ValueError, AttributeError):
            files = None
        if not isinstance(files, dict) or len(files) > 200 or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
            raise ApiError(422, "guides_invalid", "Envie {\"files\": {caminho: texto}}.")
        return await service.save_guides(files)

    @router.get("/patterns")
    async def patterns(context: Annotated[RequestContext, Depends(authenticated_context)]) -> dict[str, Any]:
        del context
        return {"items": pattern_lines(await service.patterns(), limit=12), "min_workspaces": MIN_WORKSPACES}

    return router
