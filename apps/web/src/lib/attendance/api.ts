import type { Definition } from "./catalog"

export type ServerFlow = { id: string; name: string; enabled: boolean; version: number; updated_at: string | null; definition: Definition; blocks: number }
export type Queue = { id: string; name: string; description: string }
export type Settings = { queues: Queue[]; hours: { days: number[]; start: string; end: string } }
export type Overview = {
  counts: { waiting: number; handoff: number; done: number }
  queues: Record<string, number>
  items: { thread_id: string; name: string; status: "waiting" | "handoff" | "done"; queue: string; flow: string; protocol: string; data: Record<string, string>; updated_at: string }[]
}
export type Effect =
  | { type: "send"; text: string; menu?: { body: string; options: string[] } }
  | { type: "transfer"; queue: string; summary: string }
  | { type: "crm"; stage: string; note: string }
  | { type: "notify"; text: string }
  | { type: "warning"; text: string }
export type SimState = Record<string, unknown> & { status?: string; node?: string | null; vars?: Record<string, string> }

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/attendance/${path}`, { cache: "no-store", ...init, headers: { "Content-Type": "application/json", ...init.headers } })
  if (response.status === 204) return undefined as T
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const error = payload && typeof payload === "object" ? (payload as { error?: { message?: unknown } }).error : null
    throw new Error(typeof error?.message === "string" ? error.message : `Não foi possível concluir (HTTP ${response.status}).`)
  }
  return payload as T
}

const body = (definition: Definition) => ({
  nodes: definition.nodes.map(({ id, type, x, y, config }) => ({ id, type, x: Math.round(x), y: Math.round(y), config })),
  edges: definition.edges.map(({ id, from, to, port }) => ({ id, from, to, ...(port && port !== "out" ? { port } : {}) })),
})

export const listFlows = () => request<{ items: ServerFlow[] }>("flows").then((data) => data.items)
export const getFlow = (id: string) => request<ServerFlow>(`flows/${id}`)
export const createFlow = (name: string, definition: Definition) =>
  request<ServerFlow>("flows", { method: "POST", body: JSON.stringify({ name, definition: body(definition), enabled: false }) })
export const saveFlow = (id: string, name: string, definition: Definition, enabled: boolean) =>
  request<ServerFlow>(`flows/${id}`, { method: "PUT", body: JSON.stringify({ name: name.trim() || "Fluxo sem nome", definition: body(definition), enabled }) })
export const deleteFlow = (id: string) => request<void>(`flows/${id}`, { method: "DELETE" })
export const getSettings = () => request<Settings>("settings")
export const saveSettings = (settings: Settings) => request<Settings>("settings", { method: "PUT", body: JSON.stringify(settings) })
export const getOverview = () => request<Overview>("overview")
export const simulate = (payload: { definition: Definition; state: SimState | null; text: string; timeout?: boolean; history: { direction: "inbound" | "outbound"; body: string }[]; name?: string }) =>
  request<{ state: SimState; effects: Effect[] }>("simulate", { method: "POST", body: JSON.stringify({ ...payload, definition: body(payload.definition) }) })
