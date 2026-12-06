/** KIARA Marketing (agencies): shapes and labels shared by the module's screens. Backend: kiara_api/marketing.py. */
export type ClientStatus = "onboarding" | "active" | "at_risk" | "paused" | "churned"
export type DeliverableKind = "post" | "reels" | "stories" | "campaign" | "ads" | "blog" | "email" | "report" | "other"
export type DeliverableStatus = "todo" | "production" | "review" | "approved" | "published"

export type AgencyClient = {
  id: string; name: string; segment: string; contact_name: string; contact_phone: string; contact_email: string
  monthly_fee_cents: number; status: ClientStatus; services: string[]; renewal_date: string | null; goals: string; notes: string
  /** Secret of the client's approval link; null when the agency has not created one. */
  approval_token: string | null
}
export type Deliverable = {
  id: string; client_id: string; title: string; kind: DeliverableKind; channel: string; due_date: string | null
  status: DeliverableStatus; owner: string; notes: string
  /** What the client reviews: a link to the art (Canva, Drive, image) and the text to publish. */
  preview_url: string; caption: string
}
export type Feedback = { id: string; deliverable_id: string; decision: "approved" | "changes"; comment: string; author: string; created_at: string }
export type MarketingSummary = {
  active_clients: number; monthly_revenue_cents: number; average_fee_cents: number; at_risk_clients: number
  renewals_next_30_days: number; open_deliverables: number; late_deliverables: number; due_this_week: number
  waiting_approval: number; late_by_client: Record<string, number>
}
export type PlanPost = { due_date: string; title: string; kind: DeliverableKind; channel: string; caption: string; idea: string }
export type ContentPlan = { month: string; posts: PlanPost[]; commemorations: { date: string; name: string }[] }
export type MarketingData = { clients: AgencyClient[]; deliverables: Deliverable[]; feedback: Feedback[]; summary: MarketingSummary }

export const CLIENT_STATUS: Record<ClientStatus, { label: string; tone: string }> = {
  onboarding: { label: "Implantação", tone: "border-sky-400/30 bg-sky-400/10 text-sky-300" },
  active: { label: "Ativo", tone: "border-emerald-400/30 bg-emerald-400/10 text-emerald-300" },
  at_risk: { label: "Em risco", tone: "border-red-400/30 bg-red-400/10 text-red-300" },
  paused: { label: "Pausado", tone: "border-amber-400/30 bg-amber-400/10 text-amber-300" },
  churned: { label: "Encerrado", tone: "border-white/15 bg-white/5 text-muted-foreground" },
}

export const DELIVERABLE_STATUS: Record<DeliverableStatus, string> = {
  todo: "A fazer", production: "Produção", review: "Aprovação do cliente", approved: "Aprovado", published: "Publicado",
}

export const DELIVERABLE_KIND: Record<DeliverableKind, string> = {
  post: "Post", reels: "Reels / vídeo", stories: "Stories", campaign: "Campanha", ads: "Anúncios",
  blog: "Blog / SEO", email: "E-mail marketing", report: "Relatório", other: "Outro",
}

export const CHANNELS = ["Instagram", "Facebook", "TikTok", "LinkedIn", "YouTube", "Google", "Site", "E-mail", "WhatsApp"]

export const SERVICE_SUGGESTIONS = ["Social media", "Tráfego pago", "Design", "Vídeo", "SEO", "Site", "E-mail marketing", "Branding", "Consultoria"]

const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" })
export function formatMoney(cents: number): string { return money.format((cents || 0) / 100) }

/** "1.500", "1500,50" or "R$ 1.500,00" → cents; null when it is not a number. */
export function parseMoney(text: string): number | null {
  const clean = text.replace(/[^\d,.-]/g, "").trim()
  if (!text.trim()) return 0
  if (!clean) return null
  const normalized = clean.includes(",") ? clean.replace(/\./g, "").replace(",", ".") : clean.replace(/\.(?=\d{3}(\D|$))/g, "")
  const value = Number(normalized)
  return Number.isFinite(value) && value >= 0 ? Math.round(value * 100) : null
}

/** Today as YYYY-MM-DD in the browser's time zone. */
export function todayIso(now = new Date()): string {
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000)
  return local.toISOString().slice(0, 10)
}

export function addDays(iso: string, days: number): string {
  const date = new Date(`${iso}T12:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

export function formatDate(iso: string | null): string {
  if (!iso) return "Sem data"
  const [year, month, day] = iso.split("-")
  return `${day}/${month}/${year}`
}

export function isLate(item: Pick<Deliverable, "due_date" | "status">, today: string): boolean {
  return Boolean(item.due_date) && item.due_date! < today && item.status !== "approved" && item.status !== "published"
}

/** A direct picture link (shown inline on the approval page); Canva, Drive and the like open in a new tab. */
export function isImageUrl(url: string): boolean {
  return /^https:\/\/\S+\.(png|jpe?g|webp|gif|avif)(\?\S*)?$/i.test(url)
}

export function approvalUrl(origin: string, token: string): string {
  return `${origin.replace(/\/$/, "")}/aprovar/${token}`
}

/** wa.me link with the message; Brazilian numbers without the country code get 55. Null when there is no number. */
export function whatsappLink(phone: string, text: string): string | null {
  let digits = phone.replace(/\D/g, "")
  if (!digits) return null
  if (digits.length === 10 || digits.length === 11) digits = `55${digits}`
  return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`
}

const MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
export function monthLabel(month: string): string {
  const [year, number] = month.split("-").map(Number)
  return `${MONTHS[number - 1]} de ${year}`
}

export function shiftMonth(month: string, delta: number): string {
  const [year, number] = month.split("-").map(Number)
  const index = year * 12 + (number - 1) + delta
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`
}

/** The weeks of a month for a calendar grid, Monday first; days outside the month are null. */
export function monthGrid(month: string): (string | null)[][] {
  const [year, number] = month.split("-").map(Number)
  const days = new Date(Date.UTC(year, number, 0)).getUTCDate()
  const offset = (new Date(Date.UTC(year, number - 1, 1)).getUTCDay() + 6) % 7
  const cells: (string | null)[] = [...Array(offset).fill(null), ...Array.from({ length: days }, (_, index) => `${month}-${String(index + 1).padStart(2, "0")}`)]
  while (cells.length % 7) cells.push(null)
  return Array.from({ length: cells.length / 7 }, (_, week) => cells.slice(week * 7, week * 7 + 7))
}

export type ReportResults = { reach: string; followers: string; engagement: string; leads: string; ad_spend: string; sales: string; other: string }
export const EMPTY_RESULTS: ReportResults = { reach: "", followers: "", engagement: "", leads: "", ad_spend: "", sales: "", other: "" }
export const RESULT_FIELDS: { key: Exclude<keyof ReportResults, "other">; label: string; placeholder: string }[] = [
  { key: "reach", label: "Alcance", placeholder: "12.400" }, { key: "followers", label: "Novos seguidores", placeholder: "+180" },
  { key: "engagement", label: "Engajamento", placeholder: "4,2%" }, { key: "leads", label: "Leads / mensagens", placeholder: "37" },
  { key: "ad_spend", label: "Investimento em anúncios", placeholder: "R$ 1.500" }, { key: "sales", label: "Vendas atribuídas", placeholder: "R$ 8.900" },
]
export type ReportMetrics = {
  planned: number; done: number; published: number; pending: number; late: number; completion_rate: number | null
  by_kind: Record<string, number>; by_channel: Record<string, number>; approvals: number; changes_requested: number
  first_time_approval_rate: number | null
  delivered: { title: string; kind: DeliverableKind; channel: string; date: string; status: DeliverableStatus }[]
  late_items: { title: string; date: string }[]
  next_month: { count: number; items: { title: string; kind: DeliverableKind; date: string }[] }
}
export type ReportSummary = { id: string; client_id: string; month: string; status: "draft" | "published"; updated_at: string }
export type Report = ReportSummary & {
  metrics: ReportMetrics; results: Partial<ReportResults>; summary: string; highlights: string; next_steps: string
  published_at: string | null; client_name?: string; agency?: string
}

/** The month to report on by default: the previous one (the current one only from the 25th). */
export function defaultReportMonth(today: string): string {
  return Number(today.slice(8)) >= 25 ? today.slice(0, 7) : shiftMonth(today.slice(0, 7), -1)
}
