import type { PipelineEntry } from "@/lib/api/pipeline"
import type { SalesProfile } from "@/lib/api/sales"
import type { HunterJob, HunterResult } from "@/lib/api/hunter-client"
import type { InboxConversationDTO, InboxMessageDTO } from "@/lib/api/inbox-contract"
import type { ServerFlow } from "@/lib/attendance/api"
import { templates } from "@/lib/attendance/catalog"
import { addDays, todayIso, type AgencyClient, type ContentPlan, type Deliverable, type DeliverableKind, type DeliverableStatus, type PlanPost } from "@/lib/marketing"

/**
 * Demonstration data for the live tour. While the tour runs, every request to this site's /api/ is answered here:
 * nothing is read from or written to the person's account, and no message ever leaves.
 */

const now = Date.now()
const hoursAgo = (hours: number) => new Date(now - hours * 3_600_000).toISOString()

function entry(id: number, name: string, stage: PipelineEntry["stage"], extra: Partial<PipelineEntry> = {}, consumer: Partial<PipelineEntry["consumer"]> = {}): PipelineEntry {
  return {
    id: `demo-entry-${id}`, stage, next_action: null, version: 1, updated_at: hoursAgo(id * 3), ...extra,
    consumer: {
      id: `demo-lead-${id}`, display_name: name, instagram_username: null, phone: `(51) 9${8800 + id}-${String(4100 + id * 37).slice(0, 4)}`,
      source: "google_maps", address: "Porto Alegre, RS", research_query: "Dentistas sem site", website_status: "not_listed", ...consumer,
    },
  }
}

export const demoEntries: PipelineEntry[] = [
  entry(1, "Clínica Sorriso Vivo", "new", { qualification: { score: 88, temperature: "hot", reasons: ["Sem site", "Nota 4,9"], recommendation: "Ofereça um site com agendamento online." } },
    { whatsapp_url: "https://wa.me/5551988010001", rating: 4.9, address: "Rua Padre Chagas, 300 · Moinhos de Vento, Porto Alegre",
      fit: { score: 92, grade: "A", label: "Cliente ideal", reasons: [{ points: 30, text: "Sem site" }, { points: 25, text: "Nota 4,9: clientes satisfeitos" }], has_company_data: true } }),
  entry(2, "Odonto Centro POA", "new", {}, { rating: 4.6, address: "Av. Borges de Medeiros, 512 · Centro, Porto Alegre" }),
  entry(3, "Dra. Marina Lopes Odontologia", "opportunity", { next_action: "Retornar com proposta", qualification: { score: 81, temperature: "hot", reasons: ["Pediu valores"], recommendation: "Envie a proposta hoje." } },
    { notes: "Quer agenda online e aparecer no Google. Prefere contato pela manhã.", address: "Rua Mostardeiro, 780 · Moinhos de Vento, Porto Alegre" }),
  entry(4, "Instituto Dental Moinhos", "qualified", { next_action: "Enviar portfólio" }),
  entry(5, "Sorria Mais Zona Sul", "contacted", { next_action: "Fazer follow-up por WhatsApp" }),
  entry(6, "Clínica Bem Estar Bucal", "won", { next_action: "Pedir avaliação no Google" }),
  entry(7, "Dental Point Cidade Baixa", "new"),
  entry(8, "Odontologia Petrópolis", "new"),
]

const profile: SalesProfile = {
  business_name: "Studio Pixel", sender_name: "Ana, da Studio Pixel", offer: "Sites com agendamento online e Google para clínicas",
  tone: "próximo e objetivo", follow_up_hours: 48, contact_start: "09:00", contact_end: "18:00", updated_at: null,
  templates: { first_contact: "Olá, {nome}! Aqui é {remetente}. Posso te mostrar uma ideia rápida?", no_website: "Olá, {nome}! Aqui é {remetente}. Vi que vocês ainda não têm site. Posso te mostrar como ficaria?" },
}

const DRAFT = "Oi, equipe da Clínica Sorriso Vivo! Vi que vocês têm nota 4,9 nas avaliações, mas ainda sem site para o paciente agendar. "
  + "Aqui é a Ana, da Studio Pixel: fazemos sites com agenda online para clínicas. Posso te mostrar como ficaria o de vocês?"

const PROPOSAL = {
  title: "Site com agenda online", lead: "Dra. Marina Lopes Odontologia", company: "Studio Pixel", sender: "Ana, da Studio Pixel",
  intro: "Dra. Marina, como conversamos, preparei uma proposta para seus pacientes encontrarem a clínica no Google e agendarem sozinhos, a qualquer hora.",
  items: [
    { name: "Site profissional com agenda online", description: "Pronto em 10 dias, com a sua identidade.", price: "R$ 1.800" },
    { name: "Perfil no Google otimizado", description: "Fotos, horários e avaliações em ordem.", price: "R$ 450" },
    { name: "Suporte e hospedagem", description: "12 meses inclusos.", price: "R$ 600" },
  ],
  conditions: "Pix ou cartão em até 6x sem juros.", closing: "Podemos começar na segunda-feira?",
}

// Dentists around Porto Alegre: [name, lat, lng, temperature, score, rating]
const PLACES: [string, number, number, "hot" | "warm" | "cold", number, number][] = [
  ["Clínica Sorriso Vivo", -30.0262, -51.2022, "hot", 92, 4.9], ["Odonto Centro POA", -30.0318, -51.2290, "hot", 86, 4.6],
  ["Instituto Dental Moinhos", -30.0249, -51.2006, "warm", 74, 4.7], ["Sorria Mais Zona Sul", -30.1112, -51.2231, "warm", 70, 4.4],
  ["Dental Point Cidade Baixa", -30.0425, -51.2213, "hot", 84, 4.8], ["Odontologia Petrópolis", -30.0436, -51.1880, "warm", 68, 4.5],
  ["Clínica Dente de Leite", -30.0577, -51.1755, "cold", 55, 4.2], ["Implantes Menino Deus", -30.0560, -51.2236, "hot", 81, 4.9],
  ["Ortodontia Bela Vista", -30.0365, -51.1957, "warm", 66, 4.6], ["Dra. Paula Reis", -30.0181, -51.2117, "cold", 52, 4.3],
  ["Sorriso Total Tristeza", -30.1052, -51.2541, "warm", 63, 4.5], ["OdontoVida Partenon", -30.0617, -51.1690, "cold", 49, 4.1],
]

function hunterResults(): HunterResult[] {
  return PLACES.map(([name, lat, lng, temperature, score, rating], index) => ({
    id: `demo-result-${index}`, source: "google_maps", title: name, summary: null,
    url: `https://www.google.com/maps/place/${encodeURIComponent(name)}/@${lat},${lng},17z`,
    public_data: {
      lead_tier: index % 4 === 3 ? "probable" : "confirmed", lead_score: score, temperature, display_name: name, detail_inspected: true,
      website_status: "not_listed", phone: `(51) 9${8800 + index}-${4100 + index * 13}`, phone_kind: "celular",
      whatsapp_url: `https://wa.me/55519880${String(1000 + index).padStart(4, "0")}`, address: "Porto Alegre, RS", rating, user_rating_count: 40 + index * 17,
      match_reasons: ["Sem site informado", rating >= 4.8 ? "Nota alta nas avaliações" : "WhatsApp público"], crm_status: "created",
    },
  }))
}

function job(status: HunterJob["status"], query: string, location: string): HunterJob {
  const done = status === "completed"
  return {
    id: "demo-search", market: "b2b", query, location, sources: ["google_maps", "web"], result_limit: 30, status, research_mode: "broad", objective: "",
    website_filter: "without_website", contact_filter: "any", results: done ? hunterResults() : [],
    ...(done ? { validation: { checked: 31, accepted: 12, excluded: 19, unknown: 0, source_failures: 0, confirmed: 9, probable: 3 }, sync_summary: { created: 12, existing: 0, skipped: 0 } } : {}),
  }
}


// ---- KIARA WhatsApp: a dental clinic's official number, with Kiara answering. ----

const clock = (iso: string) => new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" }).format(new Date(iso))
const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString()
function message(id: string, from: InboxMessageDTO["from"], text: string, minutes: number): InboxMessageDTO {
  const at = minutesAgo(minutes)
  return { id, from, text, at, time: clock(at), status: from === "operator" ? "confirmed" : undefined }
}
function conversation(id: string, name: string, phone: string, temperature: string, score: number, messages: InboxMessageDTO[], extra: Partial<InboxConversationDTO> = {}): InboxConversationDTO {
  const last = messages.at(-1)!
  return {
    id, consumerId: `demo-wa-${id}`, channel: "whatsapp", name, handle: phone, excerpt: last.text, time: last.time, lastAt: last.at,
    unread: 0, status: "open", score, temperature, messages, intent: "Agendar atendimento", confidence: "92% de confiança", owner: "Kiara",
    qualifiedAt: last.time, facts: [], gaps: [], nextAction: "", suggestedDraft: "", automationEnabled: true, handoff: false, savedDraft: null, ...extra,
  }
}
function freshInbox(): InboxConversationDTO[] {
  return [
    conversation("carla", "Carla Mendes", "+55 51 99812-4410", "hot", 91, [
      message("c1", "lead", "Oi! Quanto custa o clareamento?", 46),
      message("c2", "operator", "Oi, Carla! O clareamento a laser sai por R$ 890, em até 6x sem juros, com avaliação gratuita antes. Quer que eu veja um horário para você esta semana?", 46),
      message("c3", "lead", "Quero sim! Pode ser amanhã de manhã?", 3),
    ], { unread: 1, intent: "Agendar clareamento", facts: ["Perguntou o valor e aceitou na hora", "Quer horário amanhã de manhã", "Respondeu em menos de 1 minuto"], nextAction: "Confirmar o horário de amanhã às 10h." }),
    conversation("rafael", "Rafael Souza", "+55 51 98440-1872", "warm", 68, [
      message("r1", "lead", "Vocês atendem convênio?", 95),
      message("r2", "operator", "Atendemos Unimed Odonto e Odontoprev, Rafael. Qual é o seu?", 95),
    ], { facts: ["Perguntou sobre convênio"], nextAction: "Aguardar a resposta sobre o convênio." }),
    conversation("juliana", "Juliana Prado", "+55 51 99107-3358", "hot", 84, [
      message("j1", "lead", "Quebrei um dente agora, consigo atendimento hoje?", 180),
      message("j2", "operator", "Sinto muito, Juliana! Já chamei a recepção para encaixar você hoje.", 179),
    ], { automationEnabled: false, handoff: true, facts: ["Urgência: dente quebrado"], nextAction: "Recepção encaixar hoje." }),
    conversation("pedro", "Pedro Lima", "+55 51 99655-2093", "cold", 35, [
      message("p1", "lead", "Vocês abrem sábado?", 1440),
      message("p2", "operator", "Abrimos, Pedro! Sábado das 8h às 12h.", 1440),
    ], { facts: ["Perguntou o horário"], nextAction: "Nenhuma ação agora." }),
    conversation("marina", "Marina Costa", "+55 51 98213-6620", "warm", 62, [
      message("m1", "lead", "Queria remarcar minha limpeza de quinta", 2900),
      message("m2", "operator", "Claro, Marina! Remarquei para segunda às 15h. Até lá!", 2899),
    ], { facts: ["Remarcou a limpeza"], nextAction: "Lembrar na véspera." }),
  ]
}

let inbox = freshInbox()
const inboxListeners = new Set<() => void>()
const changed = () => inboxListeners.forEach((listener) => listener())
export const demoInbox = {
  get: () => inbox,
  subscribe(listener: () => void) { inboxListeners.add(listener); return () => { inboxListeners.delete(listener) } },
  reset() { inbox = freshInbox(); changed() },
}
function updateConversation(id: string, change: (item: InboxConversationDTO) => InboxConversationDTO) {
  inbox = inbox.map((item) => item.id === id ? change(item) : item); changed()
}

const clinic = templates.find((item) => item.id === "clinic")!.build()
const flows: ServerFlow[] = [
  { id: "demo-flow-clinic", name: "Agendamento da clínica", enabled: false, version: 3, updated_at: minutesAgo(60 * 26), definition: clinic.definition, blocks: clinic.definition.nodes.length },
  { id: "demo-flow-urgency", name: "Urgência fora do horário", enabled: true, version: 5, updated_at: minutesAgo(60 * 72), definition: { nodes: [], edges: [] }, blocks: 6 },
]
const firstOf = (type: string) => clinic.definition.nodes.find((node) => node.type === type)

// ---- KIARA Marketing: the same clinic's own Instagram and Facebook, planned and posted by Kiara. ----

const isoDay = (offset: number) => addDays(todayIso(), offset)
function post(id: string, title: string, offset: number, status: DeliverableStatus, extra: Partial<Deliverable> = {}): Deliverable {
  return {
    id, client_id: "demo-brand", title, kind: "post", channel: "Instagram", due_date: isoDay(offset), status, owner: "", notes: "", preview_url: "",
    caption: "", media: [], publish_at: null, publish_targets: ["instagram", "facebook"], publish_status: "none", publish_error: "",
    published_links: {}, published_at: null, ...extra,
  }
}
function freshMarketing(): { brand: AgencyClient; posts: Deliverable[] } {
  return {
    brand: {
      id: "demo-brand", name: "Clínica Sorriso Vivo", segment: "Odontologia", contact_name: "", contact_phone: "", contact_email: "", monthly_fee_cents: 0,
      status: "active", services: [], renewal_date: null, goals: "Lotar a agenda de clareamento e implantes", notes: "Próximo e acolhedor; mostrar a equipe",
      approval_token: null, fb_page_id: "demo-page", fb_page_name: "Clínica Sorriso Vivo", ig_user_id: "demo-ig", ig_username: "clinicasorrisovivo",
      google_ads_customer_id: "", google_ads_name: "", require_approval: false, autopilot: { enabled: false }, plan: {},
    },
    posts: [
      post("mk-1", "Antes e depois: clareamento", -6, "published", { kind: "post", publish_status: "published", published_at: hoursAgo(144) }),
      post("mk-2", "Conheça a Dra. Paula", -3, "published", { kind: "reels", publish_status: "published", published_at: hoursAgo(72) }),
      post("mk-3", "Clareamento: tire suas dúvidas", 0, "approved", { publish_status: "scheduled", publish_at: `${isoDay(0)}T21:00:00.000Z`,
        caption: "Clareamento dói? Mancha o dente? Quanto tempo dura? ✨ Respondemos as dúvidas mais comuns. Quer saber se é para você? Agende sua avaliação pelo WhatsApp!" }),
      post("mk-4", "Dica: fio dental todo dia", 1, "approved", { publish_status: "scheduled", publish_at: `${isoDay(1)}T21:00:00.000Z` }),
      post("mk-5", "Reels: um dia na clínica", 3, "review", { kind: "reels" }),
    ],
  }
}
let marketing = freshMarketing()

const PLAN_IDEAS: [string, DeliverableKind, string, string][] = [
  ["3 sinais de que é hora de ir ao dentista", "post", "Dor ao mastigar, sangramento na gengiva, sensibilidade no gelado… seu sorriso está pedindo atenção? 🦷 Agende sua avaliação pelo WhatsApp.", "Carrossel educativo com 3 sinais e convite para avaliação."],
  ["Bastidores: a equipe que cuida de você", "reels", "Quem está por trás de cada sorriso que sai daqui 💜 Conheça nossa equipe!", "Reels curto mostrando a recepção, a Dra. Paula e o consultório."],
  ["Implante: perguntas que todo mundo faz", "post", "Dói? Demora? Quanto custa? Respondemos as dúvidas mais comuns sobre implante. Salve para ver depois!", "Perguntas e respostas sobre implantes."],
  ["Depoimento: o sorriso da Carla", "post", "“Saí daqui sorrindo de verdade.” Obrigada pela confiança, Carla! 🥰", "Depoimento de paciente (com autorização)."],
  ["Natal: horários de fim de ano", "stories", "Nossos horários de Natal e Ano-Novo 🎄 Garanta seu horário antes das festas!", "Stories com os horários especiais."],
  ["Sorriso pronto para as festas", "reels", "Ainda dá tempo! Clareamento e limpeza para chegar em 2027 sorrindo. Agende pelo WhatsApp.", "Reels com antes e depois e chamada para o WhatsApp."],
  ["Mito ou verdade: escovar forte limpa mais?", "post", "Mito! Escovar com força machuca a gengiva. O segredo é a técnica 😉", "Post de mito ou verdade."],
  ["Feliz 2027 da família Sorriso Vivo", "post", "Que 2027 venha com muitos motivos para sorrir! Obrigada por estar com a gente. 💜", "Post de Ano-Novo com a equipe."],
]
function contentPlan(month: string): ContentPlan {
  const today = todayIso()
  const days = [3, 5, 9, 12, 15, 18, 22, 26, 29, 30].map((day) => `${month}-${String(day).padStart(2, "0")}`).filter((day) => day > today)
  const posts = days.slice(0, PLAN_IDEAS.length).map((due_date, index) => {
    const [title, kind, caption, idea] = PLAN_IDEAS[index]
    return { due_date, title, kind, channel: kind === "stories" ? "Instagram Stories" : "Instagram", caption, idea }
  })
  const commemorations = month.endsWith("-12") ? [{ date: `${month}-25`, name: "Natal" }, { date: `${month}-31`, name: "Réveillon" }] : []
  return { month, posts, commemorations }
}

const insights = {
  connected: true, followers: 2840, followers_gained_30d: 126, reach_60d: 18350, interactions_60d: 1912, measured_at: hoursAgo(5),
  lessons: ["Reels com a equipe alcançam 3x mais pessoas.", "Antes e depois gera mais conversas no WhatsApp.", "Posts às 18h têm o melhor alcance."],
  posts: [
    { id: "i1", title: "Antes e depois: clareamento", kind: "post", published_at: hoursAgo(144), reach: 6420, views: 0, likes: 512, comments: 48, saves: 93, shares: 31, interactions: 684, engagement: 10.6, ig_media_id: "" },
    { id: "i2", title: "Conheça a Dra. Paula", kind: "reels", published_at: hoursAgo(72), reach: 8110, views: 0, likes: 430, comments: 22, saves: 18, shares: 40, interactions: 510, engagement: 6.3, ig_media_id: "" },
    { id: "i3", title: "Dica: escova certa", kind: "post", published_at: hoursAgo(300), reach: 2210, views: 0, likes: 140, comments: 9, saves: 61, shares: 12, interactions: 222, engagement: 10, ig_media_id: "" },
  ],
}
const captionFor = (title: string) => /fio dental/i.test(title)
  ? "Você usa fio dental todo dia? 🦷 A escova não alcança entre os dentes, e é ali que começam as cáries e a inflamação na gengiva. Dois minutos por dia fazem toda a diferença. Dúvidas? Chame a gente no WhatsApp! 💜"
  : "Sorriso mais branco para as festas? ✨ Na avaliação, a dentista mostra o melhor caminho para você. Chame no WhatsApp e garanta seu horário!"

function marketingAnswer(path: string, method: string, body: Record<string, unknown>): Json | null {
  if (path === "/api/marketing" && method === "GET") {
    const { brand, posts } = marketing
    return { clients: [brand], deliverables: posts, feedback: [], summary: {
      active_clients: 1, monthly_revenue_cents: 0, average_fee_cents: 0, at_risk_clients: 0, renewals_next_30_days: 0, open_deliverables: posts.length,
      late_deliverables: 0, due_this_week: 3, waiting_approval: 0, late_by_client: {} } }
  }
  if (path.endsWith("/insights") || path.endsWith("/insights/sync")) return insights
  if (path === "/api/marketing/tiktok") return { connected: false, available: false }
  if (path === "/api/marketing/push") return { enabled: false }
  if (path === "/api/marketing/caption") return { caption: captionFor(String(body.title ?? "")) }
  if (path.endsWith("/autopilot") && method === "PUT") {
    marketing = { ...marketing, brand: { ...marketing.brand, autopilot: { ...marketing.brand.autopilot, ...body } } }
    return { client: marketing.brand }
  }
  if (path.endsWith("/content-plan/accept")) {
    const chosen = (body.posts as PlanPost[] | undefined) ?? []
    const added = chosen.map((item, index) => post(`mk-plan-${index}`, item.title, 0, "production", {
      due_date: item.due_date, kind: item.kind, caption: item.caption, notes: item.idea, publish_status: "scheduled", publish_at: `${item.due_date}T21:00:00.000Z` }))
    marketing = { ...marketing, posts: [...marketing.posts, ...added] }
    return { ok: true }
  }
  if (path.startsWith("/api/marketing/deliverables/") && method === "PUT") {
    const id = path.split("/").pop()
    marketing = { ...marketing, posts: marketing.posts.map((item) => item.id === id ? { ...item, ...(body as Partial<Deliverable>) } : item) }
    return { ok: true }
  }
  return null
}

// ---- Configurações: the clinic teaching Kiara about itself. ----

const clinicProfile: SalesProfile = {
  business_name: "Clínica Sorriso Vivo", sender_name: "Ana, da recepção", offer: "Odontologia completa: avaliação, limpeza, clareamento e implantes",
  tone: "próximo e acolhedor", follow_up_hours: 48, contact_start: "08:00", contact_end: "19:00", updated_at: null, templates: {},
  segment: "clinica", owner_whatsapp: "51999990000", daily_summary: true, daily_summary_hour: 8, answer_anytime: true,
}
const PRESETS = [
  ["agencia", "Agência de marketing / sites", "Criação de sites, Google Meu Negócio e anúncios para negócios locais."],
  ["contabilidade", "Contabilidade", "Contabilidade para pequenas empresas e MEI."],
  ["imobiliaria", "Imobiliária / corretor", "Venda e locação de imóveis com avaliação gratuita."],
  ["clinica", "Clínica / saúde", "Atendimento de saúde com agendamento rápido e convênios."],
  ["oficina", "Oficina / autopeças", "Manutenção e revisão de veículos com orçamento rápido."],
  ["software", "Software / SaaS", "Sistema que organiza a operação e as vendas da empresa."],
].map(([id, label, offer]) => ({ id, label, offer, searches: [] }))
const NICHES = [
  { id: "odontologia", label: "Odontologia", goal: "schedule", payment_label: "Convênios e formas de pagamento",
    discover: ["Qual tratamento procura ou o que está incomodando", "Se tem dor ou é urgente", "Convênio ou particular", "Melhor dia e horário"],
    handoff: "Dor forte ou urgência, orçamento de tratamento completo, reclamação ou dúvida clínica.",
    care: "Siga o código de ética odontológico: não anuncie promoções nem descontos e não dê diagnóstico pelo WhatsApp; o caminho é a avaliação com o dentista.",
    examples: [["Avaliação", "R$ 100"], ["Limpeza", "R$ 180"], ["Clareamento", "a partir de R$ 900"]] },
  { id: "estetica", label: "Estética e beleza", goal: "schedule", payment_label: "Formas de pagamento e pacotes", discover: [], handoff: "", care: "Não prometa resultados garantidos.", examples: [["Limpeza de pele", "R$ 150"]] },
  { id: "clinica", label: "Clínica e saúde", goal: "schedule", payment_label: "Convênios e formas de pagamento", discover: [], handoff: "", care: "Não dê diagnóstico pelo WhatsApp.", examples: [["Consulta", "R$ 250"]] },
  { id: "imobiliaria", label: "Imobiliária e corretores", goal: "visit", payment_label: "Financiamento e condições", discover: [], handoff: "", care: "", examples: [["Visita", "sem custo"]] },
  { id: "academia", label: "Academia e estúdio", goal: "schedule", payment_label: "Planos e formas de pagamento", discover: [], handoff: "", care: "", examples: [["Aula experimental", "grátis"]] },
  { id: "loja", label: "Loja e varejo", goal: "sale", payment_label: "Pagamento, entrega e trocas", discover: [], handoff: "", care: "", examples: [["Produto", "R$ 99"]] },
]
type Knowledge = { id: string; title: string; kind: "text"; source_url: null; enabled: boolean; size: number; preview: string; updated_at: string }
const knowledgeItem = (id: string, title: string, preview: string): Knowledge => ({ id, title, kind: "text", source_url: null, enabled: true, size: preview.length, preview, updated_at: hoursAgo(30) })
const freshKnowledge = () => [knowledgeItem("kn-1", "Horários e endereço", "Seg. a sex., 8h às 19h; sáb., 8h às 12h. Rua Padre Chagas, 300, Moinhos de Vento.")]
let knowledge = freshKnowledge()
const MEMORY = [
  ["Prefere que a Kiara confirme as consultas na véspera", "manual"], ["Clareamento é o serviço mais procurado", "learned"], ["Pacientes perguntam muito sobre convênio Unimed Odonto", "chat"],
].map(([fact, source], index) => ({ id: `mem-${index}`, fact, source, updated_at: hoursAgo(20 + index * 30) }))

function settingsAnswer(path: string, method: string, body: Record<string, unknown>): Json | null {
  if (path === "/api/growth/sales/presets") return { items: PRESETS }
  if (path.startsWith("/api/growth/sales/presets/")) { clinicProfile.segment = path.split("/").pop(); return { searches: [] } }
  if (path === "/api/growth/knowledge" && method === "GET") return { items: knowledge, total_characters: 2400, limit_characters: 400_000 }
  if (path === "/api/growth/knowledge" && method === "POST") {
    knowledge = [knowledgeItem(`kn-${Date.now()}`, String(body.title || "Sem título"), String(body.content ?? body.url ?? "")), ...knowledge]
    return { ok: true }
  }
  if (path === "/api/growth/memory") return { items: MEMORY, limit: 60 }
  if (path === "/api/sales/service") return method === "PUT" ? { setup: body } : { setup: { hours: "", services: [] }, niches: NICHES, goals: [] }
  return null
}

let activeTour = "leads"
/** Tour state that changes while it plays (sent messages, accepted posts): back to the start on every run. */
export function resetDemo(tour = activeTour) { activeTour = tour; inbox = freshInbox(); changed(); marketing = freshMarketing(); knowledge = freshKnowledge() }

type Json = Record<string, unknown> | unknown[]

/** Gates the tour opens at the right moment (e.g. the search finishes when Kiara says "Encontrei!"). */
export class DemoGates {
  private waiters = new Map<string, () => void>()
  private open = new Set<string>()
  wait(name: string, timeout = 30_000): Promise<void> {
    if (this.open.has(name)) return Promise.resolve()
    return new Promise((resolve) => { this.waiters.set(name, resolve); setTimeout(resolve, timeout) })
  }
  release(name: string) { this.open.add(name); this.waiters.get(name)?.(); this.waiters.delete(name) }
  reset() { this.open.clear() }
}

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

async function answer(path: string, method: string, body: Record<string, unknown>, gates: DemoGates): Promise<[number, Json]> {
  if (path === "/api/hunter/searches" && method === "GET") return [200, { items: [] }]
  if (path === "/api/hunter/searches" && method === "POST") return [200, job("pending_confirmation", String(body.query ?? ""), String(body.location ?? ""))]
  if (/^\/api\/hunter\/searches\/[^/]+\/confirm$/.test(path)) return [200, job("running", "Dentistas sem site", "Porto Alegre")]
  if (/^\/api\/hunter\/searches\/[^/]+(\/process)?$/.test(path)) { await gates.wait("hunter"); return [200, job("completed", "Dentistas sem site", "Porto Alegre")] }
  if (path === "/api/pipeline" && method === "GET") return [200, { items: demoEntries }]
  if (path === "/api/sales/profile") return [200, activeTour === "settings" ? clinicProfile : profile]
  const settingsReply = settingsAnswer(path, method, body)
  if (settingsReply) { if (method !== "GET") await pause(900); return [200, settingsReply] }
  if (path === "/api/growth/sales/draft") { await pause(1600); return [200, { message: DRAFT, kind: "first_contact" }] }
  if (path === "/api/growth/sales/proposal") { await pause(1400); return [200, PROPOSAL] }
  if (path === "/api/automation/flows" && method === "GET") return [200, { items: [] }]
  const flow = path.match(/^\/api\/automation\/flows\/([^/]+)$/)
  if (flow && method === "PUT") return [200, { id: decodeURIComponent(flow[1]), name: body.name, ...(body.definition as object), enabled: body.enabled, next_run_at: null, version: 1, updatedAt: now }]
  if (path === "/api/approvals") return [200, { items: [] }]
  const thread = path.match(/^\/api\/inbox\/([^/]+)\/(read|automation|messages)$/)
  if (thread) {
    const [, id, kind] = thread
    if (kind === "read") updateConversation(id, (item) => ({ ...item, unread: 0 }))
    if (kind === "automation") updateConversation(id, (item) => ({ ...item, automationEnabled: Boolean(body.enabled) }))
    if (kind === "messages") {
      await pause(700)
      const sent = message(`sent-${Date.now()}`, "operator", String(body.text ?? ""), 0)
      updateConversation(id, (item) => ({ ...item, messages: [...item.messages, sent], excerpt: sent.text, time: sent.time, lastAt: sent.at }))
      return [200, { status: "sent" }]
    }
    return [200, { ok: true }]
  }
  if (path === "/api/whatsapp-official/status") return [200, { connected: false, platform_ready: false, app_id: "", config_id: "", graph_version: "" }]
  if (path === "/api/service-requests/enabled") return [200, { enabled: ["schedule"] }]
  if (path === "/api/attendance/flows" && method === "GET") return [200, { items: flows }]
  const flowPath = path.match(/^\/api\/attendance\/flows\/([^/]+)$/)
  if (flowPath) {
    const flow = flows.find((item) => item.id === flowPath[1]) ?? flows[0]
    return [200, method === "PUT" ? { ...flow, enabled: Boolean(body.enabled) } : flow]
  }
  if (path === "/api/attendance/settings") return [200, { queues: [{ id: "recepcao", name: "Recepção", description: "Agenda e confirmações" }], hours: { days: [1, 2, 3, 4, 5, 6], start: "08:00", end: "19:00" } }]
  if (path === "/api/attendance/overview") return [200, { counts: { waiting: 4, handoff: 1, done: 23 }, queues: { Recepção: 1 }, items: [] }]
  if (path === "/api/attendance/simulate") {
    await pause(900)
    const text = String(body.text ?? "").toLowerCase()
    const menu = firstOf("menu"), ask = clinic.definition.nodes.find((node) => node.type === "collect")
    if (text.includes("agendar")) return [200, { state: { status: "waiting", node: ask?.id }, effects: [{ type: "send", text: "Qual o nome completo do paciente?" }] }]
    return [200, { state: { status: "waiting", node: menu?.id, timeout_at: null }, effects: [
      { type: "send", text: "Olá! Aqui é a assistente da clínica." },
      { type: "send", text: "Como posso ajudar?", menu: { body: "Como posso ajudar?", options: ["Agendar consulta", "Remarcar ou cancelar", "Valores e convênios", "Falar com a recepção"] } },
    ] }]
  }
  if (path.endsWith("/content-plan") && method === "POST") { await pause(2600); return [200, contentPlan(String(body.month ?? todayIso().slice(0, 7)))] }
  if (path === "/api/marketing/caption") await pause(1200)
  const marketingReply = path.startsWith("/api/marketing") ? marketingAnswer(path, method, body) : null
  if (marketingReply) return [200, marketingReply]
  // Anything else: an empty, successful answer. Writes never reach the server during the tour.
  return [200, method === "GET" ? { items: [] } : { ok: true }]
}

/** Routes this tab's /api/ calls to the demonstration while the tour is open; returns the function that undoes it. */
export function installDemoApi(gates: DemoGates, tour: string): () => void {
  resetDemo(tour)
  const real = window.fetch
  const demo: typeof window.fetch = async (input, init) => {
    const raw = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
    const url = new URL(raw, window.location.origin)
    if (url.origin !== window.location.origin || !url.pathname.startsWith("/api/")) return real(input, init)
    const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase()
    let body: Record<string, unknown> = {}
    try { body = typeof init?.body === "string" ? JSON.parse(init.body) : {} } catch { /* not JSON */ }
    const [status, payload] = await answer(url.pathname, method, body, gates)
    return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } })
  }
  window.fetch = demo
  return () => { if (window.fetch === demo) window.fetch = real }
}
