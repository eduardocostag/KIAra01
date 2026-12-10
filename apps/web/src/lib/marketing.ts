/** KIARA Marketing (the company's own marketing): shapes and labels shared by the module's screens. Backend: kiara_api/marketing.py. */
export type ClientStatus = "onboarding" | "active" | "at_risk" | "paused" | "churned"
export type DeliverableKind = "post" | "reels" | "stories" | "campaign" | "ads" | "blog" | "email" | "report" | "other"
export type DeliverableStatus = "todo" | "production" | "review" | "approved" | "published"

export type AgencyClient = {
  id: string; name: string; segment: string; contact_name: string; contact_phone: string; contact_email: string
  monthly_fee_cents: number; status: ClientStatus; services: string[]; renewal_date: string | null; goals: string; notes: string
  /** Secret of the client's approval link; null when the agency has not created one. */
  approval_token: string | null
  /** Accounts the posts go to (marketing_publishing.py) and the Google Ads account (marketing_ads.py). */
  fb_page_id: string; fb_page_name: string; ig_user_id: string; ig_username: string
  google_ads_customer_id: string; google_ads_name: string
  /** Posts wait for the client's OK on the approval link before going out. */
  require_approval: boolean
  autopilot: Partial<AutopilotSettings> & AutopilotState
  plan: Partial<MarketingPlan> & { generated_at?: string; updated_at?: string }
}
export type Deliverable = {
  id: string; client_id: string; title: string; kind: DeliverableKind; channel: string; due_date: string | null
  status: DeliverableStatus; owner: string; notes: string
  /** What the client reviews: a link to the art (Canva, Drive, image) and the text to publish. */
  preview_url: string; caption: string
  /** Automatic publishing: files (public links), when and where; status filled by the worker. */
  media: MediaItem[]; publish_at: string | null; publish_targets: PublishTarget[]; publish_status: PublishStatus
  publish_error: string; published_links: Partial<Record<PublishTarget, string>>; published_at: string | null
}
export type MediaItem = { url: string; type: "image" | "video"; name?: string }
export type PublishTarget = "instagram" | "facebook" | "tiktok"
export type PublishStatus = "none" | "scheduled" | "waiting_approval" | "publishing" | "ready" | "published" | "failed"

export const PUBLISH_STATUS: Record<PublishStatus, { label: string; tone: string }> = {
  none: { label: "Não agendado", tone: "border-white/15 bg-white/5 text-muted-foreground" },
  scheduled: { label: "Agendado", tone: "border-sky-400/30 bg-sky-400/10 text-sky-300" },
  waiting_approval: { label: "Esperando sua aprovação", tone: "border-amber-400/30 bg-amber-400/10 text-amber-200" },
  publishing: { label: "Publicando…", tone: "border-violet-400/30 bg-violet-400/10 text-violet-300" },
  ready: { label: "Pronto para postar", tone: "border-fuchsia-400/30 bg-fuchsia-400/10 text-fuchsia-200" },
  published: { label: "Publicado", tone: "border-emerald-400/30 bg-emerald-400/10 text-emerald-300" },
  failed: { label: "Falhou", tone: "border-red-400/30 bg-red-400/10 text-red-300" },
}
export const TARGET_LABEL: Record<PublishTarget, string> = { instagram: "Instagram", facebook: "Facebook", tiktok: "TikTok" }

export type AutopilotSettings = {
  enabled: boolean; posts_per_week: number; channels: string[]; focus: string; generate_art: boolean
  publish_targets: PublishTarget[]; publish_time: string; plan_day: number; monthly_report: boolean
}
export type AutopilotState = { planned_month?: string; reported_month?: string; last_run_at?: string; last_result?: string; last_error?: string }
export const DEFAULT_AUTOPILOT: AutopilotSettings = {
  enabled: false, posts_per_week: 3, channels: ["Instagram"], focus: "", generate_art: true, publish_targets: [],
  publish_time: "18:00", plan_day: 20, monthly_report: true,
}
export type MarketingPlan = {
  summary: string; audience: string; positioning: string; pillars: { name: string; description: string }[]
  channels: { name: string; role: string; frequency: string }[]; goals: string[]; kpis: string[]
  ads_budget: string; ads_strategy: string; next_90_days: string[]
}
export type SocialAccount = { page_id: string; page_name: string; ig_user_id: string; ig_username: string; ig_picture: string }
export type MetaCapability = "publish" | "insights" | "ads" | "leads" | "messages"
/** Per capability, the permissions the token still lacks; null when Meta did not say. */
export type SocialStatus = {
  connected: boolean; vault: boolean; name?: string; connected_at?: string; accounts: SocialAccount[]; problem?: string
  capabilities?: Record<MetaCapability, { ok: boolean; missing: string[] }> | null
  /** Kiara's own Meta app: connect in one click through Meta's window. */
  oauth?: { app_id: string; config_id: string; graph_version: string } | null
}
export type AdsAccount = { customer_id: string; name: string; currency: string }
export type AdsStatus = {
  vault: boolean; configured: boolean; connected: boolean; client_id: string; login_customer_id: string; has_developer_token: boolean
  connected_at: string; accounts: AdsAccount[]; problem: string; api_version: string; one_click?: boolean
}
export type AdsCampaign = {
  campaign_id: string; name: string; status: string; channel: string; budget_id: string; daily_budget_cents: number
  month: string; cost_cents: number; impressions: number; clicks: number; conversions: number; synced_at: string
}
export type AdsCampaigns = {
  customer_id: string; name: string; campaigns: AdsCampaign[]; synced_at: string | null
  totals: { cost_cents: number; clicks: number; impressions: number; conversions: number; daily_budget_cents: number }
}
/** The company's own TikTok (official API): who can see the videos is the owner's explicit choice, as TikTok requires. */
export type TikTokPrivacy = "PUBLIC_TO_EVERYONE" | "MUTUAL_FOLLOW_FRIENDS" | "FOLLOWER_OF_CREATOR" | "SELF_ONLY"
export type TikTokStatus = { connected: boolean; available: boolean; name?: string; connected_at?: string; privacy?: TikTokPrivacy | ""; own_brand?: boolean }
export type AiStatus = { connected: boolean; vault: boolean; model: string; connected_at: string }

/** "2026-12-07T21:00:00+00:00" → value for <input type="datetime-local"> in the browser's time zone. */
export function toLocalInput(iso: string | null): string {
  if (!iso) return ""
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ""
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

/** datetime-local value (browser time) → ISO with the offset, or null. */
export function fromLocalInput(value: string): string | null {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date.toISOString()
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return ""
  return new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })
}

/** Instagram takes JPEG between 4:5 and 1.91:1 (stories 9:16): the browser pads the picture before upload. */
export function paddedSize(width: number, height: number, kind: string): { width: number; height: number } {
  const [low, high] = kind === "stories" ? [0.5625, 0.5625] : [0.8, 1.91]
  const ratio = width / height
  if (ratio < low) return { width: Math.round(height * low), height }
  if (ratio > high) return { width, height: Math.round(width / high) }
  return { width, height }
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
  todo: "Ideia", production: "Produção", review: "Para revisar", approved: "Aprovado", published: "Publicado",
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

/** What Kiara measured on the brand's own posts (kiara_api/marketing_insights.py). */
export type PostMetrics = {
  id: string; title: string; kind: DeliverableKind; published_at: string; reach: number; views: number; likes: number; comments: number
  saves: number; shares: number; interactions: number; engagement: number; ig_media_id: string
}
export type Insights = {
  connected: boolean; followers: number | null; followers_gained_30d: number | null; reach_60d: number; interactions_60d: number
  lessons: string[]; measured_at: string | null; posts: PostMetrics[]
}

/** Meta ads (kiara_api/marketing_meta_ads.py): Kiara suggests, the owner approves and picks the goal; Kiara only ever pauses. */
export type MetaAdGoal = "whatsapp" | "instagram_direct" | "website" | "reach"
export const META_AD_GOALS: Record<MetaAdGoal, { label: string; short: string; result: string; each: string }> = {
  whatsapp: { label: "Conversas no WhatsApp", short: "WhatsApp", result: "conversa(s)", each: "conversa" },
  instagram_direct: { label: "Mensagens no Direct do Instagram", short: "Direct", result: "conversa(s)", each: "conversa" },
  website: { label: "Visitas ao site", short: "Site", result: "visita(s) ao site", each: "visita" },
  reach: { label: "Mais pessoas vendo o post", short: "Alcance", result: "pessoas alcançadas", each: "" },
}
export type MetaAdStatus = "suggested" | "creating" | "review" | "active" | "paused" | "finished" | "failed" | "dismissed"
export type MetaAd = {
  id: string; status: MetaAdStatus; title: string; reason: string; preview: string; preview_kind: string
  daily_budget_cents: number; days: number; radius_km: number; spend_cents: number; impressions: number; reach: number; clicks: number
  conversations: number; cost_per_conversation_cents: number | null; leads: number; sales: number
  goal: MetaAdGoal; results: number; cost_per_result_cents: number | null
  sales_value_cents?: number; frequency?: number; month_spend_cents?: number
  /** Approved inside a Campanha completa: goes live by itself when its post is published. */
  auto_launch?: boolean
  paused_reason: string; error: string; starts_at: string | null; ends_at: string | null; synced_at: string | null
}
export type MetaAdsSettings = {
  radius_km: number | null; daily_budget_cents: number | null; days: number | null; max_cost_per_conversation_cents: number | null
  address: string | null; latitude: number | null; longitude: number | null; goal: MetaAdGoal | null; website: string | null
  monthly_budget_cents?: number | null; pilot?: boolean
}
/** A Google search campaign Kiara created from a Campanha completa. */
export type GoogleLaunch = {
  id: string; name: string; status: "active" | "paused" | "finished" | "failed"; error: string; daily_budget_cents: number
  starts_on: string; ends_on: string; keywords: number; spend_cents: number; clicks: number; impressions: number; conversions: number
}
export type AdsMonth = { budget_cents: number; spent_cents: number; committed_cents: number; left_cents: number | null; days_left: number; pace: string }
export type AdsEvent = { kind: string; title: string; detail: string; by_kiara: boolean; at: string }
export type AdsAdvice = { title: string; detail: string; tone?: "good" | "warn" | "info" }
export type AdLead = { id: string; name: string; phone: string; source: string; ad_title: string; at: string; stage: string; value_cents: number }
export type MetaAdsPanel = {
  meta_connected: boolean; problem: string; missing_permissions: string[]; page_linked: boolean; instagram_linked: boolean
  ad_account: { id: string; name: string } | null; ad_accounts: { id: string; name: string; currency: string; active: boolean }[]
  settings: MetaAdsSettings
  totals: { spend_cents: number; conversations: number; cost_per_conversation_cents: number | null; leads: number; sales: number; clicks?: number; reach?: number
    sales_value_cents?: number; return_ratio?: number | null }
  ads: MetaAd[]
  month?: AdsMonth; events?: AdsEvent[]; learnings?: AdsAdvice[]; plan?: AdsAdvice[]; google?: GoogleLaunch[]
}
/** Status shown for an ad: a campaign ad waiting for its post reads differently from a suggestion. */
export function metaAdStatus(ad: MetaAd): { label: string; tone: string } {
  return ad.auto_launch && ad.status === "suggested"
    ? { label: "Sobe quando o post sair", tone: "border-sky-400/30 bg-sky-400/10 text-sky-300" } : META_AD_STATUS[ad.status]
}
export const META_AD_STATUS: Record<MetaAdStatus, { label: string; tone: string }> = {
  suggested: { label: "Sugestão", tone: "border-sky-400/30 bg-sky-400/10 text-sky-300" },
  creating: { label: "Criando…", tone: "border-violet-400/30 bg-violet-400/10 text-violet-300" },
  review: { label: "Em análise na Meta", tone: "border-amber-400/30 bg-amber-400/10 text-amber-200" },
  active: { label: "No ar", tone: "border-emerald-400/30 bg-emerald-400/10 text-emerald-300" },
  paused: { label: "Pausado", tone: "border-white/15 bg-white/5 text-muted-foreground" },
  finished: { label: "Encerrado", tone: "border-white/15 bg-white/5 text-muted-foreground" },
  failed: { label: "Não foi ao ar", tone: "border-red-400/30 bg-red-400/10 text-red-300" },
  dismissed: { label: "Descartado", tone: "border-white/15 bg-white/5 text-muted-foreground" },
}
