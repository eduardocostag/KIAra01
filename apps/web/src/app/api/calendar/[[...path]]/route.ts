import { kiaraApi } from "@/lib/api/server-client"

/** Agenda de verdade: the company's Google Calendar (status, one-click connection, free slots, disconnect). */
type Context = { params: Promise<{ path?: string[] }> }

const notFound = () => Response.json({ error: { message: "Recurso não encontrado." } }, { status: 404 })

export async function GET(_request: Request, { params }: Context) {
  const parts = (await params).path ?? []
  if (parts.length === 0) return kiaraApi("/v1/calendar")
  if (parts.length === 1 && parts[0] === "slots") return kiaraApi("/v1/calendar/slots")
  return notFound()
}

export async function POST(request: Request, { params }: Context) {
  if (request.headers.get("origin") !== new URL(request.url).origin) {
    return Response.json({ error: { message: "Origem não autorizada." } }, { status: 403 })
  }
  const parts = (await params).path ?? []
  const body = await request.text()
  if (body.length > 3000) return Response.json({ error: { message: "Pedido grande demais." } }, { status: 413 })
  if (parts.length === 1 && (parts[0] === "connect" || parts[0] === "callback")) return kiaraApi(`/v1/calendar/${parts[0]}`, { method: "POST", body })
  return notFound()
}

export async function DELETE(request: Request, { params }: Context) {
  if (request.headers.get("origin") !== new URL(request.url).origin) {
    return Response.json({ error: { message: "Origem não autorizada." } }, { status: 403 })
  }
  if (((await params).path ?? []).length) return notFound()
  return kiaraApi("/v1/calendar", { method: "DELETE" })
}
