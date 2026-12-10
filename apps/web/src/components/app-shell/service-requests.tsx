"use client"

import Link from "next/link"
import { useCallback, useEffect, useState } from "react"
import { CalendarClock, Check, LifeBuoy, LoaderCircle, MessageCircle, ShoppingBag, X, type LucideIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { ACTIONS, requestsLabel, type ActionKind } from "@/lib/service-setup"
import { useEnabledActions } from "@/lib/use-enabled-actions"

export type ServiceRequest = {
  id: string; protocol: string; kind: "schedule" | "order" | "ticket"; label: string; status: "open" | "done" | "cancelled"
  thread_id: string; customer: string; summary: string; data: Record<string, string>; created_at: string
}

const ICONS: Record<ServiceRequest["kind"], LucideIcon> = { schedule: CalendarClock, order: ShoppingBag, ticket: LifeBuoy }
const FIELDS: [string, string][] = [["service", "Serviço"], ["when", "Quando"], ["items", "Itens"], ["delivery", "Entrega"], ["address", "Endereço"], ["problem", "Problema"], ["notes", "Observações"]]
const TABS: [ServiceRequest["status"], string][] = [["open", "Para fazer"], ["done", "Concluídos"], ["cancelled", "Cancelados"]]

const listOf = (parts: string[]) => parts.length < 2 ? parts[0] ?? "" : `${parts.slice(0, -1).join(", ")} ou ${parts[parts.length - 1]}`
const DOING: Record<ActionKind, string> = { schedule: "agendar", order: "anotar um pedido", ticket: "abrir um chamado" }

/** Page title that follows what the client turned on ("Agendamentos", "Pedidos"…). */
export function RequestsTitle({ preview }: { preview?: ActionKind[] }) {
  const loaded = useEnabledActions()
  const enabled = preview ?? loaded
  return <>{enabled ? requestsLabel(enabled) : ""}</>
}

/** What Kiara registered in conversations (bookings, orders, tickets), for the team to confirm and close. */
export function ServiceRequests({ preview, enabledPreview }: { preview?: ServiceRequest[]; enabledPreview?: ActionKind[] }) {
  const loaded = useEnabledActions()
  const enabled = enabledPreview ?? loaded
  const [status, setStatus] = useState<ServiceRequest["status"]>("open")
  const [items, setItems] = useState<ServiceRequest[]>(preview ?? [])
  const [loading, setLoading] = useState(!preview)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")

  const load = useCallback(async (signal?: AbortSignal) => {
    if (preview) { setItems(preview.filter((item) => item.status === status)); return }
    setLoading(true)
    try {
      const response = await fetch(`/api/service-requests?status=${status}`, { cache: "no-store", signal })
      const body = await response.json().catch(() => null)
      if (!response.ok) throw new Error(body?.error?.message || "Não foi possível carregar.")
      setItems(body.items ?? []); setError("")
    } catch (reason) {
      if (!signal?.aborted) setError(reason instanceof Error ? reason.message : "Não foi possível carregar.")
    } finally { if (!signal?.aborted) setLoading(false) }
  }, [status, preview])

  useEffect(() => {
    const controller = new AbortController()
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load(controller.signal)
    return () => controller.abort()
  }, [load])

  async function change(item: ServiceRequest, next: ServiceRequest["status"]) {
    if (preview) { setItems((current) => current.filter((entry) => entry.id !== item.id)); return }
    setBusy(item.id); setError("")
    try {
      const response = await fetch(`/api/service-requests/${encodeURIComponent(item.id)}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: next }) })
      const body = await response.json().catch(() => null)
      if (!response.ok) throw new Error(body?.error?.message || "Não foi possível atualizar.")
      setItems((current) => current.filter((entry) => entry.id !== item.id))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível atualizar.")
    } finally { setBusy("") }
  }

  return <div className="space-y-4">
    <div className="flex flex-wrap gap-1" role="group" aria-label="Situação">
      {TABS.map(([key, label]) => <button key={key} type="button" aria-pressed={status === key} onClick={() => setStatus(key)}
        className={cn("rounded-full px-3 py-1.5 text-sm", status === key ? "bg-foreground/10 font-medium" : "text-muted-foreground hover:bg-muted/50")}>{label}</button>)}
    </div>
    {error ? <p role="alert" className="rounded-xl border border-destructive/30 p-3 text-sm text-destructive">{error}</p> : null}
    {loading ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" />Carregando…</p>
      : !items.length ? <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">{status !== "open" ? "Nada aqui." : enabled?.length
        ? `Nada para fazer agora. Quando a Kiara ${listOf(ACTIONS.filter((item) => enabled.includes(item.id)).map((item) => DOING[item.id]))}, aparece aqui e você recebe um aviso.`
        : <>A Kiara ainda não registra nada para você. Escolha seu nicho e o que ela pode fazer em <Link href="/app/settings" className="text-primary underline-offset-2 hover:underline">Configurações › Atendimento</Link>.</>}</p>
      : <ul className="space-y-2">{items.map((item) => {
        const Icon = ICONS[item.kind]
        return <li key={item.id} className="rounded-xl border bg-card p-4">
          <div className="flex flex-wrap items-start gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary/10 text-primary"><Icon className="size-4" aria-hidden="true" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{item.label} · {item.customer || "Cliente"} <span className="font-normal text-muted-foreground">· {item.protocol}</span></p>
              <dl className="mt-1 grid gap-x-3 gap-y-0.5 text-sm sm:grid-cols-[auto_1fr]">{FIELDS.filter(([key]) => item.data[key]).map(([key, label]) => <div key={key} className="contents"><dt className="text-muted-foreground">{label}</dt><dd>{item.data[key]}</dd></div>)}</dl>
              <p className="mt-1 text-xs text-muted-foreground">{new Date(item.created_at).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</p>
            </div>
            <div className="flex shrink-0 gap-1">
              {item.thread_id ? <Button asChild size="icon" variant="ghost" aria-label="Abrir conversa" title="Abrir conversa"><Link href={`/app/whatsapp?c=${encodeURIComponent(item.thread_id)}`}><MessageCircle /></Link></Button> : null}
              {status === "open" ? <>
                <Button type="button" size="sm" disabled={busy === item.id} onClick={() => void change(item, "done")}><Check />Concluir</Button>
                <Button type="button" size="icon" variant="ghost" disabled={busy === item.id} aria-label="Cancelar" title="Cancelar" onClick={() => void change(item, "cancelled")}><X /></Button>
              </> : <Button type="button" size="sm" variant="outline" disabled={busy === item.id} onClick={() => void change(item, "open")}>Reabrir</Button>}
            </div>
          </div>
        </li>
      })}</ul>}
  </div>
}
