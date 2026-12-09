import { kiaraApi } from "@/lib/api/server-client"

export async function PATCH(request: Request, { params }: { params: Promise<{ requestId: string }> }) {
  const { requestId } = await params
  let body: unknown
  try { body = await request.json() } catch { return Response.json({ error: { message: "Ação inválida." } }, { status: 400 }) }
  return kiaraApi(`/v1/service-requests/${encodeURIComponent(requestId)}`, { method: "PATCH", body: JSON.stringify(body) })
}
