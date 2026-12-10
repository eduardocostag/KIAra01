"""Peça para a Kiara: the subscriber asks in one sentence and Kiara does it herself.

Kiara plans with the model, then calls the API's own routes in-process with the person's own credentials, so she
can do exactly what the screens do, with the same permissions, limits and checks (a team member's limits apply to
her too). Only the tools listed in TOOLS exist; their fields are read from the API's own OpenAPI description, so a
tool can never drift from its route. Anything that reaches people outside the workspace or changes settings
(sending a message, publishing, pausing an ad) waits for one tap on "Confirmar".
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import uuid
from dataclasses import dataclass
from typing import Annotated, Any, Awaitable, Callable

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from .http.context import RequestContext
from .http.dependencies import authenticated_context
from .http.errors import ApiError
from .product_guide import guide_text

Context = Annotated[RequestContext, Depends(authenticated_context)]
Ask = Callable[[list[dict[str, str]]], Awaitable[str]]
MAX_ROUNDS = 6
MAX_CALLS = 5
DEADLINE_SECONDS = 200  # Vercel stops the function at 300 s; the last round must still fit
SAFE_ID = re.compile(r"^[A-Za-z0-9_.:@-]{1,128}$")


@dataclass(frozen=True)
class Tool:
    name: str
    method: str
    path: str
    label: str          # what the person reads in the steps, past tense
    hint: str = ""      # when to use it, for the model
    confirm: bool = False
    module: str = ""    # the Kiara module it belongs to ("" = every account)
    need: str = ""      # what the client's business must have for it to make sense (see Profile.allows)


TOOLS: tuple[Tool, ...] = (
    # ---- read
    Tool("listar_leads", "GET", "/v1/pipeline", "Consultei os leads", "leads do funil com etapa, contato, próxima ação", module="leads"),
    Tool("resultados", "GET", "/v1/sales/results", "Consultei os resultados", "números de vendas e funil", module="leads"),
    Tool("previsao_vendas", "GET", "/v1/deals/report", "Consultei a previsão de vendas",
         "previsão do mês, negócios com chance de fechar, ganhos, perdas e motivos de perda (days=30)", module="leads"),
    Tool("ver_negociacao", "GET", "/v1/deals/{entry_id}", "Abri a negociação",
         "ficha da negociação de um lead, chance de fechar e se abriu a proposta", module="leads"),
    Tool("listar_conversas", "GET", "/v1/inbox/threads", "Consultei as conversas", "conversas do WhatsApp e Instagram", module="whatsapp"),
    Tool("ler_conversa", "GET", "/v1/inbox/threads/{thread_id}", "Li a conversa", "mensagens de uma conversa", module="whatsapp"),
    Tool("listar_registros", "GET", "/v1/service-requests", "Consultei agendamentos e pedidos",
         "agendamentos, pedidos e chamados (status open, done, cancelled, all)", module="whatsapp", need="actions"),
    Tool("listar_aprovacoes", "GET", "/v1/approvals", "Consultei as aprovações", "o que espera aprovação do dono"),
    Tool("listar_buscas", "GET", "/v1/hunter/searches", "Consultei as buscas do Hunter", module="leads"),
    Tool("ver_busca", "GET", "/v1/hunter/searches/{search_id}", "Abri a busca", "resultados (leads encontrados) de uma busca", module="leads"),
    Tool("ver_marketing", "GET", "/v1/marketing", "Consultei o marketing", "clientes/marcas, posts e entregas do marketing", module="marketing"),
    Tool("ver_anuncios", "GET", "/v1/marketing/clients/{client_id}/meta-ads", "Consultei os anúncios", module="marketing"),
    Tool("status_whatsapp", "GET", "/v1/whatsapp-official/status", "Conferi o WhatsApp", "conexão do WhatsApp oficial", module="whatsapp"),
    Tool("ver_negocio", "GET", "/v1/sales/service", "Consultei o negócio e preços", "nicho, serviços, preços, ações ligadas", module="whatsapp"),
    Tool("ver_perfil_vendas", "GET", "/v1/sales/profile", "Consultei o perfil de vendas", module="leads"),
    Tool("listar_conhecimento", "GET", "/v1/knowledge", "Consultei a base de conhecimento"),
    # ---- act inside the workspace (reversible, nobody outside is reached)
    Tool("atualizar_lead", "PATCH", "/v1/pipeline/{entry_id}", "Atualizei o lead",
         "muda etapa (new, qualified, contacted, opportunity, won, lost), próxima ação ou notas", module="leads"),
    Tool("escrever_mensagem", "POST", "/v1/sales/draft", "Escrevi a mensagem",
         "escreve a mensagem para um lead (não envia): devolva o texto ao dono", module="leads"),
    Tool("montar_proposta", "POST", "/v1/sales/proposal", "Montei a proposta", module="leads", need="services"),
    Tool("criar_site_demo", "POST", "/v1/sales/demo-site", "Criei o site demonstração",
         "prévia de site para um lead; o link é https://kiaraleads.com.br/demo/<token>", module="leads", need="sells_sites"),
    Tool("organizar_conversa", "PATCH", "/v1/inbox/threads/{thread_id}/triage", "Organizei a conversa",
         "resolve, snooze (until ISO) ou reopen", module="whatsapp"),
    Tool("marcar_lida", "POST", "/v1/inbox/threads/{thread_id}/read", "Marquei como lida", module="whatsapp"),
    Tool("atualizar_registro", "PATCH", "/v1/service-requests/{request_id}", "Atualizei o registro",
         "status done (concluído), cancelled ou open", module="whatsapp", need="actions"),
    Tool("buscar_leads", "POST", "/v1/hunter/searches", "Comecei uma busca de leads",
         'busca nova no Hunter (usa a cota): market "b2b" (empresas), query = tipo de negócio, location = cidade, '
         'sources ["google_maps"]; depois use ver_busca para ver os leads', module="leads"),
    Tool("adicionar_lead", "POST", "/v1/hunter/searches/{search_id}/results/{result_id}/add-lead", "Adicionei o lead ao funil", module="leads"),
    Tool("enriquecer_empresa", "POST", "/v1/leads/{consumer_id}/company", "Busquei os dados da empresa (CNPJ)", module="leads"),
    Tool("lembrar", "POST", "/v1/memory", "Guardei na memória", "algo que o dono pediu para lembrar"),
    Tool("adicionar_conhecimento", "POST", "/v1/knowledge", "Adicionei à base de conhecimento"),
    Tool("legenda", "POST", "/v1/marketing/caption", "Escrevi a legenda", module="marketing"),
    Tool("plano_de_conteudo", "POST", "/v1/marketing/clients/{client_id}/content-plan", "Montei o plano de conteúdo", module="marketing"),
    Tool("sugerir_anuncio", "POST", "/v1/marketing/clients/{client_id}/meta-ads/suggest", "Preparei sugestões de anúncio", module="marketing"),
    Tool("gerar_relatorio", "POST", "/v1/marketing/reports", "Gerei o relatório", module="marketing"),
    # ---- reaches people outside or changes how the business runs: one tap to confirm
    Tool("responder_conversa", "POST", "/v1/inbox/threads/{thread_id}/messages", "Enviei a mensagem",
         "envia mensagem ao cliente na conversa", confirm=True, module="whatsapp"),
    Tool("ligar_desligar_kiara_na_conversa", "PATCH", "/v1/inbox/threads/{thread_id}/automation",
         "Mudei o atendimento automático da conversa", confirm=True, module="whatsapp"),
    Tool("decidir_aprovacao", "POST", "/v1/approvals/{request_id}/decision", "Decidi a aprovação", confirm=True),
    Tool("pausar_anuncio", "POST", "/v1/marketing/meta-ads/{ad_id}/pause", "Pausei o anúncio", confirm=True, module="marketing"),
    Tool("retomar_anuncio", "POST", "/v1/marketing/meta-ads/{ad_id}/resume", "Retomei o anúncio", confirm=True, module="marketing"),
    Tool("aprovar_anuncio", "POST", "/v1/marketing/meta-ads/{ad_id}/approve", "Aprovei o anúncio", confirm=True, module="marketing"),
    Tool("publicar_agora", "POST", "/v1/marketing/deliverables/{deliverable_id}/publish-now", "Publiquei", confirm=True, module="marketing"),
    Tool("salvar_negocio", "PUT", "/v1/sales/service", "Salvei o negócio e preços",
         "envie o objeto completo lido em ver_negocio com a mudança", confirm=True, module="whatsapp"),
)
BY_NAME = {tool.name: tool for tool in TOOLS}
ALL_MODULES = ("leads", "whatsapp", "marketing", "chat")
SELLS_SITES = re.compile(r"\bsites?\b|landing ?pages?|web ?design|desenvolvimento web|cria[cç][aã]o de (?:sites?|lojas?)|loja virtual|"
                         r"p[aá]gina de vendas|programa[cç][aã]o web", re.IGNORECASE)


@dataclass(frozen=True)
class Profile:
    """What makes sense for this account: its modules, what it sells and what Kiara may do in its niche.
    System administrators get everything."""
    admin: bool
    modules: frozenset[str]
    needs: frozenset[str]

    def allows(self, tool: Tool) -> bool:
        if self.admin:
            return True
        return (not tool.module or tool.module in self.modules) and (not tool.need or tool.need in self.needs)


def account_modules(context: RequestContext) -> frozenset[str]:
    """The same rule as the site (apps/web/src/lib/modules.ts): what the administrator chose, Leads by default."""
    if context.modules is None:
        return frozenset({"leads"})
    keys = set(context.modules)
    if "automation" in keys:  # split into WhatsApp (service flows) and Leads (CRM routines) on 2026-12-07
        keys |= {"whatsapp", "leads"}
    return frozenset(keys & {"leads", "whatsapp", "marketing"})


async def load_profile(client: httpx.AsyncClient, context: RequestContext) -> Profile:
    from .admins import is_system_admin

    if is_system_admin(context.email):
        return Profile(True, frozenset(ALL_MODULES), frozenset({"services", "sells_sites", "actions"}))
    modules = account_modules(context)
    needs: set[str] = set()
    offer = ""
    try:
        sales = (await client.get("/v1/sales/profile")).json()
        offer = " ".join(str(sales.get(key) or "") for key in ("offer", "business_name")) if isinstance(sales, dict) else ""
        service = (await client.get("/v1/sales/service")).json()
        setup = service.get("setup") if isinstance(service, dict) else None
    except (httpx.HTTPError, ValueError):
        setup = None
    if SELLS_SITES.search(offer):
        needs.add("sells_sites")
    if isinstance(setup, dict):
        if any(isinstance(item, dict) and str(item.get("name") or "").strip() for item in setup.get("services") or []):
            needs.add("services")
        from .service_actions import enabled_actions
        from .service_setup import stored_setup

        kinds = enabled_actions(stored_setup(setup))
        if kinds:
            needs.add("actions")
            needs.update(f"action:{kind}" for kind in kinds)
    if offer.strip():
        needs.add("services")  # a written offer is enough for a proposal
    return Profile(False, modules, frozenset(needs))


# Ready-made requests shown when the panel opens: only what fits the account (admins see all).
SUGGESTIONS: tuple[tuple[str, str, str], ...] = (
    ("Quais leads devo chamar hoje?", "leads", ""),
    ("O que está esperando resposta no WhatsApp?", "whatsapp", ""),
    ("Quais agendamentos estão para confirmar?", "whatsapp", "action:schedule"),
    ("Quais pedidos estão em aberto?", "whatsapp", "action:order"),
    ("Quais chamados de suporte estão abertos?", "whatsapp", "action:ticket"),
    ("Monte uma proposta para o último lead", "leads", "services"),
    ("Crie um site demo para o último lead", "leads", "sells_sites"),
    ("Encontre novos clientes para mim", "leads", ""),
    ("Monte os posts da próxima semana", "marketing", ""),
    ("Como estão meus anúncios?", "marketing", ""),
)


def suggestions_for(profile: Profile, limit: int = 4) -> list[str]:
    fitting = [text for text, module, need in SUGGESTIONS
               if profile.admin or (module in profile.modules and (not need or need in profile.needs))]
    return fitting if profile.admin else fitting[:limit]


# ---------------------------------------------------------------- tool signatures, from the API's own description

def _resolve(spec: dict[str, Any], schema: dict[str, Any], depth: int = 0) -> dict[str, Any]:
    if "$ref" in schema and depth < 6:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return _resolve(spec, spec.get("components", {}).get("schemas", {}).get(name, {}), depth + 1)
    for key in ("anyOf", "oneOf", "allOf"):
        options = [item for item in schema.get(key) or [] if item.get("type") != "null"]
        if options and depth < 6:
            return _resolve(spec, options[0], depth + 1)
    return schema


def _type(spec: dict[str, Any], schema: dict[str, Any]) -> str:
    schema = _resolve(spec, schema)
    if schema.get("enum"):
        return "|".join(str(item) for item in schema["enum"][:8])
    if schema.get("type") == "array":
        return f"lista de {_type(spec, schema.get('items') or {})}"
    if schema.get("type") == "object" and schema.get("properties"):
        return "{" + ", ".join(f"{key}: {_type(spec, value)}" for key, value in list(schema["properties"].items())[:10]) + "}"
    return str(schema.get("format") or schema.get("type") or "valor")


def signature(spec: dict[str, Any], tool: Tool) -> dict[str, Any]:
    """Path, query and body fields of the tool's route."""
    operation = (spec.get("paths", {}).get(tool.path) or {}).get(tool.method.lower()) or {}
    path = re.findall(r"\{(\w+)\}", tool.path)
    query = {param["name"]: _type(spec, param.get("schema") or {}) for param in operation.get("parameters") or []
             if param.get("in") == "query"}
    headers = {str(param["name"]).lower() for param in operation.get("parameters") or [] if param.get("in") == "header"}
    body: dict[str, str] = {}
    required: list[str] = []
    content = ((operation.get("requestBody") or {}).get("content") or {}).get("application/json") or {}
    if content:
        schema = _resolve(spec, content.get("schema") or {})
        required = list(schema.get("required") or [])
        body = {key: _type(spec, value) for key, value in (schema.get("properties") or {}).items()}
    versioned = bool(headers & {"x-kiara-version", "if-match"})
    return {"path": path, "query": query, "body": body, "required": required, "versioned": versioned,
            "idempotent": "idempotency-key" in headers}


def catalog_text(spec: dict[str, Any], profile: Profile | None = None) -> str:
    lines = []
    for tool in TOOLS:
        if profile is not None and not profile.allows(tool):
            continue
        sig = signature(spec, tool)
        fields = [f"{name}*" for name in sig["path"]] + (["version*: integer (a versão atual do item, vem na consulta)"] if sig["versioned"] else [])
        fields += [f"{name}: {kind}" for name, kind in sig["query"].items()]
        fields += [f"{name}{'*' if name in sig['required'] else ''}: {kind}" for name, kind in sig["body"].items()]
        mark = " [pede confirmação]" if tool.confirm else ""
        lines.append(f"- {tool.name}({'; '.join(fields)}){mark}{': ' + tool.hint if tool.hint else ''}")
    return "\n".join(lines)


# ---------------------------------------------------------------- results, small enough for the model

def compact(value: Any, depth: int = 0) -> Any:
    if depth > 5:
        return "…"
    if isinstance(value, dict):
        return {key: compact(item, depth + 1) for key, item in value.items()
                if item not in (None, "", [], {}) and key not in {"raw", "html", "embedding", "metadata_raw"}}
    if isinstance(value, list):
        items = [compact(item, depth + 1) for item in value[:15]]
        return items + ([f"... mais {len(value) - 15}"] if len(value) > 15 else [])
    if isinstance(value, str) and len(value) > 300:
        return value[:300] + "…"
    return value


def for_model(value: Any, limit: int = 3500) -> str:
    text = json.dumps(compact(value), ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + "…(cortado)"


# ---------------------------------------------------------------- running one tool

async def call_tool(client: httpx.AsyncClient, spec: dict[str, Any], name: str, args: Any,
                    profile: Profile | None = None) -> dict[str, Any]:
    tool = BY_NAME.get(str(name))
    if tool is None:
        return {"ok": False, "error": f"Ferramenta desconhecida: {name}"}
    if profile is not None and not profile.allows(tool):
        return {"ok": False, "error": "Isso não faz parte do seu plano ou do seu negócio."}
    args = dict(args) if isinstance(args, dict) else {}
    sig = signature(spec, tool)
    path = tool.path
    for key in sig["path"]:
        value = str(args.pop(key, "") or "")
        if not SAFE_ID.match(value):
            return {"ok": False, "error": f"Falta o identificador {key} (consulte antes para obter o id)."}
        path = path.replace("{" + key + "}", value)
    words = _fold(str(args.pop("filtro", "") or "")).split() if tool.method == "GET" else []
    query = {key: args[key] for key in sig["query"] if key in args and args[key] not in (None, "")}
    body = {key: args[key] for key in sig["body"] if key in args} if tool.method != "GET" else None
    if body is not None and "idempotency_key" in sig["body"] and not body.get("idempotency_key"):
        body["idempotency_key"] = uuid.uuid4().hex
    headers: dict[str, str] = {}
    if sig["idempotent"]:
        headers["Idempotency-Key"] = uuid.uuid4().hex
    if sig["versioned"] and str(args.get("version", "")).isdigit():
        headers["X-Kiara-Version"] = f'"{int(args["version"])}"'
    try:
        response = await client.request(tool.method, path, params=query or None, headers=headers or None,
                                        json=body if tool.method != "GET" and (body or sig["body"]) else None)
    except httpx.HTTPError:
        return {"ok": False, "error": "Não consegui executar agora."}
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code >= 400:
        message = (data.get("error") or {}).get("message") if isinstance(data, dict) else None
        if not message and isinstance(data, dict) and isinstance(data.get("detail"), list):
            message = "Dados inválidos: " + "; ".join(str(item.get("loc", [""])[-1]) + " " + str(item.get("msg", ""))
                                                       for item in data["detail"][:3] if isinstance(item, dict))
        return {"ok": False, "error": message or f"Falhou ({response.status_code})."}
    return {"ok": True, "data": filtered(data, words) if words else data}


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def filtered(data: Any, words: list[str]) -> Any:
    """Only the list items that mention every word (the first list found, top level or one key down)."""
    def keep(items: list[Any]) -> list[Any]:
        return [item for item in items if all(word in _fold(json.dumps(item, ensure_ascii=False, default=str)) for word in words)]
    if isinstance(data, list):
        return keep(data)
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, list):
                return {**data, key: keep(value)}
    return data


def internal_client(request: Request) -> httpx.AsyncClient:
    """The API itself, in-process, as the person who asked (their own token, their own permissions)."""
    headers = {"authorization": request.headers.get("authorization", ""), "x-kiara-agent": "1"}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app), base_url="http://kiara.internal",
                             headers=headers, timeout=110)


# ---------------------------------------------------------------- the plan-act loop

SYSTEM = """Você é a Kiara, a assistente que trabalha dentro do sistema do assinante (leads, WhatsApp, marketing).
O dono pede algo em uma frase e você FAZ, usando as ferramentas abaixo. Hoje é {today}.

Ações disponíveis. Você NÃO tem ferramentas nativas nem chamadas de função: para usar uma ação, escreva o nome
dela no campo "tool" do JSON. Campos com * são obrigatórios; ids você obtém consultando antes, nunca invente:
{catalog}

Toda consulta (listar_*, ver_*) aceita também filtro: palavras para trazer só os itens que as mencionam
(ex.: nome do lead). Listas longas vêm cortadas: use filtro quando procurar algo específico.

Responda SEMPRE só com JSON (sem texto antes ou depois, sem tags como <invoke>):
{{"calls": [{{"tool": "nome", "args": {{...}}}}], "say": "texto para o dono"}}
- Para agir ou consultar, preencha "calls" (até {max_calls} por vez). Você recebe os resultados e continua.
- Quando terminar, mande "calls": [] e em "say" conte em português, curto e direto, o que fez e o resultado.
  Sem markdown, sem asteriscos, sem nomes de ferramentas ou ids. Pode usar listas com "• ".
- Ferramentas [pede confirmação] não são executadas na hora: o dono confirma com um toque. Chame-as normalmente
  quando o pedido for claro; diga em "say" o que vai acontecer quando ele confirmar.
- Mensagem para lead sem conversa aberta: use escrever_mensagem e devolva o texto pronto em "say".
- Se faltar informação essencial, pergunte em "say" (calls vazio). Se algo falhar, explique em uma frase.
- Nunca diga que fez algo que não fez.
- Se perguntarem como fazer algo ou onde fica, explique pelo menu (ex.: WhatsApp → Caixa de entrada), sem endereços.

Onde fica cada coisa no sistema deste assinante:
{guide}
"""


_INVOKE = re.compile(r"<invoke\s+name=[\"']([\w-]+)[\"']\s*>(.*?)</invoke>", re.DOTALL)
_PARAMETER = re.compile(r"<parameter\s+name=[\"']([\w-]+)[\"'][^>]*>(.*?)</parameter>", re.DOTALL)
_TECHNICAL = re.compile(r"</?(?:invoke|parameter|function_calls|antml|tool_use)\b|\bJSON\b|^\s*[{\[]", re.IGNORECASE)


def _parameter_value(raw: str) -> Any:
    raw = raw.strip()
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def parse_plan(text: str) -> dict[str, Any]:
    """The model's plan. JSON is asked for; the native tool-call markup some models fall back to is read too.
    "ok" is False when the answer had neither: it is never shown as is (it may be markup or English)."""
    text = text or ""
    for match in re.finditer(r"\{.*\}", text, re.DOTALL):
        try:
            data = json.loads(match.group(0))
        except ValueError:
            continue
        if isinstance(data, dict) and ("calls" in data or "say" in data):
            calls = [call for call in data.get("calls") or [] if isinstance(call, dict) and call.get("tool")][:MAX_CALLS]
            return {"calls": calls, "say": _clean_say(str(data.get("say") or "")), "ok": True}
    invoked = [{"tool": name, "args": {key: _parameter_value(value) for key, value in _PARAMETER.findall(body)}}
               for name, body in _INVOKE.findall(text) if name in BY_NAME]
    if invoked:
        return {"calls": invoked[:MAX_CALLS], "say": "", "ok": True}
    plain = text.strip()
    if plain and not _TECHNICAL.search(plain) and "<" not in plain:
        return {"calls": [], "say": plain, "ok": True}  # a plain answer in words
    return {"calls": [], "say": "", "ok": False}


def _clean_say(say: str) -> str:
    """No markup, ids or English self-talk reach the person."""
    say = re.sub(r"<[^>]{1,200}>", "", say).strip()
    return say


async def plan_with_retry(ask: Ask, conversation: list[dict[str, str]]) -> dict[str, Any]:
    """Asks again (at most twice) when the answer came in the wrong shape."""
    plan = parse_plan(await ask(conversation))
    for _attempt in range(2):
        if plan["ok"]:
            return plan
        plan = parse_plan(await ask(conversation + [{"role": "user", "content": FORMAT_REMINDER}]))
    return plan


FORMAT_REMINDER = ('Formato errado. Não use tags nem chamadas de função nativas. Responda agora só com uma linha JSON, '
                   'por exemplo {"calls": [{"tool": "listar_leads", "args": {}}], "say": ""} ou '
                   '{"calls": [], "say": "resposta para o dono"}.')


class AskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2000)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=12)


class ConfirmInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calls: list[dict[str, Any]] = Field(min_length=1, max_length=10)


async def _default_ask(conversation: list[dict[str, str]]) -> str:
    from .chat import complete_conversation

    text, _model = await complete_conversation(conversation, max_tokens=1200)
    return text


def _step(tool: Tool, result: dict[str, Any]) -> dict[str, Any]:
    return {"label": tool.label, "ok": result["ok"], **({"error": result["error"]} if not result["ok"] else {})}


async def run(ask: Ask, client: httpx.AsyncClient, spec: dict[str, Any], message: str, history: list[dict[str, str]],
              today: str, profile: Profile | None = None) -> dict[str, Any]:
    conversation = [{"role": "system", "content": SYSTEM.format(today=today, catalog=catalog_text(spec, profile), max_calls=MAX_CALLS,
                                                                guide=guide_text(None if profile.admin else set(profile.modules)))}]
    for turn in history[-12:]:
        if turn.get("role") in {"user", "assistant"} and isinstance(turn.get("content"), str):
            conversation.append({"role": turn["role"], "content": turn["content"][:1500]})
    conversation.append({"role": "user", "content": message})
    steps: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    say = ""
    started = time.monotonic()
    for _round in range(MAX_ROUNDS):
        if time.monotonic() - started > DEADLINE_SECONDS:
            say = say or "Fiz parte do pedido; peça de novo para eu continuar."
            break
        plan = await plan_with_retry(ask, conversation)
        say = plan["say"] or say
        if not plan["calls"]:
            break
        observations = []
        for call in plan["calls"]:
            tool = BY_NAME.get(str(call.get("tool")))
            if tool is None or (profile is not None and not profile.allows(tool)):
                observations.append(f"{call.get('tool')}: ação não disponível para este cliente")
                continue
            if tool.confirm:
                pending.append({"tool": tool.name, "args": call.get("args") or {}, "label": tool.label})
                observations.append(f"{tool.name}: aguardando confirmação do dono (não execute de novo)")
                continue
            result = await call_tool(client, spec, tool.name, call.get("args"), profile)
            steps.append(_step(tool, result))
            observations.append(f"{tool.name}: " + (for_model(result["data"]) if result["ok"] else "ERRO " + result["error"]))
        conversation.append({"role": "assistant", "content": json.dumps({"calls": plan["calls"], "say": plan["say"]}, ensure_ascii=False)})
        conversation.append({"role": "user", "content": "Resultados:\n" + "\n".join(observations)})
    else:
        conversation.append({"role": "user", "content": "Pare aqui e responda só com o say final, calls vazio."})
        say = (await plan_with_retry(ask, conversation))["say"] or say
    return {"reply": say or ("Preparei para você confirmar." if pending else "Não consegui concluir agora."),
            "steps": steps, "pending": pending}


def create_agent_router(ask: Ask | None = None, usage=None) -> APIRouter:
    router = APIRouter(prefix="/v1/agent", tags=["agent"])

    async def model(conversation: list[dict[str, str]]) -> str:
        return await (ask or _default_ask)(conversation)

    def guard(request: Request) -> None:
        if request.headers.get("x-kiara-agent"):
            raise ApiError(400, "agent_recursion", "A Kiara não pode chamar a si mesma.")

    @router.post("/ask")
    async def ask_route(body: AskInput, request: Request, context: Context) -> dict[str, Any]:
        guard(request)
        if usage:
            await usage.consume(context, "ai_messages")
        from datetime import datetime, timedelta, timezone

        today = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y %H:%M (%A)")
        async with internal_client(request) as client:
            profile = await load_profile(client, context)
            return await run(model, client, request.app.openapi(), body.message.strip(), body.history, today, profile)

    @router.get("/suggestions")
    async def suggestions_route(request: Request, context: Context) -> dict[str, Any]:
        guard(request)
        async with internal_client(request) as client:
            return {"suggestions": suggestions_for(await load_profile(client, context))}

    @router.post("/confirm")
    async def confirm_route(body: ConfirmInput, request: Request, context: Context) -> dict[str, Any]:
        """Runs what the person confirmed; each call is still checked against the tool list and their permissions."""
        guard(request)
        spec = request.app.openapi()
        steps = []
        async with internal_client(request) as client:
            profile = await load_profile(client, context)
            for call in body.calls:
                tool = BY_NAME.get(str(call.get("tool")))
                if tool is None or not profile.allows(tool):
                    raise ApiError(422, "unknown_tool", "Ação desconhecida.")
                steps.append(_step(tool, await call_tool(client, spec, tool.name, call.get("args"), profile)))
        done = sum(1 for step in steps if step["ok"])
        reply = "Pronto." if done == len(steps) else ("Não deu certo." if not done else f"Fiz {done} de {len(steps)}.")
        return {"reply": reply, "steps": steps}

    return router
