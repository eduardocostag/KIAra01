"""Tráfego pago pelo Chrome: a team of Kiara agents fills the Google Ads campaign (and, without the Meta API, each Meta ad
in the Ads Manager) in the owner's own browser.

No Google Ads API: the owner is already signed in to ads.google.com in Chrome. The "Kiara Ads" extension
(extensions/kiara-ads) shows one mouse pointer per agent and, step by step, sends this module a short description of
the page (the clickable and typeable elements, numbered). This module answers with ONE action for ONE agent:

  Estratégia      objective, campaign type, name, bidding, networks
  Orçamento       daily budget and dates
  Público         location and language
  Palavras-chave  keywords
  Títulos         headlines
  Texto           descriptions
  Link            the site of the ad
  Revisão         reads the summary and hands over: the OWNER clicks Publicar

How it learns ("Claude guia, depois a Kiara faz sozinha"):
  * At first every action is chosen by the model chain (Claude via OmniRoute, see chat.complete_conversation).
  * Every action that worked becomes a recipe in ads_browser_recipes: which page, which task, and how to find the
    element (role + Google's own label text). Never what was typed, never a client name, link or number.
  * Next time, a recipe that keeps working is used directly, without the model. A recipe that fails loses trust and
    the model is asked again. The run shows how many steps Kiara did alone.

Safety, enforced here and not only in the prompt:
  * The model picks WHERE to act, never WHAT to type: typed text must be one of the approved campaign's values.
  * Buttons that publish, pay or change billing are never clicked (Publicar, Pagamento, Faturamento...): the run
    stops at "Revisão" and the owner publishes. Only ads.google.com pages.
  * The money is the one approved in Campanha (inside the monthly budget of Anúncios), counted as a Google launch.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .adapters.postgres import _iso, _uuid
from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError

Context = Annotated[RequestContext, Depends(authenticated_context)]
WRITE_ROLES = {"owner", "admin", "operator"}
START_URL = "https://ads.google.com/aw/campaigns/new"
META_URL = "https://adsmanager.facebook.com/adsmanager/manage/campaigns"
MAX_STEPS = 400
MAX_ELEMENTS = 160
LOG_KEEP = 120
# A recipe is trusted when it worked at least once and more than twice as often as it failed.
TRUST_MIN_OK = 1
# "Próxima/Continuar" is clicked without the model only after it worked 3 times on that page.
NAV_TRUST = 3
ACTIONS = {"click", "type", "select", "press", "upload"}

AGENTS: dict[str, dict[str, str]] = {
    "estrategia": {"name": "Estratégia", "color": "#e11d48"},
    "orcamento": {"name": "Orçamento", "color": "#f59e0b"},
    "publico": {"name": "Público", "color": "#16a34a"},
    "palavras": {"name": "Palavras-chave", "color": "#0284c7"},
    "titulos": {"name": "Títulos", "color": "#db2777"},
    "titulo": {"name": "Título", "color": "#db2777"},
    "criativo": {"name": "Criativo", "color": "#c026d3"},
    "texto": {"name": "Texto", "color": "#9f1239"},
    "cta": {"name": "CTA", "color": "#65a30d"},
    "link": {"name": "Link", "color": "#0d9488"},
    "revisao": {"name": "Revisão", "color": "#475569"},
}
PLATFORMS: dict[str, dict[str, Any]] = {
    "google": {"label": "Google Ads", "start_url": START_URL, "hosts": ("ads.google.com",),
               "agents": ("estrategia", "orcamento", "publico", "palavras", "titulos", "texto", "link", "revisao")},
    "meta": {"label": "Gerenciador de Anúncios da Meta", "start_url": META_URL,
             "hosts": ("adsmanager.facebook.com", "business.facebook.com", "www.facebook.com"),
             "agents": ("estrategia", "orcamento", "publico", "criativo", "texto", "titulo", "cta", "link", "revisao")},
}
# What each goal of Anúncios means inside the Meta Ads Manager.
META_GOALS = {
    "whatsapp": ("Engajamento", "Aplicativos de mensagens, WhatsApp", "Enviar mensagem pelo WhatsApp"),
    "instagram_direct": ("Engajamento", "Aplicativos de mensagens, Instagram", "Enviar mensagem"),
    "website": ("Tráfego", "Site", "Saiba mais"),
    "reach": ("Reconhecimento", "", "Saiba mais"),
}


def agents_of(platform: str) -> dict[str, dict[str, str]]:
    return {key: AGENTS[key] for key in PLATFORMS[platform]["agents"]}

# Never clicked by Kiara: the owner publishes and pays. Matched against the element's label, accents removed.
FORBIDDEN = re.compile(
    r"\b(publicar|publish|ativar campanha|enable campaign|pagar|pagamento|payment|faturamento|billing|cartao|card|"
    r"comprar|purchase|confirmar compra|excluir conta|remover conta|delete account|enviar para analise|submit)\b")
FORBIDDEN_PATHS = re.compile(r"/(billing|payments?|faturamento|account/access|aw/settings/account|ads/manage/billing|settings/payment)", re.I)


def plain(text: Any) -> str:
    folded = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", folded).strip().lower()


def money_text(cents: int) -> str:
    """What is typed in Google's budget box (pt-BR): 12,50."""
    return f"{cents // 100},{cents % 100:02d}"


def build_tasks(campaign: dict[str, Any]) -> list[dict[str, Any]]:
    """The checklist of a Google search campaign, in the order Google usually asks. Each task has an agent and,
    when something is typed, the exact approved value."""
    google, brief = campaign["google"], campaign
    tasks: list[dict[str, Any]] = [
        {"key": "objective", "agent": "estrategia",
         "goal": "Escolher criar campanha sem orientação de meta (ou 'Leads'/'Tráfego do site' se não houver) e seguir"},
        {"key": "type", "agent": "estrategia", "goal": "Escolher o tipo de campanha 'Pesquisa' (Search) e seguir"},
        {"key": "site", "agent": "link", "goal": "Informar o site da empresa quando pedido", "value": brief["final_url"]},
        {"key": "name", "agent": "estrategia", "goal": "Preencher o nome da campanha", "value": brief["name"]},
        {"key": "bidding", "agent": "estrategia", "goal": "Lances: foco em cliques (ou maximizar cliques) e seguir"},
        {"key": "networks", "agent": "estrategia", "goal": "Desmarcar a Rede de Display (e parceiros de pesquisa, se marcado)"},
        {"key": "location", "agent": "publico", "goal": "Localização: só a região da empresa (digitar a cidade/endereço e escolher)",
         "value": brief["location"]},
        {"key": "language", "agent": "publico", "goal": "Idioma: Português", "value": "Português", "public": True},
        {"key": "start", "agent": "orcamento", "goal": "Data de início", "value": brief["start"]},
        {"key": "end", "agent": "orcamento", "goal": "Data de término", "value": brief["end"]},
        {"key": "keywords", "agent": "palavras", "goal": "Palavras-chave, uma por linha, na caixa de palavras-chave",
         "value": "\n".join(google["keywords"])},
        {"key": "final_url", "agent": "link", "goal": "URL final do anúncio", "value": brief["final_url"]},
    ]
    for index, text in enumerate(google["headlines"][:15], 1):
        tasks.append({"key": f"headline_{index}", "agent": "titulos", "goal": f"Título {index} do anúncio", "value": text})
    for index, text in enumerate(google["descriptions"][:4], 1):
        tasks.append({"key": f"description_{index}", "agent": "texto", "goal": f"Descrição {index} do anúncio", "value": text})
    tasks.append({"key": "budget", "agent": "orcamento", "goal": "Orçamento médio diário em reais",
                  "value": money_text(int(brief["daily_cents"]))})
    tasks.append({"key": "review", "agent": "revisao",
                  "goal": "Chegar na tela de revisão/resumo da campanha, sem publicar"})
    for task in tasks:
        task["done"] = False
    return tasks


def build_meta_tasks(brief: dict[str, Any]) -> list[dict[str, Any]]:
    """The checklist of one Meta ad (one campaign, one ad set, one ad) for a piece of the approved campaign."""
    objective, place, cta = META_GOALS.get(brief.get("goal") or "whatsapp", META_GOALS["whatsapp"])
    tasks: list[dict[str, Any]] = [
        {"key": "objective", "agent": "estrategia", "goal": f"Criar campanha e escolher o objetivo '{objective}'; seguir"},
        {"key": "name", "agent": "estrategia", "goal": "Nome da campanha", "value": brief["name"]},
    ]
    if place:
        tasks.append({"key": "conversion", "agent": "estrategia", "goal": f"Local da conversão: {place}", "value": place, "public": True})
    tasks += [
        {"key": "budget", "agent": "orcamento", "goal": "Orçamento diário em reais", "value": money_text(int(brief["daily_cents"]))},
        {"key": "start", "agent": "orcamento", "goal": "Data de início da veiculação", "value": brief["start"]},
        {"key": "end", "agent": "orcamento", "goal": "Data de término", "value": brief["end"]},
        {"key": "location", "agent": "publico", "goal": "Localização: o endereço da empresa (digitar e escolher)", "value": brief["location"]},
        {"key": "radius", "agent": "publico", "goal": "Raio em km em volta do endereço", "value": str(int(brief.get("radius_km") or 5)),
         "public": True},
        {"key": "creative", "agent": "criativo", "action": "upload",
         "goal": "Mídia do anúncio: Adicionar mídia e enviar o arquivo (use action upload no campo de arquivo)", "value": brief["media_url"]},
        {"key": "primary_text", "agent": "texto", "goal": "Texto principal do anúncio", "value": brief["caption"]},
        {"key": "headline", "agent": "titulo", "goal": "Título do anúncio", "value": brief["title"]},
    ]
    if brief.get("final_url") and brief.get("goal") == "website":
        tasks.append({"key": "final_url", "agent": "link", "goal": "URL do site", "value": brief["final_url"]})
    tasks.append({"key": "cta", "agent": "cta", "goal": f"Chamada para ação: {cta}", "value": cta, "public": True})
    tasks.append({"key": "review", "agent": "revisao", "goal": "Chegar no resumo do anúncio pronto, sem publicar"})
    for task in tasks:
        task["done"] = False
    return tasks


def task_kind(key: str) -> str:
    """headline_3 and headline_7 share one recipe: the first empty 'Título' box."""
    return re.sub(r"_\d+$", "", key)


def page_key(url: str, step: str) -> str:
    match = re.match(r"https?://[^/]+(/[^?#]*)", url or "")
    path = re.sub(r"/\d+", "/#", (match.group(1) if match else "/").rstrip("/"))[:80]
    return f"{path}|{plain(step)[:60]}"


class Element(BaseModel):
    model_config = ConfigDict(extra="ignore")
    i: int = Field(ge=0, le=5000)
    tag: str = Field(default="", max_length=20)
    role: str = Field(default="", max_length=30)
    type: str = Field(default="", max_length=20)
    label: str = Field(default="", max_length=160)
    value: str = Field(default="", max_length=300)
    checked: bool | None = None
    disabled: bool = False


class StepResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ok: bool
    task: str = Field(default="", max_length=40)
    action: str = Field(default="", max_length=20)
    role: str = Field(default="", max_length=30)
    tag: str = Field(default="", max_length=20)
    label: str = Field(default="", max_length=160)
    page: str = Field(default="", max_length=160)
    source: str = Field(default="", max_length=20)
    done: bool = False
    error: str = Field(default="", max_length=200)


class StepInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=2000)
    step: str = Field(default="", max_length=200)  # the page's main heading, tells wizard steps apart
    elements: list[Element] = Field(default_factory=list, max_length=MAX_ELEMENTS)
    result: StepResult | None = None


class FinishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["review", "done", "cancelled", "failed"]
    note: str = Field(default="", max_length=300)


def allowed_texts(tasks: list[dict[str, Any]]) -> set[str]:
    texts = set()
    for task in tasks:
        value = str(task.get("value") or "")
        if value:
            texts.add(value)
            texts.update(line for line in value.split("\n") if line)
    return texts


def forbidden(element: dict[str, Any] | None) -> bool:
    return bool(element) and bool(FORBIDDEN.search(plain(element.get("label"))))


def recipe_label(task: dict[str, Any], element: dict[str, Any]) -> str:
    """Google's label of the element, kept only when it carries none of the client's values."""
    label = plain(element.get("label"))[:120]
    if task.get("public"):
        return label  # values like "Português" or "Saiba mais" are Google's/Meta's own words
    value = plain(task.get("value"))
    parts = [part.strip() for part in re.split(r"[\n,]", value)]
    if not label or any(len(part) > 2 and part in label for part in parts):
        return ""
    return label


def match_recipe(recipe: dict[str, Any], elements: list[dict[str, Any]], typing: bool) -> dict[str, Any] | None:
    for element in elements:
        if element.get("disabled") or plain(element.get("label"))[:120] != recipe["label"]:
            continue
        if recipe["role"] and element.get("role") != recipe["role"] and element.get("tag") != recipe["tag"]:
            continue
        if typing and element.get("value"):
            continue  # the next headline goes in the next empty box
        return element
    return None


def agent_prompt(tasks: list[dict[str, Any]], body: StepInput, history: list[dict[str, Any]],
                 platform: str = "google") -> list[dict[str, str]]:
    pending = [{"task": task["key"], "agent": task["agent"], "goal": task["goal"],
                **({"text": task["value"]} if task.get("value") else {})} for task in tasks if not task["done"]][:12]
    elements = [{key: value for key, value in element.model_dump().items() if value not in ("", None, False)}
                for element in body.elements]
    recent = [{key: item.get(key) for key in ("agent", "task", "action", "label", "ok")} for item in history[-8:]]
    system = (
        f"Você é a equipe de tráfego pago da Kiara operando o {PLATFORMS[platform]['label']} no Chrome do cliente, um passo por vez. "
        "Recebe a página como lista de elementos numerados (i) e a checklist pendente. Escolha UMA ação que avance a "
        "checklist. Responda só JSON: {\"agent\":..., \"task\":<chave da checklist ou \"nav\">, \"action\":\"click\"|\"type\"|"
        "\"select\"|\"press\"|\"upload\"|\"scroll\"|\"wait\"|\"skip\"|\"review\", \"i\":<número do elemento>, \"text\":<texto "
        "exato da checklist ao digitar/selecionar/enviar arquivo>, \"key\":\"Enter\" (só em press), \"done\":true se esta ação conclui a tarefa, "
        "\"say\":<frase curta em português do que o agente faz>}.\n"
        "Regras: digite SOMENTE textos que estão na checklist (campo text). Nunca clique em Publicar, pagamento, "
        "faturamento ou cartão. Use task \"nav\" para Próxima/Continuar/Salvar e continuar. Use \"skip\" com a chave quando "
        "a tarefa não existe neste fluxo. Use \"review\" quando estiver na tela de revisão ou só faltar publicar. Se uma "
        "ação falhou, tente outro elemento. Se um campo já tem o valor certo, marque done sem digitar de novo.")
    user = json.dumps({"page": body.url[:300], "step": body.step, "pending": pending, "recent": recent,
                       "elements": elements}, ensure_ascii=False)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def parse_action(text: str) -> dict[str, Any] | None:
    match = re.search(r"\{.*\}", text or "", flags=re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


class AdsBrowserService:
    def __init__(self, postgres, *, ask=None) -> None:
        self._postgres = postgres
        self._ask = ask  # async (conversation) -> str; default: the model chain (Claude via OmniRoute first)

    async def _complete(self, conversation: list[dict[str, str]]) -> str:
        if self._ask is not None:
            return await self._ask(conversation)
        from .chat import complete_conversation

        text, _model = await complete_conversation(conversation, max_tokens=600)
        return text

    # ---- runs -------------------------------------------------------------------------------------------------------
    async def create_meta_run(self, connection, org: UUID, client_id: UUID, campaign_id: UUID, *, deliverable_id: UUID,
                              brief: dict[str, Any], days: int, ends_at: Any) -> UUID:
        """One Meta ad of the approved campaign, filled in the owner's Chrome. It counts in the month's budget right away
        (marketing_meta_ads in 'creating' until the owner publishes it)."""
        ad = await (await connection.execute(
            """INSERT INTO marketing_meta_ads(organization_id,client_id,deliverable_id,status,title,reason,daily_budget_cents,days,
                 radius_km,goal,marketing_campaign_id,auto_launch,ends_at)
               VALUES (%s,%s,%s,'creating',%s,%s,%s,%s,%s,%s,%s,false,%s) RETURNING id""",
            (org, client_id, deliverable_id, brief["title"][:300], "Montado no seu Chrome pelos agentes da Kiara.",
             int(brief["daily_cents"]), days, float(brief.get("radius_km") or 5), brief.get("goal") or "whatsapp", campaign_id,
             ends_at))).fetchone()
        made = await (await connection.execute(
            """INSERT INTO ads_browser_runs(organization_id,client_id,marketing_campaign_id,meta_ad_id,platform,brief,tasks)
               VALUES (%s,%s,%s,%s,'meta',%s,%s) RETURNING id""",
            (org, client_id, campaign_id, ad["id"], Jsonb({k: brief[k] for k in ("name", "title", "daily_cents", "start", "end")}),
             Jsonb(build_meta_tasks(brief))))).fetchone()
        return made["id"]

    async def create_for_campaign(self, connection, org: UUID, client_id: UUID, campaign_id: UUID, *, google: dict[str, Any],
                                  name: str, daily_cents: int, start: date, end: date, final_url: str, location: str) -> UUID:
        """Called inside the approval's transaction: the Google part of the campaign waits for the owner's Chrome."""
        brief = {"name": name, "daily_cents": daily_cents, "start": start.strftime("%d/%m/%Y"), "end": end.strftime("%d/%m/%Y"),
                 "final_url": final_url, "location": location or "", "google": google}
        launch = await (await connection.execute(
            """INSERT INTO marketing_google_launches(organization_id,client_id,marketing_campaign_id,name,daily_budget_cents,
                 starts_on,ends_on,status,keywords) VALUES (%s,%s,%s,%s,%s,%s,%s,'active',%s) RETURNING id""",
            (org, client_id, campaign_id, name[:300], daily_cents, start, end, len(google["keywords"])))).fetchone()
        made = await (await connection.execute(
            """INSERT INTO ads_browser_runs(organization_id,client_id,marketing_campaign_id,launch_id,platform,brief,tasks)
               VALUES (%s,%s,%s,%s,'google',%s,%s) RETURNING id""",
            (org, client_id, campaign_id, launch["id"], Jsonb({k: v for k, v in brief.items() if k != "google"}),
             Jsonb(build_tasks(brief))))).fetchone()
        return made["id"]

    async def _run(self, connection, org: UUID, run_id: UUID) -> dict[str, Any]:
        row = await (await connection.execute(
            "SELECT * FROM ads_browser_runs WHERE organization_id=%s AND id=%s FOR UPDATE", (org, run_id))).fetchone()
        if not row:
            raise ApiError(404, "ads_run_not_found", "Montagem não encontrada.")
        return dict(row)

    @staticmethod
    def view_row(row: dict[str, Any]) -> dict[str, Any]:
        tasks = row["tasks"] or []
        platform = row["platform"]
        return {"id": str(row["id"]), "status": row["status"], "platform": platform, "label": PLATFORMS[platform]["label"],
                "start_url": PLATFORMS[platform]["start_url"],
                "campaign_id": str(row["marketing_campaign_id"]) if row.get("marketing_campaign_id") else None,
                "name": (row["brief"] or {}).get("name", ""), "note": row["note"],
                "tasks_done": sum(1 for task in tasks if task.get("done")), "tasks_total": len(tasks),
                "steps": row["steps"], "learned_steps": row["learned_steps"], "ai_steps": row["ai_steps"],
                "agents": agents_of(platform), "log": (row["log"] or [])[-20:], "updated_at": _iso(row["updated_at"])}

    async def view(self, organization_id: str, run_id: UUID) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            return self.view_row(await self._run(connection, org, run_id))

    async def active(self, organization_id: str) -> dict[str, Any] | None:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await (await connection.execute(
                """SELECT * FROM ads_browser_runs WHERE organization_id=%s AND status IN ('waiting','running')
                   ORDER BY created_at DESC LIMIT 1""", (org,))).fetchone()
        return self.view_row(dict(row)) if row else None

    async def for_campaign(self, organization_id: str, campaign_id: UUID) -> list[dict[str, Any]]:
        """Every Chrome run of a campaign: the Google campaign first, then the Meta ads in the order they start."""
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            rows = await (await connection.execute(
                """SELECT * FROM ads_browser_runs WHERE organization_id=%s AND marketing_campaign_id=%s
                   ORDER BY (platform='google') DESC, created_at LIMIT 20""", (org, campaign_id))).fetchall()
        runs = [self.view_row(dict(row)) for row in rows]
        for run in runs:
            last = (run.pop("log", None) or [{}])[-1]
            # What the team is doing right now, for the Kiara screen next to the ads window.
            run["now"] = {"agent": last.get("agent", ""), "task": last.get("task", ""), "ok": bool(last.get("ok"))} if last else None
        return runs

    async def finish(self, organization_id: str, run_id: UUID, body: FinishInput) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await self._run(connection, org, run_id)
            if row["status"] in {"done", "cancelled", "failed"}:
                return self.view_row(row)
            await connection.execute(
                "UPDATE ads_browser_runs SET status=%s, note=%s, updated_at=now() WHERE organization_id=%s AND id=%s",
                (body.status, body.note[:300], org, run_id))
            error = ("Montagem no Chrome interrompida. " + body.note)[:500]
            if body.status in {"cancelled", "failed"} and row["launch_id"]:
                await connection.execute(
                    """UPDATE marketing_google_launches SET status='failed', error=%s, updated_at=now()
                       WHERE organization_id=%s AND id=%s""", (error, org, row["launch_id"]))
            if body.status in {"cancelled", "failed"} and row.get("meta_ad_id"):
                await connection.execute(
                    """UPDATE marketing_meta_ads SET status='failed', error=%s, updated_at=now()
                       WHERE organization_id=%s AND id=%s AND status='creating'""", (error, org, row["meta_ad_id"]))
            row = await self._run(connection, org, run_id)
        return self.view_row(row)

    # ---- learning ---------------------------------------------------------------------------------------------------
    async def _recipes(self, platform: str, page: str) -> list[dict[str, Any]]:
        async with await self._postgres._connect() as connection:
            rows = await (await connection.execute(
                """SELECT task,action,role,tag,label,completes,ok,fail FROM ads_browser_recipes
                   WHERE platform=%s AND page=%s AND ok >= %s AND ok > fail * 2 ORDER BY ok DESC LIMIT 60""",
                (platform, page, TRUST_MIN_OK))).fetchall()
        return [dict(row) for row in rows]

    async def _learn(self, platform: str, result: StepResult) -> None:
        if not result.label or not result.page or result.action not in ACTIONS:
            return
        kind = task_kind(result.task) if result.task else ""
        if not kind:
            return
        async with await self._postgres._connect() as connection:
            await connection.execute(
                """INSERT INTO ads_browser_recipes(platform,page,task,action,role,tag,label,completes,ok,fail)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (platform,page,task,action,label) DO UPDATE SET ok=ads_browser_recipes.ok+EXCLUDED.ok,
                     fail=ads_browser_recipes.fail+EXCLUDED.fail, role=EXCLUDED.role, tag=EXCLUDED.tag,
                     completes=CASE WHEN EXCLUDED.ok > 0 THEN EXCLUDED.completes ELSE ads_browser_recipes.completes END,
                     updated_at=now()""",
                (platform, result.page[:160], kind[:40], result.action, result.role[:30], result.tag[:20], result.label[:120],
                 result.done, int(result.ok), int(not result.ok)))

    # ---- the agent step ---------------------------------------------------------------------------------------------
    async def step(self, organization_id: str, run_id: UUID, body: StepInput) -> dict[str, Any]:
        answer = await self._step(organization_id, run_id, body)
        if "run" not in answer:
            answer["run"] = await self.view(organization_id, run_id)
        answer["run"].pop("log", None)
        return answer

    async def _step(self, organization_id: str, run_id: UUID, body: StepInput) -> dict[str, Any]:
        org = _uuid("organization", organization_id)
        host = re.match(r"https://([^/]+)/", body.url or "")
        async with self._postgres._transaction(organization_id) as connection:
            row = await self._run(connection, org, run_id)
            if row["status"] not in {"waiting", "running"}:
                return {"action": "stop", "run": self.view_row(row)}
            platform = row["platform"]
            tasks: list[dict[str, Any]] = list(row["tasks"] or [])
            log: list[dict[str, Any]] = list(row["log"] or [])
            if body.result is not None:
                task = next((item for item in tasks if item["key"] == body.result.task), None)
                if body.result.ok and body.result.done and task:
                    task["done"] = True
                body.result.label = recipe_label(task, {"label": body.result.label}) if task else plain(body.result.label)[:120]
                log.append({"agent": (task or {}).get("agent", "estrategia"), "task": body.result.task, "action": body.result.action,
                            "label": body.result.label[:60], "page": body.result.page[:160], "ok": body.result.ok, "source": body.result.source,
                            "error": body.result.error[:120]})
            await connection.execute(
                """UPDATE ads_browser_runs SET status='running', tasks=%s, log=%s, steps=steps+1, updated_at=now()
                   WHERE organization_id=%s AND id=%s""", (Jsonb(tasks), Jsonb(log[-LOG_KEEP:]), org, run_id))
            steps = int(row["steps"]) + 1
        if body.result is not None:
            try:
                await self._learn(platform, body.result)
            except Exception:  # noqa: BLE001 - learning never breaks the run
                pass
        config = PLATFORMS[platform]
        if not host or host.group(1) not in config["hosts"]:
            return {"action": "goto", "url": config["start_url"], "agent": "estrategia", "say": f"Abrindo o {config['label']}"}
        if FORBIDDEN_PATHS.search(body.url):
            return await self._handover(organization_id, run_id, "Essa tela é de pagamento: com você.")
        if steps > MAX_STEPS:
            return await self._handover(organization_id, run_id, "Chegou ao limite de passos: confira e termine por aqui.")
        pending = [task for task in tasks if not task["done"]]
        if not pending:
            return await self._handover(organization_id, run_id, "Tudo preenchido. Confira o resumo e clique em Publicar.")
        elements = [element.model_dump() for element in body.elements]
        page = page_key(body.url, body.step)

        # 1. What Kiara already learned on this page (no model call).
        failed_labels = {item.get("label") for item in log[-3:] if not item.get("ok")}
        try:
            recipes = await self._recipes(platform, page)
        except Exception:  # noqa: BLE001 - no recipes: ask the model
            recipes = []
        for task in pending:
            for recipe in (item for item in recipes if item["task"] == task_kind(task["key"])):
                if recipe["label"] in failed_labels:
                    continue
                typing = recipe["action"] in {"type", "select", "upload"}
                if typing and not task.get("value"):
                    continue
                element = match_recipe(recipe, elements, typing)
                if element is None or forbidden(element):
                    continue
                await self._count(organization_id, run_id, learned=True)
                return {"action": recipe["action"], "i": element["i"], "task": task["key"], "agent": task["agent"],
                        "text": task.get("value", "") if typing else "", "key": "Enter" if recipe["action"] == "press" else "",
                        "done": bool(recipe["completes"]), "source": "aprendido", "page": page,
                        "say": f"{AGENTS[task['agent']]['name']}: já sei onde fica"}
        # Nothing left to fill that Kiara knows on this page: the "Próxima" she learned, once per page.
        last = log[-1] if log else {}
        if not (last.get("task") == "nav" and last.get("page") == page):
            for recipe in (item for item in recipes if item["task"] == "nav" and item["ok"] >= NAV_TRUST):
                element = match_recipe(recipe, elements, False)
                if element is None or forbidden(element):
                    continue
                await self._count(organization_id, run_id, learned=True)
                return {"action": "click", "i": element["i"], "task": "nav", "agent": pending[0]["agent"], "text": "", "key": "",
                        "done": False, "source": "aprendido", "page": page, "say": "Seguindo para a próxima etapa"}

        # 2. Claude guides (the model chain).
        answer = parse_action(await self._complete(agent_prompt(tasks, body, log, platform)))
        await self._count(organization_id, run_id, learned=False)
        return await self._checked(organization_id, run_id, answer, tasks, elements, page)

    async def _checked(self, organization_id: str, run_id: UUID, answer: dict[str, Any] | None, tasks: list[dict[str, Any]],
                       elements: list[dict[str, Any]], page: str) -> dict[str, Any]:
        if not answer:
            return {"action": "wait", "agent": "revisao", "say": "Pensando no próximo passo", "ms": 1500}
        action = str(answer.get("action") or "")
        keys = {task["key"]: task for task in tasks}
        task = keys.get(str(answer.get("task") or ""))
        agent = task["agent"] if task else (answer.get("agent") if answer.get("agent") in AGENTS else "estrategia")
        say = str(answer.get("say") or "")[:120]
        if action == "review":
            return await self._handover(organization_id, run_id, "Tudo preenchido. Confira o resumo e clique em Publicar.")
        if action == "skip" and task:
            await self._mark(organization_id, run_id, task["key"])
            return {"action": "wait", "agent": agent, "say": say or "Essa etapa não aparece aqui", "ms": 300}
        if action in {"wait", "scroll"}:
            return {"action": action, "agent": agent, "say": say, "ms": 1200}
        element = next((item for item in elements if item["i"] == answer.get("i")), None)
        if action not in ACTIONS or element is None:
            return {"action": "wait", "agent": agent, "say": "Procurando o campo", "ms": 1200}
        if forbidden(element):
            return await self._handover(organization_id, run_id, "Agora é com você: confira e clique em Publicar.")
        text = str(answer.get("text") or "")
        if action == "upload" and (not task or task.get("action") != "upload"):
            return {"action": "wait", "agent": agent, "say": "Só a mídia da campanha aprovada é enviada", "ms": 800}
        if action in {"type", "select", "upload"} and text not in allowed_texts(tasks):
            if task and task.get("value"):
                text = str(task["value"])  # the model points, the approved campaign decides the words
            else:
                return {"action": "wait", "agent": agent, "say": "Esse texto não está na campanha aprovada", "ms": 800}
        return {"action": action, "i": element["i"], "task": task["key"] if task else "nav", "agent": agent, "text": text,
                "key": "Enter" if action == "press" else "", "done": bool(answer.get("done")) and task is not None,
                "source": "claude", "page": page, "say": say}

    async def _count(self, organization_id: str, run_id: UUID, *, learned: bool) -> None:
        column = "learned_steps" if learned else "ai_steps"
        async with self._postgres._transaction(organization_id) as connection:
            await connection.execute(f"UPDATE ads_browser_runs SET {column}={column}+1 WHERE organization_id=%s AND id=%s",
                                     (_uuid("organization", organization_id), run_id))

    async def _mark(self, organization_id: str, run_id: UUID, key: str) -> None:
        org = _uuid("organization", organization_id)
        async with self._postgres._transaction(organization_id) as connection:
            row = await self._run(connection, org, run_id)
            tasks = [{**task, "done": True} if task["key"] == key else task for task in row["tasks"] or []]
            await connection.execute("UPDATE ads_browser_runs SET tasks=%s WHERE organization_id=%s AND id=%s",
                                     (Jsonb(tasks), org, run_id))

    async def _handover(self, organization_id: str, run_id: UUID, note: str) -> dict[str, Any]:
        run = await self.finish(organization_id, run_id, FinishInput(status="review", note=note))
        return {"action": "review", "agent": "revisao", "say": note, "run": run}


def create_ads_browser_router(service: AdsBrowserService | None) -> APIRouter:
    router = APIRouter(prefix="/v1/marketing", tags=["marketing"])

    def svc() -> AdsBrowserService:
        if service is None:
            raise ApiError(503, "marketing_unavailable", "O KIARA Marketing está indisponível no momento.")
        return service

    def can_write(context: RequestContext) -> None:
        if context.role not in WRITE_ROLES:
            raise ApiError(403, "insufficient_role", "Acesso restrito a quem administra o marketing da empresa.")

    @router.get("/ads-browser/active")
    async def active(context: Context) -> dict[str, Any]:
        can_write(context)
        return {"run": await svc().active(context.organization_id)}

    @router.get("/campaigns/{campaign_id}/ads-browser")
    async def for_campaign(campaign_id: UUID, context: Context) -> dict[str, Any]:
        return {"runs": await svc().for_campaign(context.organization_id, campaign_id)}

    @router.get("/ads-browser/{run_id}")
    async def read(run_id: UUID, context: Context) -> dict[str, Any]:
        return await svc().view(context.organization_id, run_id)

    @router.post("/ads-browser/{run_id}/step")
    async def step(run_id: UUID, body: StepInput, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().step(context.organization_id, run_id, body)

    @router.post("/ads-browser/{run_id}/finish")
    async def finish(run_id: UUID, body: FinishInput, context: Context) -> dict[str, Any]:
        can_write(context)
        return await svc().finish(context.organization_id, run_id, body)

    return router
