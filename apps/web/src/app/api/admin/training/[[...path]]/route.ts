import { AdministratorRequiredError, AuthenticationRequiredError, requireSystemAdmin } from "@/lib/auth"
import { kiaraApi } from "@/lib/api/server-client"

/** Administração → Treinamento: the notes Kiara studies, suggested notes from won and lost deals, and the exam. */
export const maxDuration = 120

const SAFE = /^[a-z0-9-]{1,120}$/i

function target(path: string[] | undefined, method: "GET" | "POST"): string | null {
  const parts = path ?? []
  if (method === "GET") return parts.length === 0 ? "/v1/admin/training" : null
  if (parts.length === 1 && parts[0] === "suggest") return "/v1/admin/training/suggest"
  if (parts.length === 2 && parts[0] === "exam" && SAFE.test(parts[1])) return `/v1/admin/training/exam/${parts[1]}`
  if (parts.length === 3 && parts[0] === "notes" && SAFE.test(parts[1]) && (parts[2] === "approve" || parts[2] === "discard")) {
    return `/v1/admin/training/notes/${parts[1]}/${parts[2]}`
  }
  return null
}

async function forward(request: Request, path: string[] | undefined, method: "GET" | "POST") {
  try {
    await requireSystemAdmin()
  } catch (error) {
    if (error instanceof AuthenticationRequiredError) return Response.json({ error: { message: "Sessão expirada." } }, { status: 401 })
    if (error instanceof AdministratorRequiredError) return Response.json({ error: { message: "Acesso exclusivo do administrador." } }, { status: 403 })
    throw error
  }
  if (method === "POST" && request.headers.get("origin") !== new URL(request.url).origin) {
    return Response.json({ error: { message: "Origem não autorizada." } }, { status: 403 })
  }
  const url = target(path, method)
  if (!url) return Response.json({ error: { message: "Recurso não encontrado." } }, { status: 404 })
  return kiaraApi(url, { method })
}

type Context = { params: Promise<{ path?: string[] }> }

export async function GET(request: Request, { params }: Context) {
  return forward(request, (await params).path, "GET")
}

export async function POST(request: Request, { params }: Context) {
  return forward(request, (await params).path, "POST")
}
