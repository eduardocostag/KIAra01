import { kiaraApi } from "@/lib/api/server-client"
import { AdministratorRequiredError, AuthenticationRequiredError, requireSystemAdmin } from "@/lib/auth"

export const maxDuration = 100

/** The WhatsApp simulator is a test bench for Kiara's administrators only. */
export async function POST(request: Request) {
  try {
    await requireSystemAdmin()
  } catch (error) {
    if (error instanceof AuthenticationRequiredError) return Response.json({ error: { message: "Entre novamente." } }, { status: 401 })
    if (error instanceof AdministratorRequiredError) return Response.json({ error: { message: "Disponível só para a equipe Kiara." } }, { status: 403 })
    throw error
  }
  let body: unknown
  try { body = await request.json() } catch { return Response.json({ error: { message: "Dados inválidos." } }, { status: 400 }) }
  return kiaraApi("/v1/sdr/simulate", { method: "POST", body: JSON.stringify(body) })
}
