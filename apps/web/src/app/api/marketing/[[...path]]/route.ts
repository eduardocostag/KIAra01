import { kiaraApi } from "@/lib/api/server-client"

type Params = { params: Promise<{ path?: string[] }> }

// The AI content calendar takes a while to write a whole month.
export const maxDuration = 300

// Only these KIARA Marketing routes pass through; the proxy checks the account has the module.
const ID = "[0-9a-f-]{36}"
const ALLOWED: Record<string, RegExp[]> = {
  GET: [/^$/, /^push$/, /^reports$/, new RegExp(`^reports/${ID}$`), /^social$/, /^tiktok$/, /^ai$/, /^ads\/google$/,
    new RegExp(`^clients/${ID}/google-ads/campaigns$`),
    new RegExp(`^clients/${ID}/(insights|meta-ads|meta-ads/leads)$`), new RegExp(`^clients/${ID}/campaigns$`), new RegExp(`^campaigns/${ID}$`),
    /^ads-browser\/active$/, new RegExp(`^ads-browser/${ID}$`), new RegExp(`^campaigns/${ID}/ads-browser$`)],
  POST: [/^clients$/, /^deliverables$/, new RegExp(`^clients/${ID}/approval-link$`), new RegExp(`^clients/${ID}/content-plan$`),
    new RegExp(`^clients/${ID}/content-plan/accept$`), /^reports$/, /^social\/connect$/, /^social\/connect-oauth$/, /^tiktok\/(authorize|callback)$/, /^media\/upload-url$/,
    new RegExp(`^deliverables/${ID}/publish-now$`), new RegExp(`^deliverables/${ID}/published$`), /^ai\/connect$/, /^ads\/google\/setup$/, /^ads\/google\/callback$/,
    new RegExp(`^clients/${ID}/google-ads/sync$`), new RegExp(`^clients/${ID}/google-ads/campaigns/[0-9]{1,20}/(status|budget)$`),
    new RegExp(`^clients/${ID}/autopilot/run$`), new RegExp(`^clients/${ID}/marketing-plan$`), /^caption$/, /^push\/(subscribe|unsubscribe)$/,
    new RegExp(`^clients/${ID}/(insights/sync|meta-ads/(suggest|sync))$`), new RegExp(`^meta-ads/${ID}/(approve|pause|resume|dismiss)$`),
    new RegExp(`^clients/${ID}/campaigns$`), new RegExp(`^campaigns/${ID}/(advance|approve)$`),
    new RegExp(`^ads-browser/${ID}/(step|finish)$`)],
  PUT: [new RegExp(`^clients/${ID}$`), new RegExp(`^deliverables/${ID}$`), new RegExp(`^reports/${ID}$`),
    new RegExp(`^clients/${ID}/channels$`), new RegExp(`^clients/${ID}/google-ads$`), new RegExp(`^clients/${ID}/autopilot$`),
    new RegExp(`^clients/${ID}/marketing-plan$`), /^tiktok\/settings$/, new RegExp(`^clients/${ID}/meta-ads/settings$`)],
  DELETE: [new RegExp(`^clients/${ID}$`), new RegExp(`^deliverables/${ID}$`), new RegExp(`^clients/${ID}/approval-link$`),
    new RegExp(`^reports/${ID}$`), /^social\/connect$/, /^tiktok$/, /^ai\/connect$/, /^ads\/google$/],
}

async function forward(request: Request, { params }: Params, method: string) {
  const path = ((await params).path ?? []).join("/")
  if (!ALLOWED[method]?.some((pattern) => pattern.test(path))) return Response.json({ error: { message: "Rota não encontrada." } }, { status: 404 })
  let body: string | undefined
  const bodyless = path.endsWith("/approval-link") || path.endsWith("/publish-now") || path.endsWith("/google-ads/sync") || path.endsWith("/autopilot/run") || path === "tiktok/authorize"
    || /^campaigns\/[0-9a-f-]{36}\/(advance|approve)$/.test(path)
    || /\/(insights\/sync|meta-ads\/(suggest|sync)|pause|resume|dismiss)$/.test(path)
  if ((method === "POST" || method === "PUT") && !bodyless) {
    try { body = JSON.stringify(await request.json()) } catch { return Response.json({ error: { message: "Dados inválidos." } }, { status: 400 }) }
  }
  return kiaraApi(path ? `/v1/marketing/${path}` : "/v1/marketing", { method, ...(body ? { body } : {}) })
}

export const GET = (request: Request, context: Params) => forward(request, context, "GET")
export const POST = (request: Request, context: Params) => forward(request, context, "POST")
export const PUT = (request: Request, context: Params) => forward(request, context, "PUT")
export const DELETE = (request: Request, context: Params) => forward(request, context, "DELETE")
