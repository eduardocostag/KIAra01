import { APPROVAL_TOKEN, ITEM_ID, publicKiaraApi } from "@/lib/api/public-client"

type Params = { params: Promise<{ token: string; deliverableId: string }> }

/** The agency's client answers one piece from the approval link (no account; the link's secret is the key). */
export async function POST(request: Request, { params }: Params) {
  const { token, deliverableId } = await params
  if (!APPROVAL_TOKEN.test(token) || !ITEM_ID.test(deliverableId)) return Response.json({ error: { message: "Link inválido." } }, { status: 404 })
  let body: unknown
  try { body = await request.json() } catch { return Response.json({ error: { message: "Dados inválidos." } }, { status: 400 }) }
  return publicKiaraApi(`/v1/public/marketing/approvals/${token}/deliverables/${deliverableId}`, { method: "POST", body: JSON.stringify(body) })
}
