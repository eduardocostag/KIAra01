import { kiaraApi } from "@/lib/api/server-client"

export const maxDuration = 60

/** Official WhatsApp (Meta Cloud API): status, connection, costs and approved templates. */
export async function POST(request: Request, { params }: { params: Promise<{ action: string }> }) {
  const { action } = await params
  if (request.headers.get("origin") !== new URL(request.url).origin) {
    return Response.json({ error: { message: "Origem não autorizada." } }, { status: 403 })
  }
  if (action === "status") return kiaraApi("/v1/whatsapp-official/status")
  if (action === "disconnect") return kiaraApi("/v1/whatsapp-official", { method: "DELETE" })
  if (action === "costs") return kiaraApi("/v1/whatsapp-official/costs")
  if (action === "templates") return kiaraApi("/v1/whatsapp-official/templates")
  if (action === "template-suggested") {
    const body = await request.text()
    if (body.length > 200) return Response.json({ error: { message: "Pedido inválido." } }, { status: 413 })
    return kiaraApi("/v1/whatsapp-official/templates/suggested", { method: "POST", body })
  }
  if (action === "connect" || action === "connect-manual") {
    const body = await request.text()
    if (body.length > 4000) return Response.json({ error: { message: "Dados de conexão inválidos." } }, { status: 413 })
    return kiaraApi(`/v1/whatsapp-official/${action}`, { method: "POST", body })
  }
  return Response.json({ error: { message: "Ação desconhecida." } }, { status: 404 })
}
