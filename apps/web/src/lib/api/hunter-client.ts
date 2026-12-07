export type HunterSource = "web" | "google_maps" | "instagram" | "facebook"
export type WebsiteFilter = "any" | "without_website" | "with_website"
export type ContactFilter = "any" | "phone" | "whatsapp"
export type HunterPublicData = {
  /** confirmed: every field verified; probable: has a direct contact; to_review: only business + public source. */
  lead_tier?: "confirmed" | "probable" | "to_review"
  lead_score?: number
  temperature?: "hot" | "warm" | "cold"
  temperature_reasons?: string[]
  also_found_on?: string[]
  display_name?: string | null
  source_title?: string | null
  name_status?: "source_title"
  crm_skip_reason?: string | null
  criterion_status?: "verified" | "not_verified" | "not_requested" | "manual_review"
  manual_import?: boolean
  profile_handle?: string
  content_kind?: "profile" | "publication"
  niche_evidence?: boolean
  location_evidence?: boolean
  bio_location_evidence?: boolean
  profile_bio?: string
  bio_status?: "verified_public_profile" | "indexed_excerpt_only"
  page_status?: "verified_public_page" | "indexed_excerpt_only"
  detail_inspected?: boolean
  user_notes?: string
  research_objective?: string
  website_status?: "present" | "not_listed" | "unknown"
  website_url?: string | null
  website_evidence?: string | null
  phone?: string | null
  phone_kind?: "celular" | "fixo" | ""
  decision_maker?: { name: string; role?: string; source?: "receita" | "site" | "maps" }
  email?: string | null
  whatsapp_url?: string | null
  instagram_url?: string | null
  facebook_url?: string | null
  whatsapp_probable?: boolean
  website_quality_score?: number | null
  website_quality_signals?: string[]
  match_reasons?: string[]
  address?: string | null
  address_evidence?: string | null
  source_url?: string | null
  lead_requirements_missing?: string[]
  enrichment?: string
  rating?: number | null
  user_rating_count?: number | null
  lead_id?: string | null
  pipeline_entry_id?: string | null
  crm_status?: string | null
}
export type HunterResult = {
  id: string
  source: HunterSource
  title: string
  url: string
  summary: string | null
  public_data?: HunterPublicData
}
export type HunterJob = {
  id: string
  market: "b2c" | "b2b"
  query: string
  location: string | null
  sources: HunterSource[]
  result_limit: number
  status: "pending_confirmation" | "running" | "completed" | "failed" | "cancelled"
  error_code?: string | null
  results: HunterResult[]
  research_mode?: "broad" | "focused"
  objective?: string
  website_filter?: WebsiteFilter
  contact_filter?: ContactFilter
  validation?: { checked: number; accepted: number; excluded: number; unknown: number; incomplete?: number; source_failures: number; confirmed?: number; probable?: number; to_review?: number }
  warnings?: string[]
  sync_summary?: { created: number; existing: number; skipped: number }
}

const sources = new Set(["web", "google_maps", "instagram", "facebook"])
const statuses = new Set(["pending_confirmation", "running", "completed", "failed", "cancelled"])

/** A public telephone number is not evidence that WhatsApp is available. */
export function publicWhatsappUrl(value: unknown): string | null {
  if (typeof value !== "string") return null
  try {
    const url = new URL(value)
    if (url.protocol !== "https:" || url.username || url.password || url.port) return null
    if (url.hostname === "wa.me" && /^\/[1-9]\d{7,14}\/?$/.test(url.pathname)) return url.href
    if (["api.whatsapp.com", "web.whatsapp.com"].includes(url.hostname) &&
        url.pathname === "/send" && /^[1-9]\d{7,14}$/.test(url.searchParams.get("phone") ?? "")) return url.href
  } catch { /* Untrusted source links are intentionally not rendered. */ }
  return null
}

export function publicPhone(value: unknown): string | null {
  if (typeof value !== "string" || !/^[\d\s()+.\-]+$/.test(value)) return null
  const digits = value.replace(/\D/g, "")
  return digits.length >= 8 && digits.length <= 15 ? value.trim() : null
}

/** "+5551999887766" or "051999887766" -> "(51) 99988-7766"; anything else is shown as found. */
export function displayPhone(value: string): string {
  let digits = value.replace(/\D/g, "")
  if (digits.startsWith("55") && (digits.length === 12 || digits.length === 13)) digits = digits.slice(2)
  digits = digits.replace(/^0+/, "")
  if (digits.length === 11) return `(${digits.slice(0, 2)}) ${digits.slice(2, 7)}-${digits.slice(7)}`
  if (digits.length === 10) return `(${digits.slice(0, 2)}) ${digits.slice(2, 6)}-${digits.slice(6)}`
  return value
}

export function inferredWebsiteFilter(query: string, objective: string): WebsiteFilter {
  const text = `${query} ${objective}`.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
  return /\b(?:sem|nao (?:tem|tenham|possui|possuem))\s+(?:um\s+)?(?:site|website|pagina web)\b/.test(text) ? "without_website" : "any"
}

export function parseHunterJob(value: unknown): HunterJob {
  if (!value || typeof value !== "object") throw new Error("A API retornou uma pesquisa inválida. Tente atualizar os resultados.")
  const job = value as HunterJob
  if (typeof job.id !== "string" || !job.id || typeof job.query !== "string" ||
      !["b2b", "b2c"].includes(job.market) || !statuses.has(job.status) ||
      (job.error_code != null && typeof job.error_code !== "string") ||
      !Array.isArray(job.sources) || !job.sources.every((source) => sources.has(source)) ||
      !Array.isArray(job.results) || !job.results.every((result) => {
        if (!result || typeof result.id !== "string" || typeof result.title !== "string" ||
            typeof result.url !== "string" || !sources.has(result.source) ||
            (result.summary != null && typeof result.summary !== "string")) return false
        if (result.public_data != null) {
          if (typeof result.public_data !== "object" || Array.isArray(result.public_data)) return false
          const data = result.public_data
          const textFields = [data.research_objective, data.website_url, data.website_evidence, data.phone, data.email, data.whatsapp_url, data.address, data.address_evidence, data.source_url, data.enrichment, data.lead_id, data.pipeline_entry_id, data.crm_status, data.profile_handle, data.profile_bio, data.user_notes, data.display_name, data.source_title]
          if (data.name_status != null && data.name_status !== "source_title") return false
          if (data.bio_status && !["verified_public_profile", "indexed_excerpt_only"].includes(data.bio_status)) return false
          if (data.page_status && !["verified_public_page", "indexed_excerpt_only"].includes(data.page_status)) return false
          if (data.content_kind && !["profile", "publication"].includes(data.content_kind)) return false
          if (data.niche_evidence != null && typeof data.niche_evidence !== "boolean") return false
          if (data.location_evidence != null && typeof data.location_evidence !== "boolean") return false
          if (data.bio_location_evidence != null && typeof data.bio_location_evidence !== "boolean") return false
          if (data.detail_inspected != null && typeof data.detail_inspected !== "boolean") return false
          if (!textFields.every((field) => field == null || typeof field === "string")) return false
          if (data.manual_import != null && typeof data.manual_import !== "boolean") return false
          if (data.decision_maker != null && (typeof data.decision_maker !== "object" || typeof data.decision_maker.name !== "string")) return false
          if (data.website_status && !["present", "not_listed", "unknown"].includes(data.website_status)) return false
          if (data.criterion_status && !["verified", "not_verified", "not_requested", "manual_review"].includes(data.criterion_status)) return false
          if (data.website_quality_score != null && (typeof data.website_quality_score !== "number" || data.website_quality_score < 0 || data.website_quality_score > 100)) return false
          if (data.rating != null && (typeof data.rating !== "number" || data.rating < 0 || data.rating > 5)) return false
          if (data.user_rating_count != null && (!Number.isInteger(data.user_rating_count) || data.user_rating_count < 0)) return false
          if (data.match_reasons != null && (!Array.isArray(data.match_reasons) || !data.match_reasons.every(item => typeof item === "string"))) return false
          if (data.lead_requirements_missing != null && (!Array.isArray(data.lead_requirements_missing) || !data.lead_requirements_missing.every(item => typeof item === "string"))) return false
        }
        try { return ["https:", "http:"].includes(new URL(result.url).protocol) } catch { return false }
      })) throw new Error("A API retornou dados incompletos. Tente atualizar os resultados.")
  if (job.warnings != null && (!Array.isArray(job.warnings) || !job.warnings.every((warning) => typeof warning === "string"))) {
    throw new Error("A API retornou avisos inválidos. Tente atualizar os resultados.")
  }
  for (const counts of [job.validation, job.sync_summary]) {
    if (counts != null && (typeof counts !== "object" || Object.values(counts).some((count) => typeof count !== "number" || !Number.isFinite(count) || count < 0))) {
      throw new Error("A API retornou uma contagem inválida. Tente atualizar os resultados.")
    }
  }
  return job
}

export function hunterEvidenceLabel(
  source: HunterSource,
  data: HunterPublicData | undefined,
  historical = false,
): string {
  if (data?.manual_import) return "Importado manualmente · não verificado"
  if (source === "google_maps") {
    return data?.detail_inspected
      ? "Ficha do Google Maps inspecionada"
      : "Ficha do Google Maps não confirmada"
  }
  if ((source === "instagram" && data?.bio_status === "verified_public_profile") ||
      (source === "facebook" && data?.page_status === "verified_public_page")) {
    return "Perfil público conferido"
  }
  if (source === "web" && data?.enrichment === "completed") return "Página pública consultada"
  if (historical) return "Histórico sem validação"
  return source === "web"
    ? "Página indexada · vínculo com o negócio não confirmado"
    : "Perfil público não confirmado"
}

export function hunterMissingEvidence(data: HunterPublicData | undefined): string[] {
  const labels: Record<string, string> = {
    name: "nome do negócio",
    phone_or_whatsapp: "telefone ou WhatsApp público",
    verified_location: "localização confirmada",
    source_url: "fonte pública válida",
    niche_match: "correspondência com o nicho pesquisado",
  }
  return [...new Set(data?.lead_requirements_missing ?? [])].map((field) => labels[field] ?? field)
}

export function hunterResultLocation(
  source: HunterSource,
  data: HunterPublicData | undefined,
  requestedLocation: string | null,
): string {
  const address = data?.address?.trim()
  if (address) return address
  if ((source === "instagram" || source === "facebook") && data?.bio_location_evidence && requestedLocation) {
    return `Região citada no perfil: ${requestedLocation}`
  }
  if (source === "google_maps" && data?.detail_inspected) return "Endereço não informado na ficha do Maps"
  return requestedLocation
    ? `Região pesquisada: ${requestedLocation} · não confirmada`
    : "Localização não confirmada"
}

export function publicWebsiteUrl(value: unknown): string | null {
  if (typeof value !== "string") return null
  try {
    const url = new URL(value)
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null
  } catch { return null }
}

export function publicEmail(value: unknown): string | null {
  if (typeof value !== "string") return null
  const email = value.trim()
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ? email : null
}

export function parseHunterHistory(value: unknown): HunterJob[] {
  if (!value || typeof value !== "object" || !Array.isArray((value as { items?: unknown }).items)) {
    throw new Error("Não foi possível ler o histórico. Tente atualizar os resultados.")
  }
  return (value as { items: unknown[] }).items.map(parseHunterJob)
}

function apiErrorMessage(value: unknown, status: number): string {
  const payload = value as { error?: { message?: unknown; code?: unknown; request_id?: unknown; details?: { action?: unknown; field?: unknown } }; detail?: unknown } | null
  const error = payload?.error
  const legacyDetail = Array.isArray(payload?.detail) ? payload.detail[0] as { loc?: unknown[]; msg?: unknown } : null
  const legacyField = Array.isArray(legacyDetail?.loc) ? legacyDetail.loc.filter((part) => part !== "body").join(".") : ""
  const legacyMessage = typeof legacyDetail?.msg === "string" ? legacyDetail.msg : ""
  const fallbacks: Record<number, string> = {
    401: "Sua sessão expirou. Entre novamente na Kiara e repita a pesquisa.",
    403: "Seu perfil não tem permissão para pesquisar. Peça ao administrador do workspace para liberar o acesso.",
    422: legacyField
      ? `A API rejeitou o campo ‘${legacyField}’ (${legacyMessage || "valor inválido"}). Corrija esse campo; se persistir, contate o administrador.`
      : "A API rejeitou os dados da pesquisa. Revise descrição, localização, limite e fontes; se persistir, contate o administrador.",
    429: "O provedor limitou temporariamente as consultas. Aguarde alguns minutos e tente novamente; se persistir, contate o administrador para revisar os limites da integração.",
    503: "Uma dependência da pesquisa está indisponível. Tente novamente; se persistir, contate o administrador para revisar as integrações.",
  }
  const message = typeof error?.message === "string" && error.message.trim() ? error.message.trim() : fallbacks[status] ?? `Não foi possível concluir a consulta (HTTP ${status}). Contate o administrador.`
  const action = typeof error?.details?.action === "string" && error.details.action.trim() ? ` O que fazer: ${error.details.action.trim()}` : ""
  const code = typeof error?.code === "string" && error.code.trim() ? error.code.trim() : `http_${status}`
  const requestId = typeof error?.request_id === "string" && error.request_id.trim() ? error.request_id.trim() : ""
  return `${message}${action} Código: ${code}.${requestId ? ` Referência: ${requestId}.` : ""}`
}

export async function requestHunter(path: string, init: RequestInit = {}, timeoutMs = 20_000): Promise<unknown> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(path, { ...init, cache: "no-store", signal: controller.signal })
    let value: unknown
    try { value = await response.json() } catch {
      throw new Error("O servidor não retornou os dados da pesquisa. Atualize os resultados para verificar se ela terminou.")
    }
    if (!response.ok) {
      if (response.status === 401) throw new Error("Sua sessão expirou. Entre novamente para acessar suas pesquisas.")
      throw new Error(apiErrorMessage(value, response.status))
    }
    return value
  } catch (error) {
    if (controller.signal.aborted) throw new Error("O servidor demorou a responder. A pesquisa pode continuar em execução; use Atualizar resultados antes de repetir.")
    if (error instanceof TypeError) throw new Error("Falha de conexão. Use Atualizar resultados para consultar a pesquisa salva.")
    throw error
  } finally { clearTimeout(timeout) }
}
