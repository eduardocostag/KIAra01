import { APPROVAL_TOKEN, ITEM_ID, publicKiaraApi } from "@/lib/api/public-client"

type Params = { params: Promise<{ token: string; deliverableId: string }> }

/** Assisted publishing from the client's link: someone posted it by hand and marks it as published. */
export async function POST(request: Request, { params }: Params) {
  const { token, deliverableId } = await params
  if (!APPROVAL_TOKEN.test(token) || !ITEM_ID.test(deliverableId)) return Response.json({ error: { message: "Link inválido." } }, { status: 404 })
  let body: { link?: unknown }
  try { body = await request.json() } catch { return Response.json({ error: { message: "Dados inválidos." } }, { status: 400 }) }
  const link = typeof body?.link === "string" ? body.link.slice(0, 500) : ""
  return publicKiaraApi(`/v1/public/marketing/approvals/${token}/deliverables/${deliverableId}/published`, { method: "POST", body: JSON.stringify({ link }) })
}
