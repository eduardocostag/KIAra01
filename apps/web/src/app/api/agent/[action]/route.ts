import { kiaraApi } from "@/lib/api/server-client"

export const maxDuration = 300

/** The ready-made requests that fit this account (its modules, what it sells, its niche). */
export async function GET(_request: Request, { params }: { params: Promise<{ action: string }> }) {
  const { action } = await params
  if (action !== "suggestions") return Response.json({ error: { message: "Recurso não encontrado." } }, { status: 404 })
  return kiaraApi("/v1/agent/suggestions")
}

/** Peça para a Kiara: ask (she plans and acts) and confirm (what reaches people outside, after one tap). */
export async function POST(request: Request, { params }: { params: Promise<{ action: string }> }) {
  const { action } = await params
  if (action !== "ask" && action !== "confirm") return Response.json({ error: { message: "Recurso não encontrado." } }, { status: 404 })
  if (request.headers.get("origin") !== new URL(request.url).origin) return Response.json({ error: { message: "Origem não autorizada." } }, { status: 403 })
  const body = await request.text()
  if (body.length > 60_000) return Response.json({ error: { message: "Pedido grande demais." } }, { status: 413 })
  return kiaraApi(`/v1/agent/${action}`, { method: "POST", body })
}
