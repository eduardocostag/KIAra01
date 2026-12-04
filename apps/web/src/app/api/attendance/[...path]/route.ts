import { kiaraApi } from "@/lib/api/server-client"

type Params = { params: Promise<{ path: string[] }> }

// Only these Kiara Atendimento routes pass through (the worker tick never does).
const ALLOWED = [/^flows$/, /^flows\/[0-9a-f-]{36}$/, /^settings$/, /^overview$/, /^simulate$/]

async function forward(request: Request, { params }: Params, method: string) {
  const path = (await params).path.join("/")
  if (!ALLOWED.some((pattern) => pattern.test(path))) return Response.json({ error: { message: "Rota não encontrada." } }, { status: 404 })
  let body: string | undefined
  if (method === "POST" || method === "PUT") {
    try { body = JSON.stringify(await request.json()) } catch { return Response.json({ error: { message: "Dados inválidos." } }, { status: 400 }) }
  }
  return kiaraApi(`/v1/attendance/${path}`, { method, ...(body ? { body } : {}) })
}

export const GET = (request: Request, context: Params) => forward(request, context, "GET")
export const POST = (request: Request, context: Params) => forward(request, context, "POST")
export const PUT = (request: Request, context: Params) => forward(request, context, "PUT")
export const DELETE = (request: Request, context: Params) => forward(request, context, "DELETE")
