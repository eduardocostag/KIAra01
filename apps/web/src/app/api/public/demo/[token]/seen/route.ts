import { APPROVAL_TOKEN, publicKiaraApi } from "@/lib/api/public-client"

/** The preview page says it was opened (by a person: link previews never run the page's script). */
export async function POST(_request: Request, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params
  if (!APPROVAL_TOKEN.test(token)) return Response.json({ error: { message: "Link inválido." } }, { status: 404 })
  return publicKiaraApi(`/v1/public/demo-sites/${token}/seen`, { method: "POST" })
}
