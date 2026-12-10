/**
 * Kiara Atendimento: the blocks of a WhatsApp service flow, their settings, their exits and ready-made flows.
 * Mirrors services/api/kiara_api/attendance_engine.py (block types, config keys and port names must match).
 */

export type Option = { id: string; label: string }
export type FieldType = "text" | "textarea" | "select" | "number" | "options" | "queue" | "variable"
export type Field = {
  key: string
  label: string
  type: FieldType
  placeholder?: string
  hint?: string
  options?: { value: string; label: string }[]
  min?: number
  max?: number
  /** Accepts {{variables}} (shows the insert button). */
  variables?: boolean
  /** Only shown when another setting has this value. */
  when?: { key: string; value: string }
}
export type CategoryId = "start" | "messages" | "data" | "ai" | "logic" | "actions"
export type BlockKind = {
  type: string
  category: CategoryId
  label: string
  description: string
  icon: string
  fields: Field[]
  defaults: Record<string, unknown>
  /** What the block reads and writes, shown in the block panel. */
  input: string
  output: string
}
export type FlowNode = { id: string; type: string; x: number; y: number; config: Record<string, unknown> }
export type FlowEdge = { id: string; from: string; to: string; port?: string }
export type Definition = { nodes: FlowNode[]; edges: FlowEdge[] }
export type Port = { id: string; label: string; tone?: "ok" | "warn" | "muted" }

export const categories: Record<CategoryId, { label: string; color: string }> = {
  start: { label: "Início", color: "#f5a524" },
  messages: { label: "Mensagens", color: "#34d399" },
  data: { label: "Dados", color: "#2dd4bf" },
  ai: { label: "Inteligência", color: "#a78bfa" },
  logic: { label: "Lógica", color: "#94a3b8" },
  actions: { label: "Ações", color: "#38bdf8" },
}

const collectKinds = [
  { value: "name", label: "Nome" }, { value: "email", label: "E-mail" }, { value: "phone", label: "Telefone" },
  { value: "cpf", label: "CPF" }, { value: "cnpj", label: "CNPJ" }, { value: "date", label: "Data (dd/mm)" },
  { value: "number", label: "Número" }, { value: "text", label: "Texto livre" },
]
const stages = [
  { value: "", label: "Não mudar a etapa" }, { value: "new", label: "Novo" }, { value: "contacted", label: "Em contato" },
  { value: "qualified", label: "Qualificado" }, { value: "opportunity", label: "Oportunidade" }, { value: "won", label: "Ganho" }, { value: "lost", label: "Perdido" },
]
const timeoutField: Field = { key: "timeout_minutes", label: "Sem resposta depois de (minutos)", type: "number", min: 0, max: 10080, hint: "0 = espera sem limite. Com tempo, aparece a saída \"Sem resposta\"." }
const retriesField: Field = { key: "retries", label: "Tentativas antes de desistir", type: "number", min: 0, max: 5, hint: "Depois disso segue pela saída \"Não entendeu\" (ou chama um atendente)." }

export const blockKinds: BlockKind[] = [
  {
    type: "start", category: "start", label: "Início", icon: "Zap",
    description: "Quando o fluxo começa: qualquer mensagem de um contato, ou só mensagens com certas palavras.",
    fields: [
      { key: "match", label: "Começa com", type: "select", options: [{ value: "any", label: "Qualquer mensagem do contato" }, { value: "keywords", label: "Mensagens com palavras-chave" }] },
      { key: "keywords", label: "Palavras-chave", type: "text", placeholder: "consulta, agendar, marcar", hint: "Separe por vírgula. Fluxos com palavra-chave têm prioridade.", when: { key: "match", value: "keywords" } },
    ],
    defaults: { match: "any" }, input: "Primeira mensagem do contato", output: "{{mensagem}}, {{protocolo}}",
  },
  {
    type: "send", category: "messages", label: "Mensagem", icon: "MessageCircle",
    description: "Envia uma mensagem do atendimento.",
    fields: [{ key: "text", label: "Mensagem", type: "textarea", placeholder: "Olá, {{contato.primeiro_nome}}! Seu protocolo é {{protocolo}}.", variables: true }],
    defaults: { text: "" }, input: "Variáveis da conversa", output: "Segue para o próximo bloco",
  },
  {
    type: "menu", category: "messages", label: "Menu", icon: "ListOrdered",
    description: "Pergunta com opções: no WhatsApp oficial vira botões (até 3) ou lista.",
    fields: [
      { key: "text", label: "Pergunta", type: "textarea", placeholder: "Como posso ajudar?", variables: true },
      { key: "options", label: "Opções (cada uma vira uma saída)", type: "options", hint: "Até 10 opções, com até 24 letras cada." },
      { key: "variable", label: "Salvar a escolha em", type: "variable", placeholder: "opcao" },
      { key: "invalid_text", label: "Quando não entender", type: "text", placeholder: "Não entendi. Responda com o número de uma das opções:", variables: true },
      retriesField, timeoutField,
    ],
    defaults: { text: "Como posso ajudar?", options: [{ id: "o1", label: "Opção 1" }, { id: "o2", label: "Opção 2" }], variable: "opcao", retries: 2, timeout_minutes: 0 },
    input: "Resposta do contato (número, texto ou toque)", output: "a variável escolhida recebe o texto da opção",
  },
  {
    type: "collect", category: "data", label: "Coletar dado", icon: "TextCursorInput",
    description: "Pede um dado ao contato (nome, e-mail, telefone, CPF...) e valida antes de continuar.",
    fields: [
      { key: "question", label: "Pergunta", type: "textarea", placeholder: "Qual o seu nome?", variables: true },
      { key: "kind", label: "Tipo de dado", type: "select", options: collectKinds },
      { key: "variable", label: "Salvar em variável", type: "variable", placeholder: "nome_cliente" },
      { key: "invalid_text", label: "Quando o dado for inválido", type: "text", placeholder: "Não consegui validar essa resposta. Pode enviar de novo?", variables: true },
      retriesField, timeoutField,
    ],
    defaults: { question: "", kind: "name", variable: "nome_cliente", retries: 2, timeout_minutes: 0 },
    input: "Resposta do contato", output: "{{variável}} com o valor validado",
  },
  {
    type: "wait", category: "data", label: "Aguardar resposta", icon: "Clock",
    description: "Espera a próxima mensagem do contato e guarda o que ele escreveu, sem validar.",
    fields: [
      { key: "text", label: "Mensagem antes de esperar (opcional)", type: "textarea", placeholder: "Descreva o problema com o máximo de detalhes.", variables: true },
      { key: "variable", label: "Salvar resposta em", type: "variable", placeholder: "descricao" },
      timeoutField,
    ],
    defaults: { variable: "resposta", timeout_minutes: 0 }, input: "Próxima mensagem do contato", output: "{{variável}} com a mensagem",
  },
  {
    type: "ai_answer", category: "ai", label: "IA responde", icon: "Sparkles",
    description: "A IA conversa com o contato usando o conhecimento da empresa até resolver ou precisar de uma pessoa.",
    fields: [
      { key: "opening", label: "Mensagem de abertura (opcional)", type: "textarea", placeholder: "Me conte o que está acontecendo.", hint: "Sem abertura, a IA responde direto à última mensagem do contato.", variables: true },
      { key: "instructions", label: "Instruções para a IA nesta etapa", type: "textarea", placeholder: "Ajude com dúvidas de acesso e configuração (N1). Não prometa prazos.", variables: true },
      { key: "max_turns", label: "Máximo de respostas da IA", type: "number", min: 1, max: 30, hint: "Ao chegar no limite, segue pela saída \"Precisa de atendente\"." },
      timeoutField,
    ],
    defaults: { max_turns: 8, timeout_minutes: 0 }, input: "Conhecimento da empresa + conversa + dados coletados", output: "Resolvido, ou precisa de atendente",
  },
  {
    type: "ai_route", category: "ai", label: "IA identifica o assunto", icon: "BrainCircuit",
    description: "A IA lê a mensagem e escolhe o assunto (cada assunto vira uma saída). Ótimo para triagem sem menu.",
    fields: [
      { key: "categories", label: "Assuntos (cada um vira uma saída)", type: "options" },
      { key: "source", label: "Ler a variável", type: "variable", placeholder: "mensagem", hint: "Padrão: a última mensagem do contato." },
      { key: "instructions", label: "Orientação (opcional)", type: "text", placeholder: "Boleto, nota fiscal e pagamento são Financeiro." },
    ],
    defaults: { categories: [{ id: "c1", label: "Suporte técnico" }, { id: "c2", label: "Financeiro" }], source: "mensagem" },
    input: "{{mensagem}} ou outra variável", output: "Uma saída por assunto, ou \"Outro assunto\"",
  },
  {
    type: "condition", category: "logic", label: "Condição", icon: "GitBranch",
    description: "Divide o caminho conforme o valor de uma variável.",
    fields: [
      { key: "variable", label: "Variável", type: "variable", placeholder: "opcao" },
      { key: "operator", label: "Regra", type: "select", options: [{ value: "contains", label: "Contém" }, { value: "equals", label: "É igual a" }, { value: "empty", label: "Está vazia" }, { value: "not_empty", label: "Está preenchida" }] },
      { key: "value", label: "Valor", type: "text", placeholder: "urgente", variables: true },
    ],
    defaults: { operator: "contains" }, input: "Uma variável", output: "Sim ou Não",
  },
  {
    type: "hours", category: "logic", label: "Horário de atendimento", icon: "CalendarClock",
    description: "Divide o caminho entre dentro e fora do horário definido em Filas e horários.",
    fields: [], defaults: {}, input: "Data e hora (Brasília)", output: "Aberto ou Fechado",
  },
  {
    type: "set", category: "logic", label: "Definir variável", icon: "Variable",
    description: "Guarda um valor para usar nos próximos blocos.",
    fields: [{ key: "variable", label: "Variável", type: "variable", placeholder: "prioridade" }, { key: "value", label: "Valor", type: "text", placeholder: "alta", variables: true }],
    defaults: {}, input: "Variáveis da conversa", output: "{{variável}} com o valor",
  },
  {
    type: "transfer", category: "actions", label: "Transferir para atendente", icon: "Headset",
    description: "Passa a conversa para uma fila (N1, N2, Financeiro...). O fluxo para e a equipe é avisada com os dados coletados.",
    fields: [
      { key: "queue", label: "Fila", type: "queue", placeholder: "Suporte N1" },
      { key: "message", label: "Mensagem para o contato", type: "textarea", placeholder: "Vou te passar para um especialista. Seu protocolo é {{protocolo}}.", variables: true },
    ],
    defaults: { queue: "" }, input: "Todos os dados coletados", output: "Aviso na Central e conversa na Caixa de entrada",
  },
  {
    type: "crm", category: "actions", label: "Atualizar CRM", icon: "UsersRound",
    description: "Muda a etapa do contato no CRM e registra a próxima ação.",
    fields: [{ key: "stage", label: "Etapa", type: "select", options: stages }, { key: "note", label: "Próxima ação", type: "text", placeholder: "Confirmar consulta para {{dia}}", variables: true }],
    defaults: { stage: "" }, input: "Variáveis da conversa", output: "Contato atualizado no CRM",
  },
  {
    type: "notify", category: "actions", label: "Avisar equipe", icon: "BellRing",
    description: "Cria um aviso na Central de aprovações sem parar o fluxo.",
    fields: [{ key: "text", label: "Aviso", type: "textarea", placeholder: "{{contato.nome}} pediu segunda via do boleto.", variables: true }],
    defaults: {}, input: "Variáveis da conversa", output: "Aviso na Central",
  },
  {
    type: "end", category: "actions", label: "Encerrar", icon: "CircleCheck",
    description: "Encerra o atendimento automático. Uma nova mensagem do contato começa o fluxo de novo.",
    fields: [{ key: "message", label: "Mensagem final (opcional)", type: "textarea", placeholder: "Atendimento encerrado. Protocolo {{protocolo}}.", variables: true }],
    defaults: {}, input: "Variáveis da conversa", output: "Fim",
  },
]

export const blockKind = (type: string) => blockKinds.find((kind) => kind.type === type)

/** The built-in variables every flow has, shown in the block panel. */
export const builtinVariables: { name: string; label: string; example: string }[] = [
  { name: "contato.nome", label: "Nome do contato no WhatsApp", example: "Maria Souza" },
  { name: "contato.primeiro_nome", label: "Primeiro nome", example: "Maria" },
  { name: "contato.telefone", label: "Telefone do contato", example: "+5511999990000" },
  { name: "mensagem", label: "Última mensagem do contato", example: "Meu boleto venceu" },
  { name: "protocolo", label: "Protocolo do atendimento", example: "20261204-4821" },
  { name: "data", label: "Data de hoje", example: "04/12/2026" },
  { name: "hora", label: "Hora agora", example: "14:32" },
]

export function variableName(value: unknown): string {
  return String(value ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim().replace(/\s+/g, "_").replace(/[^a-z0-9_]/g, "").slice(0, 40)
}

/** Variables the flow's blocks produce (collected data, menu choices, values set). */
export function flowVariables(definition: Definition): { name: string; from: string }[] {
  const seen = new Map<string, string>()
  for (const node of definition.nodes) {
    const kind = blockKind(node.type)
    if (!kind) continue
    if (["collect", "wait", "menu", "set"].includes(node.type)) {
      const name = variableName(node.config.variable) || (node.type === "menu" ? "opcao" : node.type === "set" ? "" : "resposta")
      if (name && !seen.has(name)) seen.set(name, kind.label)
    }
  }
  return [...seen].map(([name, from]) => ({ name, from }))
}

export function optionList(value: unknown): Option[] {
  return Array.isArray(value) ? value.filter((item): item is Option => Boolean(item && typeof item.id === "string" && typeof item.label === "string")) : []
}

/** The exits of a block, in order (wires connect to these). */
export function ports(node: FlowNode): Port[] {
  const timeout = Number(node.config.timeout_minutes) > 0 ? [{ id: "timeout", label: "Sem resposta", tone: "muted" as const }] : []
  switch (node.type) {
    case "menu": return [...optionList(node.config.options).map((option) => ({ id: option.id, label: option.label || "Opção" })), { id: "invalid", label: "Não entendeu", tone: "warn" }, ...timeout]
    case "collect": return [{ id: "out", label: "Válido", tone: "ok" }, { id: "invalid", label: "Não entendeu", tone: "warn" }, ...timeout]
    case "wait": return [{ id: "out", label: "Respondeu", tone: "ok" }, ...timeout]
    case "ai_answer": return [{ id: "resolved", label: "Resolvido", tone: "ok" }, { id: "human", label: "Precisa de atendente", tone: "warn" }, ...timeout]
    case "ai_route": return [...optionList(node.config.categories).map((option) => ({ id: option.id, label: option.label || "Assunto" })), { id: "other", label: "Outro assunto", tone: "muted" }]
    case "condition": return [{ id: "yes", label: "Sim", tone: "ok" }, { id: "no", label: "Não", tone: "warn" }]
    case "hours": return [{ id: "open", label: "Aberto", tone: "ok" }, { id: "closed", label: "Fechado", tone: "warn" }]
    case "transfer": case "end": return []
    default: return [{ id: "out", label: "" }]
  }
}

/** One line under the block title so the canvas reads like the conversation. */
export function preview(node: FlowNode): string {
  const c = node.config
  const text = (value: unknown) => String(value ?? "").replace(/\s+/g, " ").trim()
  switch (node.type) {
    case "start": return c.match === "keywords" ? `Palavras: ${text(c.keywords) || "—"}` : "Qualquer mensagem"
    case "send": return text(c.text) || "Sem texto"
    case "menu": return text(c.text) || "Pergunta"
    case "collect": return `${collectKinds.find((kind) => kind.value === c.kind)?.label ?? "Dado"} → {{${variableName(c.variable) || "resposta"}}}`
    case "wait": return `Guarda em {{${variableName(c.variable) || "resposta"}}}`
    case "ai_answer": return text(c.instructions) || "Responde com o conhecimento da empresa"
    case "ai_route": return `${optionList(c.categories).length} assunto(s)`
    case "condition": return `${text(c.variable) || "variável"} ${{ contains: "contém", equals: "=", empty: "vazia", not_empty: "preenchida" }[String(c.operator)] ?? ""} ${text(c.value)}`.trim()
    case "transfer": return `Fila: ${text(c.queue) || "equipe"}`
    case "crm": return stages.find((stage) => stage.value === c.stage)?.label ?? "CRM"
    case "notify": return text(c.text) || "Aviso para a equipe"
    case "end": return text(c.message) || "Fim do atendimento"
    case "set": return `{{${variableName(c.variable)}}} = ${text(c.value)}`
    default: return ""
  }
}

let counter = 0
export const newId = (prefix: string) => `${prefix}-${Date.now().toString(36)}-${(counter++).toString(36)}`

export function newNode(type: string, x: number, y: number, config: Record<string, unknown> = {}): FlowNode {
  const kind = blockKind(type)
  const defaults = JSON.parse(JSON.stringify(kind?.defaults ?? {})) as Record<string, unknown>
  // Option ids must be unique per flow so each exit keeps its wire.
  for (const key of ["options", "categories"]) if (Array.isArray(defaults[key])) defaults[key] = optionList(defaults[key]).map((option) => ({ ...option, id: newId("o") }))
  return { id: newId("n"), type, x, y, config: { ...defaults, ...config } }
}

/** Client-side check before turning a flow on (the server checks again). */
export function problems(definition: Definition): string[] {
  const found: string[] = []
  const starts = definition.nodes.filter((node) => node.type === "start")
  if (starts.length !== 1) found.push("O fluxo precisa de exatamente um bloco Início.")
  else if (!definition.edges.some((edge) => edge.from === starts[0].id)) found.push("Ligue o bloco Início ao primeiro passo do atendimento.")
  for (const node of definition.nodes) {
    if (node.type === "menu" && !optionList(node.config.options).some((option) => option.label.trim())) found.push("Um bloco Menu está sem opções.")
    if (node.type === "ai_route" && !optionList(node.config.categories).some((option) => option.label.trim())) found.push("Um bloco \"IA identifica o assunto\" está sem assuntos.")
    if (node.type === "collect" && !String(node.config.question ?? "").trim()) found.push("Um bloco Coletar dado está sem pergunta.")
    if (node.type === "send" && !String(node.config.text ?? "").trim()) found.push("Um bloco Mensagem está sem texto.")
  }
  return found
}

// ---------------------------------------------------------------- ready-made flows

type Build = () => { name: string; definition: Definition }
const opt = (label: string): Option => ({ id: newId("o"), label })

function wire(edges: FlowEdge[], from: FlowNode, to: FlowNode, port?: string) {
  edges.push({ id: newId("e"), from: from.id, to: to.id, ...(port ? { port } : {}) })
}

const supportN1N2: Build = () => {
  const edges: FlowEdge[] = []
  const start = newNode("start", 40, 240)
  const hours = newNode("hours", 320, 240)
  const closed = newNode("send", 600, 470, { text: "Olá! Nosso atendimento humano funciona de segunda a sexta, das 8h às 18h. Já registrei seu contato (protocolo {{protocolo}}) e vamos te responder assim que abrirmos." })
  const closedTransfer = newNode("transfer", 880, 470, { queue: "Suporte N1", message: "" })
  const hello = newNode("send", 600, 120, { text: "Olá, {{contato.primeiro_nome}}! Sou a assistente virtual. Seu protocolo é {{protocolo}}." })
  const options = [opt("Suporte técnico"), opt("Financeiro"), opt("Comercial"), opt("Falar com atendente")]
  const menu = newNode("menu", 880, 100, { text: "Como posso ajudar?", options, variable: "assunto", timeout_minutes: 30 })
  const name = newNode("collect", 1180, 0, { question: "Para começar, qual o seu nome completo?", kind: "name", variable: "nome_cliente" })
  const describe = newNode("ai_answer", 1460, 0, { opening: "Obrigada, {{nome_cliente}}! Me conte o que está acontecendo.", instructions: "Você é o suporte N1: resolva dúvidas de acesso, senha, configuração e uso com base no conhecimento da empresa. Se for erro do sistema, falha que exige acesso interno ou o cliente estiver insatisfeito, passe para o N2.", max_turns: 8 })
  const solved = newNode("end", 1760, -80, { message: "Que bom que resolvemos, {{nome_cliente}}! Protocolo {{protocolo}}. Se precisar, é só chamar." })
  const n2 = newNode("transfer", 1760, 80, { queue: "Suporte N2", message: "Vou passar seu atendimento para nossa equipe técnica (N2), {{nome_cliente}}. Protocolo {{protocolo}}." })
  const document = newNode("collect", 1180, 190, { question: "Para localizar seu cadastro, informe o CPF ou CNPJ do titular.", kind: "text", variable: "documento" })
  const finance = newNode("transfer", 1460, 190, { queue: "Financeiro", message: "Obrigada! Um especialista do financeiro já vai falar com você. Protocolo {{protocolo}}." })
  const sales = newNode("ai_answer", 1180, 330, { instructions: "Tire dúvidas sobre planos, preços e funcionamento usando só o conhecimento da empresa. Quando o cliente quiser contratar ou pedir proposta, passe para um atendente.", max_turns: 6 })
  const salesHuman = newNode("transfer", 1460, 330, { queue: "Comercial", message: "Vou te passar para nosso time comercial. Protocolo {{protocolo}}." })
  const salesDone = newNode("end", 1460, 450, { message: "Fico à disposição! Protocolo {{protocolo}}." })
  const human = newNode("transfer", 1180, 470, { queue: "Suporte N1", message: "Já vou chamar um atendente para você. Protocolo {{protocolo}}." })
  const idle = newNode("end", 1180, 600, { message: "Como não tive resposta, encerrei este atendimento. É só mandar uma mensagem quando quiser." })
  wire(edges, start, hours); wire(edges, hours, hello, "open"); wire(edges, hours, closed, "closed"); wire(edges, closed, closedTransfer)
  wire(edges, hello, menu)
  wire(edges, menu, name, options[0].id); wire(edges, name, describe); wire(edges, describe, solved, "resolved"); wire(edges, describe, n2, "human")
  wire(edges, menu, document, options[1].id); wire(edges, document, finance)
  wire(edges, menu, sales, options[2].id); wire(edges, sales, salesHuman, "human"); wire(edges, sales, salesDone, "resolved")
  wire(edges, menu, human, options[3].id); wire(edges, menu, idle, "timeout")
  return { name: "Suporte N1 e N2", definition: { nodes: [start, hours, closed, closedTransfer, hello, menu, name, describe, solved, n2, document, finance, sales, salesHuman, salesDone, human, idle], edges } }
}

const clinic: Build = () => {
  const edges: FlowEdge[] = []
  const start = newNode("start", 40, 200)
  const hello = newNode("send", 320, 200, { text: "Olá, {{contato.primeiro_nome}}! Aqui é a assistente da clínica." })
  const options = [opt("Agendar consulta"), opt("Remarcar ou cancelar"), opt("Valores e convênios"), opt("Falar com a recepção")]
  const menu = newNode("menu", 600, 180, { text: "Como posso ajudar?", options, variable: "assunto", timeout_minutes: 60 })
  const name = newNode("collect", 900, 0, { question: "Qual o nome completo do paciente?", kind: "name", variable: "paciente" })
  const day = newNode("collect", 1180, 0, { question: "Para qual dia você prefere? (ex.: 15/12)", kind: "date", variable: "dia" })
  const period = newNode("menu", 1460, 0, { text: "Prefere de manhã ou à tarde?", options: [opt("Manhã"), opt("Tarde")], variable: "periodo" })
  const crm = newNode("crm", 1760, 0, { stage: "opportunity", note: "Agendar {{paciente}} em {{dia}} ({{periodo}})" })
  const book = newNode("transfer", 2040, 0, { queue: "Recepção", message: "Perfeito, {{paciente}}! A recepção vai confirmar o horário de {{dia}} ({{periodo}}) com você em instantes." })
  const resched = newNode("collect", 900, 200, { question: "Qual o nome do paciente e a data da consulta atual?", kind: "text", variable: "consulta_atual" })
  const reschedTransfer = newNode("transfer", 1180, 200, { queue: "Recepção", message: "Obrigada! A recepção vai te ajudar a remarcar." })
  const prices = newNode("ai_answer", 900, 360, { instructions: "Responda sobre valores, convênios aceitos, endereço e preparo de exames usando só o conhecimento da clínica. Nunca dê orientação médica; para isso, passe para a recepção.", max_turns: 6 })
  const pricesHuman = newNode("transfer", 1180, 340, { queue: "Recepção", message: "Vou te passar para a recepção." })
  const pricesDone = newNode("end", 1180, 470, { message: "Qualquer dúvida, é só chamar!" })
  const human = newNode("transfer", 900, 560, { queue: "Recepção", message: "Já chamo a recepção para você." })
  wire(edges, start, hello); wire(edges, hello, menu)
  wire(edges, menu, name, options[0].id); wire(edges, name, day); wire(edges, day, period); wire(edges, period, crm, optionList(period.config.options)[0].id); wire(edges, period, crm, optionList(period.config.options)[1].id); wire(edges, crm, book)
  wire(edges, menu, resched, options[1].id); wire(edges, resched, reschedTransfer)
  wire(edges, menu, prices, options[2].id); wire(edges, prices, pricesHuman, "human"); wire(edges, prices, pricesDone, "resolved")
  wire(edges, menu, human, options[3].id)
  return { name: "Clínica: agendamento", definition: { nodes: [start, hello, menu, name, day, period, crm, book, resched, reschedTransfer, prices, pricesHuman, pricesDone, human], edges } }
}

const generalAi: Build = () => {
  const edges: FlowEdge[] = []
  const start = newNode("start", 40, 160)
  const ai = newNode("ai_answer", 320, 140, { instructions: "Atenda com simpatia e objetividade. Responda só com o que está no conhecimento da empresa.", max_turns: 10, timeout_minutes: 120 })
  const done = newNode("end", 620, 40, { message: "Fico feliz em ajudar! Protocolo {{protocolo}}." })
  const human = newNode("transfer", 620, 180, { queue: "Atendimento", message: "Vou chamar alguém da equipe para continuar com você. Protocolo {{protocolo}}." })
  const idle = newNode("end", 620, 320, {})
  wire(edges, start, ai); wire(edges, ai, done, "resolved"); wire(edges, ai, human, "human"); wire(edges, ai, idle, "timeout")
  return { name: "Atendimento geral com IA", definition: { nodes: [start, ai, done, human, idle], edges } }
}

const triage: Build = () => {
  const edges: FlowEdge[] = []
  const start = newNode("start", 40, 200)
  const categories = [opt("Suporte técnico"), opt("Financeiro"), opt("Vendas")]
  const route = newNode("ai_route", 320, 180, { categories, source: "mensagem", instructions: "Boleto, nota fiscal, cobrança e pagamento são Financeiro. Preço, plano e proposta são Vendas." })
  const tech = newNode("transfer", 640, 40, { queue: "Suporte N1", message: "Vou te passar para o suporte. Protocolo {{protocolo}}." })
  const money = newNode("transfer", 640, 170, { queue: "Financeiro", message: "Vou te passar para o financeiro. Protocolo {{protocolo}}." })
  const sell = newNode("transfer", 640, 300, { queue: "Comercial", message: "Vou te passar para o comercial. Protocolo {{protocolo}}." })
  const other = newNode("menu", 640, 430, { text: "Para eu te direcionar certo, escolha o assunto:", options: [opt("Suporte técnico"), opt("Financeiro"), opt("Vendas")] })
  const otherHuman = newNode("transfer", 940, 430, { queue: "Suporte N1", message: "Já chamo um atendente." })
  const otherOptions = optionList(other.config.options)
  wire(edges, start, route); wire(edges, route, tech, categories[0].id); wire(edges, route, money, categories[1].id); wire(edges, route, sell, categories[2].id); wire(edges, route, other, "other")
  wire(edges, other, tech, otherOptions[0].id); wire(edges, other, money, otherOptions[1].id); wire(edges, other, sell, otherOptions[2].id); wire(edges, other, otherHuman, "invalid")
  return { name: "Triagem por assunto (IA)", definition: { nodes: [start, route, tech, money, sell, other, otherHuman], edges } }
}

/** `needs`: shown only to clients whose niche or Configurações turned that action on. */
export const templates: { id: string; title: string; description: string; build: Build; needs?: "schedule" | "order" | "ticket" }[] = [
  { id: "support", title: "Suporte N1 e N2", description: "Menu, coleta do nome, IA resolve o N1 e transfere para o N2 quando precisa. Fora do horário, registra e avisa.", build: supportN1N2 },
  { id: "clinic", title: "Clínica: agendamento", description: "Agendar, remarcar, valores e convênios. Coleta paciente, dia e período e passa para a recepção confirmar.", build: clinic, needs: "schedule" },
  { id: "general", title: "Atendimento geral com IA", description: "A IA atende com o conhecimento da empresa e chama a equipe quando não souber.", build: generalAi },
  { id: "triage", title: "Triagem por assunto (IA)", description: "Sem menu: a IA entende o assunto da primeira mensagem e manda para a fila certa.", build: triage },
]

export const emptyFlow: Build = () => ({ name: "Novo fluxo", definition: { nodes: [newNode("start", 60, 160)], edges: [] } })
