/**
 * Calls the Kiara API for pages that work without an account (the agency client's approval link). No session token:
 * the backend's /v1/public routes accept only the secret in the path. Server-only (reads KIARA_API_URL).
 */

export async function publicKiaraApi(path: string, init: RequestInit = {}): Promise<Response> {
  if (!path.startsWith("/v1/public/")) throw new Error("public API path expected")
  const configured = process.env.KIARA_API_URL?.trim()
  if (!configured) return Response.json({ error: { message: "Serviço indisponível no momento." } }, { status: 503 })
  const target = new URL(path, configured.endsWith("/") ? configured : `${configured}/`)
  const bypass = process.env.VERCEL_AUTOMATION_BYPASS_SECRET?.trim()
  try {
    const response = await fetch(target, {
      ...init, cache: "no-store", signal: AbortSignal.timeout(15_000),
      headers: { "Content-Type": "application/json", "X-Correlation-ID": crypto.randomUUID(), ...(bypass ? { "x-vercel-protection-bypass": bypass } : {}) },
    })
    const body = await response.text()
    return new Response(body, { status: response.status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } })
  } catch {
    return Response.json({ error: { message: "Não foi possível falar com a agência agora. Tente de novo em instantes." } }, { status: 502 })
  }
}

export const APPROVAL_TOKEN = /^[A-Za-z0-9_-]{32,64}$/
export const ITEM_ID = /^[0-9a-f-]{36}$/
