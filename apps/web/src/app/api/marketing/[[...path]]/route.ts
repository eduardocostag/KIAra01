import { kiaraApi } from "@/lib/api/server-client"

type Params = { params: Promise<{ path?: string[] }> }

// The AI content calendar takes a while to write a whole month.
export const maxDuration = 300

// Only these KIARA Marketing routes pass through; the proxy checks the account has the module.
const ID = "[0-9a-f-]{36}"
const ALLOWED: Record<string, RegExp[]> = {
  GET: [/^$/, /^reports$/, new RegExp(`^reports/${ID}$`)],
  POST: [/^clients$/, /^deliverables$/, new RegExp(`^clients/${ID}/approval-link$`), new RegExp(`^clients/${ID}/content-plan$`), new RegExp(`^clients/${ID}/content-plan/accept$`), /^reports$/],
  PUT: [new RegExp(`^clients/${ID}$`), new RegExp(`^deliverables/${ID}$`), new RegExp(`^reports/${ID}$`)],
  DELETE: [new RegExp(`^clients/${ID}$`), new RegExp(`^deliverables/${ID}$`), new RegExp(`^clients/${ID}/approval-link$`), new RegExp(`^reports/${ID}$`)],
}

async function forward(request: Request, { params }: Params, method: string) {
  const path = ((await params).path ?? []).join("/")
  if (!ALLOWED[method]?.some((pattern) => pattern.test(path))) return Response.json({ error: { message: "Rota não encontrada." } }, { status: 404 })
  let body: string | undefined
  if ((method === "POST" || method === "PUT") && !path.endsWith("/approval-link")) {
    try { body = JSON.stringify(await request.json()) } catch { return Response.json({ error: { message: "Dados inválidos." } }, { status: 400 }) }
  }
  return kiaraApi(path ? `/v1/marketing/${path}` : "/v1/marketing", { method, ...(body ? { body } : {}) })
}

export const GET = (request: Request, context: Params) => forward(request, context, "GET")
export const POST = (request: Request, context: Params) => forward(request, context, "POST")
export const PUT = (request: Request, context: Params) => forward(request, context, "PUT")
export const DELETE = (request: Request, context: Params) => forward(request, context, "DELETE")
