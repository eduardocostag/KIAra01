import { kiaraApi } from "@/lib/api/server-client"
/** One person, one record: moves this conversation to another contact (the same person on another channel). */
export async function POST(request: Request, { params }: { params: Promise<{ threadId: string }> }) {
  const { threadId } = await params
  let body: unknown
  try { body = await request.json() } catch { return Response.json({ error: { message: "Contato inválido." } }, { status: 400 }) }
  return kiaraApi(`/v1/inbox/threads/${encodeURIComponent(threadId)}/join`, { method: "POST", body: JSON.stringify(body) })
}
