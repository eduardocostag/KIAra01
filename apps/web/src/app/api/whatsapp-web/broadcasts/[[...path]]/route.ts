import { kiaraApi } from "@/lib/api/server-client"

/** KIARA WhatsApp → Campanhas: list, preview the group, send, report, pause/continue and cancel. */
export const maxDuration = 60

const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

type Context = { params: Promise<{ path?: string[] }> }

export async function GET(_request: Request, { params }: Context) {
  const parts = (await params).path ?? []
  if (parts.length === 0) return kiaraApi("/v1/whatsapp-web/broadcasts")
  if (parts.length === 1 && ID.test(parts[0])) return kiaraApi(`/v1/whatsapp-web/broadcasts/${parts[0]}`)
  return Response.json({ error: { message: "Recurso não encontrado." } }, { status: 404 })
}

export async function POST(request: Request, { params }: Context) {
  if (request.headers.get("origin") !== new URL(request.url).origin) {
    return Response.json({ error: { message: "Origem não autorizada." } }, { status: 403 })
  }
  const parts = (await params).path ?? []
  const body = await request.text()
  if (body.length > 4000) return Response.json({ error: { message: "Pedido grande demais." } }, { status: 413 })
  if (parts.length === 0) return kiaraApi("/v1/whatsapp-web/broadcasts", { method: "POST", body })
  if (parts.length === 1 && parts[0] === "preview") return kiaraApi("/v1/whatsapp-web/broadcasts/preview", { method: "POST", body })
  if (parts.length === 2 && ID.test(parts[0]) && (parts[1] === "cancel" || parts[1] === "resume")) {
    return kiaraApi(`/v1/whatsapp-web/broadcasts/${parts[0]}/${parts[1]}`, { method: "POST" })
  }
  return Response.json({ error: { message: "Recurso não encontrado." } }, { status: 404 })
}
