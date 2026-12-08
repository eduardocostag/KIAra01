"use client"

import Link from "next/link"
import { useCallback, useEffect, useState } from "react"
import { Check, Flame, LoaderCircle, MessageCircle, RefreshCw, Send, Sparkles, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import type { ActionRequest } from "@/components/approvals/approval-center"
import { whatsappLink } from "@/lib/api/growth"
import { leadDisplayName, type PipelineEntry } from "@/lib/api/pipeline"
import { listServerFlows, runOnServer, saveServerFlow, type ServerFlow } from "@/lib/automation/server"
import type { FlowNode, Workflow } from "@/lib/automation/catalog"
import { cn } from "@/lib/utils"

type Kind = "first_contact" | "follow_up" | "reactivation"
type Audience = "won" | "negotiating" | "active"

const ROUTINES: { kind: Kind; title: string; text: string }[] = [
  { kind: "follow_up", title: "Follow-up", text: "Quem não respondeu recebe um novo contato no dia certo, até 3 vezes." },
  { kind: "first_contact", title: "Primeira mensagem", text: "Leads novos ganham a primeira mensagem pronta." },
  { kind: "reactivation", title: "Retomar negociações", text: "Negociações paradas há 7 dias ou mais voltam a andar." },
]
const AUDIENCES: { id: Audience; label: string }[] = [
  { id: "won", label: "Clientes" },
  { id: "negotiating", label: "Em negociação" },
  { id: "active", label: "Todos os contatos" },
]
const TIMES = ["08:00", "09:00", "11:00", "14:00", "17:00"]
const temperature: Record<string, { label: string; className: string }> = {
  hot: { label: "Quente", className: "bg-rose-500/15 text-rose-300" },
  warm: { label: "Morno", className: "bg-amber-400/15 text-amber-300" },
  cold: { label: "Frio", className: "bg-sky-400/15 text-sky-300" },
}

const routineId = (kind: string) => `rotina-${kind.replace("_", "-")}`

function routineFlow(kind: Kind | "customers", config: { time?: string; limit: number; audience?: Audience; note?: string }): Workflow {
  const title = ROUTINES.find((item) => item.kind === kind)?.title ?? "Mensagem para clientes"
  const trigger: FlowNode = kind === "customers"
    ? { id: "start", type: "trigger.manual", x: 40, y: 40, config: {} }
    : { id: "start", type: "trigger.schedule", x: 40, y: 40, config: { cadence: "weekdays", weekday: "1", time: config.time ?? "09:00" } }
  const drafts: FlowNode = { id: "drafts", type: "crm.drafts", x: 340, y: 40, config: {
    kind, limit: config.limit, ...(config.audience ? { audience: config.audience } : {}), ...(config.note ? { note: config.note } : {}) } }
  return { id: routineId(kind), name: `Rotina: ${title}`, nodes: [trigger, drafts], edges: [{ id: "e1", from: "start", to: "drafts" }], updatedAt: Date.now() }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...init, headers: { "Content-Type": "application/json", ...init?.headers } })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const error = payload && typeof payload === "object" ? (payload as { error?: { message?: unknown } }).error : null
    throw new Error(typeof error?.message === "string" ? error.message : "Não foi possível concluir agora.")
  }
  return payload as T
}

function Toggle({ on, busy, onChange, label }: { on: boolean; busy: boolean; onChange: () => void; label: string }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={busy} onClick={onChange}
    className={cn("relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-60", on ? "bg-emerald-500" : "bg-muted")}>
    <span className={cn("absolute top-0.5 size-5 rounded-full bg-white shadow transition-all", on ? "left-[22px]" : "left-0.5")} />
  </button>
}

function RoutineCard({ kind, title, text, flow, onSaved }: { kind: Kind; title: string; text: string; flow?: ServerFlow; onSaved: (flow: ServerFlow) => void }) {
  const drafts = flow?.nodes.find((node) => node.type === "crm.drafts")
  const schedule = flow?.nodes.find((node) => node.type === "trigger.schedule")
  const [time, setTime] = useState(String(schedule?.config.time ?? "09:00"))
  const [limit, setLimit] = useState(Number(drafts?.config.limit ?? 10))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const on = Boolean(flow?.enabled)

  async function save(enabled: boolean, next: { time?: string; limit?: number } = {}) {
    setBusy(true); setError("")
    try {
      onSaved(await saveServerFlow(routineFlow(kind, { time: next.time ?? time, limit: next.limit ?? limit }), enabled))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível salvar.")
    } finally { setBusy(false) }
  }

  return <li className="space-y-3 rounded-xl border bg-card p-4">
    <div className="flex items-start gap-3">
      <div className="min-w-0 flex-1">
        <p className="font-medium">{title}</p>
        <p className="text-sm text-muted-foreground">{text}</p>
      </div>
      <Toggle on={on} busy={busy} label={`${on ? "Desligar" : "Ligar"} ${title}`} onChange={() => void save(!on)} />
    </div>
    {on ? <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
      <span>Dias úteis às</span>
      <select value={time} disabled={busy} onChange={(event) => { setTime(event.target.value); void save(true, { time: event.target.value }) }}
        className="h-8 rounded-lg border bg-background px-2 text-foreground">{TIMES.map((item) => <option key={item}>{item}</option>)}</select>
      <span>até</span>
      <select value={limit} disabled={busy} onChange={(event) => { setLimit(Number(event.target.value)); void save(true, { limit: Number(event.target.value) }) }}
        className="h-8 rounded-lg border bg-background px-2 text-foreground">{[5, 10, 20].map((item) => <option key={item} value={item}>{item}</option>)}</select>
      <span>mensagens</span>
      {busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden="true" /> : null}
    </div> : null}
    {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
  </li>
}

function ReadyMessage({ item, onDone }: { item: ActionRequest; onDone: (id: string) => void }) {
  const [text, setText] = useState(String(item.payload.text ?? ""))
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const [opened, setOpened] = useState(false)
  const link = whatsappLink(text, null, String(item.payload.to ?? ""))

  async function decide(decision: "done" | "reject") {
    setBusy(decision); setError("")
    try {
      const payload = text !== item.payload.text ? { text } : undefined
      await call(`/api/approvals/${encodeURIComponent(item.id)}/decision`, { method: "POST", body: JSON.stringify({ decision, version: item.version, payload }) })
      // Sent by the person: the lead moves to "Em contato" and gets its follow-up date.
      if (decision === "done" && typeof item.payload.pipeline_entry_id === "string") {
        await call("/api/sales/activities", { method: "POST", body: JSON.stringify({ pipeline_entry_id: item.payload.pipeline_entry_id, channel: "whatsapp", status: "sent", body: text, follow_up_hours: 48 }) }).catch(() => undefined)
      }
      onDone(item.id)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível registrar.")
      setBusy("")
    }
  }

  return <li className="space-y-2 rounded-xl border bg-card p-4">
    <p className="flex flex-wrap items-baseline gap-x-2 text-sm"><span className="font-medium">{String(item.payload.lead ?? "Lead")}</span><span className="text-xs text-muted-foreground">{String(item.payload.motivo ?? "")}</span></p>
    <Textarea value={text} onChange={(event) => setText(event.target.value.slice(0, 1500))} rows={3} aria-label={`Mensagem para ${String(item.payload.lead ?? "o lead")}`} />
    <div className="flex flex-wrap gap-2">
      {link ? <Button asChild size="sm" className="bg-emerald-600 text-white hover:bg-emerald-500">
        <a href={link} target="_blank" rel="noopener noreferrer" onClick={() => setOpened(true)}><MessageCircle aria-hidden="true" />Enviar no WhatsApp</a>
      </Button> : null}
      {opened || !link ? <Button size="sm" variant={link ? "outline" : "default"} disabled={Boolean(busy)} onClick={() => void decide("done")}><Check aria-hidden="true" />Enviei</Button> : null}
      <Button size="sm" variant="ghost" disabled={Boolean(busy)} onClick={() => void decide("reject")}><X aria-hidden="true" />Descartar</Button>
      {busy ? <LoaderCircle className="size-4 animate-spin self-center text-muted-foreground" aria-hidden="true" /> : null}
    </div>
    {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
  </li>
}

function CustomersMessage({ onQueued }: { onQueued: () => void }) {
  const [audience, setAudience] = useState<Audience>("won")
  const [note, setNote] = useState("")
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState("")

  async function prepare() {
    setBusy(true); setStatus("")
    try {
      const flow = routineFlow("customers", { limit: 20, audience, note: note.trim() })
      await saveServerFlow(flow, false)
      await runOnServer(flow.id)
      setStatus("A Kiara está escrevendo uma mensagem para cada pessoa. Elas aparecem em Prontas para enviar em até 2 minutos.")
      onQueued()
    } catch (cause) {
      setStatus(cause instanceof Error ? cause.message : "Não foi possível preparar agora.")
    } finally { setBusy(false) }
  }

  return <section className="space-y-3 rounded-xl border bg-card p-4" aria-labelledby="clientes">
    <div>
      <h2 id="clientes" className="font-medium">Mensagem para clientes</h2>
      <p className="text-sm text-muted-foreground">Uma novidade, promoção ou um oi. A Kiara escreve uma mensagem pessoal para cada um.</p>
    </div>
    <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Para quem">
      {AUDIENCES.map((item) => <button key={item.id} type="button" role="radio" aria-checked={audience === item.id} onClick={() => setAudience(item.id)}
        className={cn("h-8 rounded-full border px-3 text-sm", audience === item.id ? "border-primary bg-primary/15 text-foreground" : "text-muted-foreground hover:text-foreground")}>{item.label}</button>)}
    </div>
    <Textarea value={note} onChange={(event) => setNote(event.target.value.slice(0, 500))} rows={2} placeholder="Sobre o quê? Ex.: 10% de desconto até sexta. Vazio = perguntar como estão." />
    <Button size="sm" disabled={busy} onClick={() => void prepare()}>{busy ? <LoaderCircle className="animate-spin" /> : <Sparkles />}Preparar mensagens</Button>
    {status ? <p role="status" className="text-xs text-muted-foreground">{status}</p> : null}
  </section>
}

/** Rotinas: what Kiara does every day with the leads, in plain switches. Messages are always sent by the person. */
export function Routines({ entries, hasWhatsApp }: { entries: PipelineEntry[]; hasWhatsApp: boolean }) {
  const [flows, setFlows] = useState<ServerFlow[] | null>(null)
  const [ready, setReady] = useState<ActionRequest[] | null>(null)
  const [loadError, setLoadError] = useState("")
  const [refreshing, setRefreshing] = useState(false)

  const loadReady = useCallback(async () => {
    try {
      const data = await call<{ items: ActionRequest[] }>("/api/approvals?status=pending")
      setReady(data.items.filter((item) => item.kind === "whatsapp" && item.status === "pending"))
    } catch { setReady((current) => current ?? []) } finally { setRefreshing(false) }
  }, [])
  const refresh = () => { setRefreshing(true); void loadReady() }

  useEffect(() => {
    listServerFlows().then(setFlows).catch(() => { setFlows([]); setLoadError("Não foi possível carregar as rotinas. Atualize a página.") })
    call<{ items: ActionRequest[] }>("/api/approvals?status=pending")
      .then((data) => setReady(data.items.filter((item) => item.kind === "whatsapp" && item.status === "pending")))
      .catch(() => setReady([]))
  }, [])

  function queued() {
    // The server writes the messages within a minute or two: look again a few times.
    for (const delay of [30_000, 70_000, 120_000]) setTimeout(() => void loadReady(), delay)
  }

  const understood = entries
    .filter((entry) => entry.qualification && entry.qualification.temperature !== "unknown")
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    .slice(0, 8)

  return <div className="space-y-8">
    <section className="space-y-3" aria-labelledby="automaticas">
      <h2 id="automaticas" className="text-sm font-medium text-muted-foreground">Todo dia a Kiara prepara</h2>
      {flows === null ? <div className="fx-skeleton h-24 rounded-xl" /> : <ul className="grid gap-3 md:grid-cols-3">
        {ROUTINES.map((routine) => <RoutineCard key={routine.kind} {...routine} flow={flows.find((flow) => flow.id === routineId(routine.kind))}
          onSaved={(saved) => setFlows((current) => [...(current ?? []).filter((flow) => flow.id !== saved.id), saved])} />)}
      </ul>}
      {loadError ? <p role="alert" className="text-sm text-destructive">{loadError}</p> : null}
    </section>

    <section className="space-y-3" aria-labelledby="prontas">
      <div className="flex items-center justify-between gap-2">
        <h2 id="prontas" className="text-sm font-medium text-muted-foreground">Prontas para enviar{ready?.length ? ` (${ready.length})` : ""}</h2>
        <Button size="sm" variant="ghost" onClick={refresh} disabled={refreshing} aria-label="Atualizar mensagens prontas"><RefreshCw className={cn(refreshing && "animate-spin")} /></Button>
      </div>
      {ready === null ? <div className="fx-skeleton h-20 rounded-xl" />
        : ready.length ? <ul className="grid gap-3 md:grid-cols-2">{ready.map((item) => <ReadyMessage key={item.id} item={item} onDone={(id) => setReady((current) => (current ?? []).filter((other) => other.id !== id))} />)}</ul>
        : <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">Nada esperando agora. Com uma rotina ligada, as mensagens aparecem aqui no horário escolhido. Você revisa e envia pelo seu WhatsApp.</p>}
    </section>

    <section className="space-y-3" aria-labelledby="entendeu">
      <h2 id="entendeu" className="text-sm font-medium text-muted-foreground">O que a Kiara entendeu no WhatsApp</h2>
      {understood.length ? <ul className="divide-y rounded-xl border bg-card">{understood.map((entry) => {
        const info = temperature[entry.qualification!.temperature]
        return <li key={entry.id} className="flex items-start gap-3 p-3">
          <Flame className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-2 text-sm font-medium">{leadDisplayName(entry.consumer)}{info ? <span className={cn("rounded-full px-2 text-[11px]", info.className)}>{info.label}</span> : null}</span>
            <span className="block text-sm text-muted-foreground">{entry.qualification!.recommendation || entry.qualification!.reasons?.[0] || "Conversa lida."}</span>
          </span>
        </li>
      })}</ul>
        : <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
          Quando um lead responder no WhatsApp, a Kiara lê a conversa, mostra aqui o interesse dele e já move a etapa no funil.
          {hasWhatsApp ? <> <Link href="/app/whatsapp/config" className="text-foreground underline">Conectar WhatsApp</Link></> : null}
        </p>}
    </section>

    <CustomersMessage onQueued={queued} />
    <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Send className="size-3.5" aria-hidden="true" />A Kiara nunca envia sozinha: cada mensagem sai do seu WhatsApp, depois que você revisa.</p>
  </div>
}
