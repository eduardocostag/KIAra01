"use client"

import Link from "next/link"
import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react"
import { Check, CheckCheck, Clock3, Flame, MapPin, Radar, Handshake, LoaderCircle, MessageCircle, Pencil, Phone, RefreshCw, Repeat2, RotateCcw, Send, Snowflake, Sparkles, Star, Sun, Trophy, UsersRound, X, Zap, type LucideIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { CountUp, burst } from "@/components/fx/fx"
import type { ActionRequest } from "@/components/approvals/approval-center"
import { whatsappLink } from "@/lib/api/growth"
import { leadDisplayName, type PipelineEntry } from "@/lib/api/pipeline"
import { listServerFlows, runOnServer, saveServerFlow, type ServerFlow } from "@/lib/automation/server"
import type { FlowNode, Workflow } from "@/lib/automation/catalog"
import { cn } from "@/lib/utils"

type Kind = "first_contact" | "follow_up" | "reactivation" | "review"
type Audience = "won" | "negotiating" | "active"

const ROUTINES: { kind: Kind; title: string; hint: string; icon: LucideIcon; color: string }[] = [
  { kind: "follow_up", title: "Follow-up", hint: "Quem não respondeu", icon: Repeat2, color: "#38bdf8" },
  { kind: "first_contact", title: "Primeira mensagem", hint: "Leads novos", icon: Send, color: "#34d399" },
  { kind: "reactivation", title: "Retomar", hint: "Paradas há 7 dias", icon: RotateCcw, color: "#fbbf24" },
  { kind: "review", title: "Pedir avaliação", hint: "Clientes novos", icon: Star, color: "#facc15" },
]
const AUDIENCES: { id: Audience; label: string; icon: LucideIcon }[] = [
  { id: "won", label: "Clientes", icon: Trophy },
  { id: "negotiating", label: "Negociando", icon: Handshake },
  { id: "active", label: "Todos", icon: UsersRound },
]
const TIMES = ["08:00", "09:00", "11:00", "14:00", "17:00"]
const TEMPERATURE: Record<string, { label: string; icon: LucideIcon; color: string; fx: string }> = {
  hot: { label: "Quente", icon: Flame, color: "#fb7185", fx: "fx-hot" },
  warm: { label: "Morno", icon: Sun, color: "#fbbf24", fx: "fx-hot fx-warm" },
  cold: { label: "Frio", icon: Snowflake, color: "#38bdf8", fx: "fx-hot fx-cold" },
}

const routineId = (kind: string) => `rotina-${kind.replace("_", "-")}`
const initials = (name: string) => name.replace(/^@/, "").split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join("").toUpperCase() || "?"

function routineFlow(kind: Kind | "customers", config: { time?: string; limit: number; audience?: Audience; note?: string; link?: string }): Workflow {
  const title = ROUTINES.find((item) => item.kind === kind)?.title ?? "Mensagem para clientes"
  const trigger: FlowNode = kind === "customers"
    ? { id: "start", type: "trigger.manual", x: 40, y: 40, config: {} }
    : { id: "start", type: "trigger.schedule", x: 40, y: 40, config: { cadence: "weekdays", weekday: "1", time: config.time ?? "09:00" } }
  const drafts: FlowNode = { id: "drafts", type: "crm.drafts", x: 340, y: 40, config: {
    kind, limit: config.limit, ...(config.audience ? { audience: config.audience } : {}), ...(config.note ? { note: config.note } : {}), ...(config.link ? { link: config.link } : {}) } }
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

function IconBubble({ icon: Icon, color, size = "md", glow = false }: { icon: LucideIcon; color: string; size?: "md" | "lg"; glow?: boolean }) {
  return <span className={cn("grid shrink-0 place-items-center rounded-2xl", size === "lg" ? "size-12" : "size-10")}
    style={{ background: `color-mix(in oklab, ${color} 18%, transparent)`, color, boxShadow: glow ? `0 0 28px -6px ${color}` : undefined }}>
    <Icon className={size === "lg" ? "size-6" : "size-5"} aria-hidden="true" />
  </span>
}

function Stat({ icon, color, value, label, index }: { icon: LucideIcon; color: string; value: number; label: string; index: number }) {
  return <div style={{ "--i": index } as CSSProperties} className="fx-rise fx-spot flex flex-col items-start gap-2 rounded-2xl border bg-card p-3 sm:flex-row sm:items-center sm:gap-3 sm:p-4">
    <IconBubble icon={icon} color={color} size="lg" glow={value > 0} />
    <div className="min-w-0">
      <CountUp value={value} className="block text-3xl font-semibold leading-none tabular-nums" />
      <p className="mt-1 text-[11px] leading-tight text-muted-foreground sm:text-xs">{label}</p>
    </div>
  </div>
}

function Toggle({ on, busy, onChange, label, color }: { on: boolean; busy: boolean; onChange: () => void; label: string; color: string }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={busy} onClick={onChange}
    className="relative h-7 w-12 shrink-0 rounded-full transition-colors disabled:opacity-60" style={{ background: on ? color : "var(--muted)" }}>
    <span className={cn("absolute top-1 grid size-5 place-items-center rounded-full bg-white shadow transition-all", on ? "left-6" : "left-1")}>
      {busy ? <LoaderCircle className="size-3 animate-spin text-neutral-500" aria-hidden="true" /> : null}
    </span>
  </button>
}

function RoutineCard({ routine, flow, index, onSaved }: { routine: typeof ROUTINES[number]; flow?: ServerFlow; index: number; onSaved: (flow: ServerFlow) => void }) {
  const ref = useRef<HTMLLIElement>(null)
  const drafts = flow?.nodes.find((node) => node.type === "crm.drafts")
  const schedule = flow?.nodes.find((node) => node.type === "trigger.schedule")
  const [time, setTime] = useState(String(schedule?.config.time ?? "09:00"))
  const [limit, setLimit] = useState(Number(drafts?.config.limit ?? 10))
  const [link, setLink] = useState(String(drafts?.config.link ?? ""))
  const [askLink, setAskLink] = useState(false)
  const needsLink = routine.kind === "review"
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const on = Boolean(flow?.enabled)

  async function save(enabled: boolean, next: { time?: string; limit?: number; link?: string } = {}) {
    const reviewLink = (next.link ?? link).trim()
    if (needsLink && enabled && !/^https:\/\/\S{8,}$/.test(reviewLink)) { setAskLink(true); setError(reviewLink ? "Use o link completo, começando com https://" : ""); return }
    setBusy(true); setError("")
    try {
      onSaved(await saveServerFlow(routineFlow(routine.kind, { time: next.time ?? time, limit: next.limit ?? limit, link: needsLink ? reviewLink : undefined }), enabled))
      if (enabled && !on) burst(ref.current, routine.color, 18)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível salvar.")
    } finally { setBusy(false) }
  }

  const select = "h-7 rounded-lg border-0 bg-background/70 px-1.5 text-xs font-medium text-foreground outline-none"
  return <li ref={ref} style={{ "--i": index, borderColor: on ? `color-mix(in oklab, ${routine.color} 45%, transparent)` : undefined,
    background: on ? `linear-gradient(160deg, color-mix(in oklab, ${routine.color} 12%, transparent), transparent 70%)` : undefined } as CSSProperties}
    className={cn("fx-rise relative flex flex-col gap-4 rounded-2xl border bg-card p-4 transition-colors", !on && "opacity-80")}>
    <div className="flex items-center gap-3">
      <IconBubble icon={routine.icon} color={on ? routine.color : "#94a3b8"} glow={on} />
      <div className="min-w-0 flex-1">
        <p className="font-semibold leading-tight">{routine.title}</p>
        <p className="text-xs text-muted-foreground">{routine.hint}</p>
      </div>
      <Toggle on={on} busy={busy} color={routine.color} label={`${on ? "Desligar" : "Ligar"} ${routine.title}`} onChange={() => void save(!on)} />
    </div>
    {on ? <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
      <Clock3 className="size-3.5" aria-hidden="true" />
      <select aria-label="Horário" value={time} disabled={busy} className={select}
        onChange={(event) => { setTime(event.target.value); void save(true, { time: event.target.value }) }}>{TIMES.map((item) => <option key={item}>{item}</option>)}</select>
      <span aria-hidden="true">·</span>
      <select aria-label="Quantas mensagens" value={limit} disabled={busy} className={select}
        onChange={(event) => { setLimit(Number(event.target.value)); void save(true, { limit: Number(event.target.value) }) }}>{[5, 10, 20].map((item) => <option key={item} value={item}>{item} msgs</option>)}</select>
      <span className="ml-auto">dias úteis</span>
    </div> : askLink ? null : <p className="text-xs text-muted-foreground">Desligada</p>}
    {needsLink && (on || askLink) ? <form className="flex gap-1.5" onSubmit={(event) => { event.preventDefault(); void save(true, { link }) }}>
      <input value={link} onChange={(event) => setLink(event.target.value.slice(0, 300))} inputMode="url" aria-label="Link de avaliação do Google"
        placeholder="Link de avaliação do Google" className="h-8 min-w-0 flex-1 rounded-lg border bg-background/70 px-2.5 text-xs outline-none focus:border-yellow-400/60" />
      {!on || link.trim() !== String(drafts?.config.link ?? "") ? <Button type="submit" size="sm" className="h-8" disabled={busy}>{on ? "Salvar" : "Ligar"}</Button> : null}
    </form> : null}
    {needsLink && askLink && !on ? <p className="text-[11px] text-muted-foreground">Google Perfil da Empresa → Pedir avaliações → copiar link</p> : null}
    {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
  </li>
}

const NEW_LEADS_ID = "rotina-new-leads"
const WEEKDAYS: [string, string][] = [["1", "segunda"], ["2", "terça"], ["3", "quarta"], ["4", "quinta"], ["5", "sexta"]]
type LeadSearch = { query: string; location: string; limit: number; weekday: string; market: string; sources: string }

function newLeadsFlow(search: LeadSearch): Workflow {
  return { id: NEW_LEADS_ID, name: "Rotina: Leads novos", updatedAt: Date.now(), edges: [{ id: "e1", from: "start", to: "hunt" }], nodes: [
    { id: "start", type: "trigger.schedule", x: 40, y: 40, config: { cadence: "weekly", weekday: search.weekday, time: "07:00" } },
    { id: "hunt", type: "hunter.search", x: 340, y: 40, config: { query: search.query, location: search.location, limit: search.limit, market: search.market, sources: search.sources } },
  ] }
}

/** Leads novos toda semana: Kiara searches the client's niche and city by herself; verified leads land in the CRM. */
function NewLeadsRoutine({ flow, onSaved, preview }: { flow?: ServerFlow; onSaved: (flow: ServerFlow) => void; preview?: boolean }) {
  const ref = useRef<HTMLElement>(null)
  const hunt = flow?.nodes.find((node) => node.type === "hunter.search")
  const schedule = flow?.nodes.find((node) => node.type === "trigger.schedule")
  const [search, setSearch] = useState<LeadSearch>({
    query: String(hunt?.config.query ?? ""), location: String(hunt?.config.location ?? ""), limit: Number(hunt?.config.limit ?? 20),
    weekday: String(schedule?.config.weekday ?? "1"), market: String(hunt?.config.market ?? "b2b"), sources: String(hunt?.config.sources ?? "google_maps,web"),
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const on = Boolean(flow?.enabled)
  const color = "#22d3ee"

  // A first time: start from the last search the client made by hand.
  useEffect(() => {
    if (hunt || preview) return
    let alive = true
    call<{ items: { query: string; location: string | null; market: string; sources: string[] }[] }>("/api/hunter/searches").then((data) => {
      const last = data.items.find((item) => item.query && !item.query.startsWith("Perfis"))
      if (alive && last) setSearch((current) => current.query ? current : { ...current, query: last.query, location: last.location ?? "", market: last.market,
        sources: last.sources.filter((source) => ["google_maps", "web", "instagram", "facebook"].includes(source)).join(",") || current.sources })
    }).catch(() => undefined)
    return () => { alive = false }
  }, [hunt, preview])

  async function save(enabled: boolean, next: Partial<LeadSearch> = {}) {
    const value = { ...search, ...next }
    if (enabled && value.query.trim().length < 2) { setError("Diga o que buscar, por exemplo: dentistas."); return }
    setBusy(true); setError("")
    try {
      onSaved(await saveServerFlow(newLeadsFlow({ ...value, query: value.query.trim(), location: value.location.trim() }), enabled))
      if (enabled && !on) burst(ref.current, color, 18)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível salvar.")
    } finally { setBusy(false) }
  }

  const input = "h-10 w-full min-w-0 shrink-0 rounded-xl border bg-background/70 px-3 text-sm outline-none focus:border-cyan-400/60 sm:flex-1"
  const select = "h-8 rounded-lg border-0 bg-background/70 px-1.5 text-xs font-medium text-foreground outline-none"
  const changed = hunt && (search.query.trim() !== String(hunt.config.query ?? "") || search.location.trim() !== String(hunt.config.location ?? ""))
  return <section ref={ref} aria-labelledby="leads-novos" className="relative overflow-hidden rounded-2xl border bg-card p-5"
    style={{ borderColor: on ? `color-mix(in oklab, ${color} 45%, transparent)` : undefined,
      background: `radial-gradient(600px circle at 100% 0%, color-mix(in oklab, ${color} ${on ? 16 : 8}%, transparent), transparent 60%)` }}>
    <div className="flex items-center gap-3">
      <IconBubble icon={Radar} color={on ? color : "#94a3b8"} size="lg" glow={on} />
      <div className="min-w-0 flex-1">
        <h2 id="leads-novos" className="text-lg font-semibold leading-tight">Leads novos toda semana</h2>
        <p className="text-xs text-muted-foreground">{on ? `Toda ${WEEKDAYS.find(([day]) => day === search.weekday)?.[1] ?? "semana"} os leads verificados entram no CRM e você recebe um aviso` : "A Kiara busca sozinha e coloca no seu CRM"}</p>
      </div>
      <Toggle on={on} busy={busy} color={color} label={`${on ? "Desligar" : "Ligar"} Leads novos toda semana`} onChange={() => void save(!on)} />
    </div>
    <form className="mt-4 flex flex-col gap-2 sm:flex-row" onSubmit={(event) => { event.preventDefault(); void save(true) }}>
      <input value={search.query} onChange={(event) => setSearch({ ...search, query: event.target.value.slice(0, 120) })} aria-label="O que buscar" placeholder="O que buscar (ex.: dentistas)" className={input} />
      <div className="relative flex min-w-0 sm:flex-1">
        <MapPin className="pointer-events-none absolute left-3 top-3 size-4 text-muted-foreground" aria-hidden="true" />
        <input value={search.location} onChange={(event) => setSearch({ ...search, location: event.target.value.slice(0, 120) })} aria-label="Cidade" placeholder="Cidade (ex.: Campinas, SP)" className={cn(input, "pl-9")} />
      </div>
      {!on || changed ? <Button type="submit" disabled={busy} className="h-10 bg-cyan-500 px-4 font-semibold text-cyan-950 hover:bg-cyan-400">{busy ? <LoaderCircle className="animate-spin" /> : null}{on ? "Salvar" : "Ligar"}</Button> : null}
    </form>
    {on ? <div className="mt-3 flex items-center gap-1.5 text-xs text-muted-foreground">
      <Clock3 className="size-3.5" aria-hidden="true" />
      <select aria-label="Dia da busca" value={search.weekday} disabled={busy} className={select}
        onChange={(event) => { setSearch({ ...search, weekday: event.target.value }); void save(true, { weekday: event.target.value }) }}>{WEEKDAYS.map(([day, label]) => <option key={day} value={day}>{label}</option>)}</select>
      <span aria-hidden="true">·</span>
      <select aria-label="Quantos leads" value={search.limit} disabled={busy} className={select}
        onChange={(event) => { setSearch({ ...search, limit: Number(event.target.value) }); void save(true, { limit: Number(event.target.value) }) }}>{[10, 20, 30].map((item) => <option key={item} value={item}>até {item} leads</option>)}</select>
      <span className="ml-auto">conta no limite do plano</span>
    </div> : null}
    {error ? <p role="alert" className="mt-2 text-xs text-destructive">{error}</p> : null}
  </section>
}

function ReadyMessage({ item, index, onDone }: { item: ActionRequest; index: number; onDone: (id: string) => void }) {
  const ref = useRef<HTMLLIElement>(null)
  const [text, setText] = useState(String(item.payload.text ?? ""))
  const [editing, setEditing] = useState(false)
  const [opened, setOpened] = useState(false)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const name = String(item.payload.lead ?? "Lead")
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
      if (decision === "done") burst(ref.current, "#34d399", 22)
      setTimeout(() => onDone(item.id), decision === "done" ? 350 : 0)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível registrar.")
      setBusy("")
    }
  }

  return <li ref={ref} style={{ "--i": index } as CSSProperties} className="fx-rise flex flex-col gap-3 rounded-2xl border bg-card p-4">
    <div className="flex items-center gap-3">
      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-emerald-500/15 text-sm font-semibold text-emerald-300">{initials(name)}</span>
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{name}</p>
        <p className="truncate text-xs text-muted-foreground">{String(item.payload.motivo ?? "")}</p>
      </div>
      <button type="button" onClick={() => setEditing((value) => !value)} aria-label={editing ? "Fechar edição" : "Editar mensagem"}
        className="grid size-8 place-items-center rounded-full text-muted-foreground hover:bg-muted hover:text-foreground">
        {editing ? <Check className="size-4" /> : <Pencil className="size-4" />}
      </button>
    </div>
    {editing ? <Textarea value={text} autoFocus onChange={(event) => setText(event.target.value.slice(0, 1500))} rows={4} aria-label={`Mensagem para ${name}`} />
      : <p className="relative ml-2 whitespace-pre-line rounded-2xl rounded-tl-sm bg-emerald-900/35 px-3.5 py-2.5 text-sm leading-relaxed text-emerald-50/90 ring-1 ring-emerald-400/15">{text}</p>}
    <div className="mt-auto flex items-center gap-2">
      {link && !opened ? <Button asChild className="h-10 flex-1 bg-emerald-500 font-semibold text-emerald-950 hover:bg-emerald-400">
        <a href={link} target="_blank" rel="noopener noreferrer" onClick={() => setOpened(true)}><MessageCircle aria-hidden="true" />Enviar no WhatsApp</a>
      </Button> : <Button className="h-10 flex-1 font-semibold" disabled={Boolean(busy)} onClick={() => void decide("done")}>
        {busy === "done" ? <LoaderCircle className="animate-spin" /> : <CheckCheck />}{link ? "Enviei" : "Já enviei"}
      </Button>}
      {!link ? <Button asChild variant="outline" className="h-10"><a href={`tel:${String(item.payload.to ?? "").replace(/[^\d+]/g, "")}`}><Phone aria-hidden="true" />Ligar</a></Button> : null}
      <Button variant="ghost" size="icon" className="size-10 text-muted-foreground" disabled={Boolean(busy)} onClick={() => void decide("reject")} aria-label={`Descartar mensagem para ${name}`}><X /></Button>
    </div>
    {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
  </li>
}

function CustomersMessage({ onQueued }: { onQueued: () => void }) {
  const ref = useRef<HTMLElement>(null)
  const [audience, setAudience] = useState<Audience>("won")
  const [note, setNote] = useState("")
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null)

  async function prepare() {
    setBusy(true); setStatus(null)
    try {
      const flow = routineFlow("customers", { limit: 20, audience, note: note.trim() })
      await saveServerFlow(flow, false)
      await runOnServer(flow.id)
      burst(ref.current, "#a78bfa", 20)
      setStatus({ ok: true, text: "Escrevendo… aparecem em Prontas em até 2 min." })
      setNote("")
      onQueued()
    } catch (cause) {
      setStatus({ ok: false, text: cause instanceof Error ? cause.message : "Não foi possível preparar agora." })
    } finally { setBusy(false) }
  }

  return <section ref={ref} aria-labelledby="clientes" className="relative overflow-hidden rounded-2xl border bg-card p-5"
    style={{ background: "radial-gradient(600px circle at 0% 0%, color-mix(in oklab, #a78bfa 16%, transparent), transparent 60%)" }}>
    <div className="flex items-center gap-3">
      <IconBubble icon={Sparkles} color="#a78bfa" size="lg" glow />
      <div>
        <h2 id="clientes" className="text-lg font-semibold leading-tight">Falar com seus clientes</h2>
        <p className="text-xs text-muted-foreground">Uma mensagem pessoal para cada um</p>
      </div>
    </div>
    <div className="mt-4 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Para quem">
      {AUDIENCES.map(({ id, label, icon: Icon }) => <button key={id} type="button" role="radio" aria-checked={audience === id} onClick={() => setAudience(id)}
        className={cn("flex flex-col items-center gap-1 rounded-xl border py-3 text-xs font-medium transition-all",
          audience === id ? "border-violet-400/60 bg-violet-400/15 text-foreground shadow-[0_0_24px_-10px_#a78bfa]" : "text-muted-foreground hover:bg-muted/40 hover:text-foreground")}>
        <Icon className="size-5" aria-hidden="true" />{label}
      </button>)}
    </div>
    <form className="mt-3 flex gap-2" onSubmit={(event) => { event.preventDefault(); void prepare() }}>
      <input value={note} onChange={(event) => setNote(event.target.value.slice(0, 500))} aria-label="Assunto da mensagem"
        placeholder="Assunto (ex.: 10% off até sexta) ou deixe vazio" className="h-11 min-w-0 flex-1 rounded-xl border bg-background/70 px-3 text-sm outline-none focus:border-violet-400/60" />
      <Button type="submit" disabled={busy} className="h-11 bg-violet-500 px-4 font-semibold text-white hover:bg-violet-400">
        {busy ? <LoaderCircle className="animate-spin" /> : <Zap />}<span className="hidden sm:inline">Preparar</span>
      </Button>
    </form>
    {status ? <p role="status" className={cn("mt-2 text-xs", status.ok ? "text-violet-300" : "text-destructive")}>{status.text}</p> : null}
  </section>
}

/** Rotinas: what Kiara does every day with the leads, in plain switches. Messages are always sent by the person. */
export function Routines({ entries, hasWhatsApp, preview }: { entries: PipelineEntry[]; hasWhatsApp: boolean; preview?: { flows: ServerFlow[]; ready: ActionRequest[] } }) {
  const [flows, setFlows] = useState<ServerFlow[] | null>(preview?.flows ?? null)
  const [ready, setReady] = useState<ActionRequest[] | null>(preview?.ready ?? null)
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
    if (preview) return
    listServerFlows().then(setFlows).catch(() => { setFlows([]); setLoadError("Não foi possível carregar as rotinas. Atualize a página.") })
    call<{ items: ActionRequest[] }>("/api/approvals?status=pending")
      .then((data) => setReady(data.items.filter((item) => item.kind === "whatsapp" && item.status === "pending")))
      .catch(() => setReady([]))
  }, [preview])

  function queued() {
    // The server writes the messages within a minute or two: look again a few times.
    for (const delay of [30_000, 70_000, 120_000]) setTimeout(() => void loadReady(), delay)
  }

  const understood = entries
    .filter((entry) => entry.qualification && entry.qualification.temperature !== "unknown")
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    .slice(0, 9)
  const hot = understood.filter((entry) => entry.qualification?.temperature === "hot").length
  const active = flows ? ROUTINES.filter((routine) => flows.find((flow) => flow.id === routineId(routine.kind))?.enabled).length : 0

  return <div className="space-y-8">
    <div className="grid grid-cols-3 gap-3">
      <Stat index={0} icon={MessageCircle} color="#34d399" value={ready?.length ?? 0} label="prontas para enviar" />
      <Stat index={1} icon={Flame} color="#fb7185" value={hot} label="leads quentes" />
      <Stat index={2} icon={Zap} color="#a78bfa" value={active} label="rotinas ligadas" />
    </div>

    {flows === null ? <div className="fx-skeleton h-40 rounded-2xl" /> : <NewLeadsRoutine flow={flows.find((flow) => flow.id === NEW_LEADS_ID)} preview={Boolean(preview)}
      onSaved={(saved) => setFlows((current) => [...(current ?? []).filter((flow) => flow.id !== saved.id), saved])} />}

    <section className="space-y-3" aria-labelledby="automaticas">
      <h2 id="automaticas" className="text-lg font-semibold">Piloto automático</h2>
      {flows === null ? <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((key) => <div key={key} className="fx-skeleton h-28 rounded-2xl" />)}</div>
        : <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          {ROUTINES.map((routine, index) => <RoutineCard key={routine.kind} routine={routine} index={index} flow={flows.find((flow) => flow.id === routineId(routine.kind))}
            onSaved={(saved) => setFlows((current) => [...(current ?? []).filter((flow) => flow.id !== saved.id), saved])} />)}
        </ul>}
      {loadError ? <p role="alert" className="text-sm text-destructive">{loadError}</p> : null}
    </section>

    <section className="space-y-3" aria-labelledby="prontas">
      <div className="flex items-center gap-2">
        <h2 id="prontas" className="text-lg font-semibold">Prontas para enviar</h2>
        {ready?.length ? <span className="rounded-full bg-emerald-500 px-2 text-xs font-bold text-emerald-950">{ready.length}</span> : null}
        <Button size="icon" variant="ghost" className="ml-auto size-8 text-muted-foreground" onClick={refresh} disabled={refreshing} aria-label="Atualizar"><RefreshCw className={cn(refreshing && "animate-spin")} /></Button>
      </div>
      {ready === null ? <div className="grid gap-3 md:grid-cols-2">{[0, 1].map((key) => <div key={key} className="fx-skeleton h-40 rounded-2xl" />)}</div>
        : ready.length ? <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{ready.map((item, index) => <ReadyMessage key={item.id} item={item} index={index}
          onDone={(id) => setReady((current) => (current ?? []).filter((other) => other.id !== id))} />)}</ul>
        : <div className="flex items-center gap-3 rounded-2xl border border-dashed p-5">
          <IconBubble icon={CheckCheck} color="#34d399" />
          <div><p className="font-medium">Tudo em dia</p><p className="text-xs text-muted-foreground">Novas mensagens chegam aqui no horário das rotinas</p></div>
        </div>}
    </section>

    <section className="space-y-3" aria-labelledby="entendeu">
      <h2 id="entendeu" className="text-lg font-semibold">Quem respondeu no WhatsApp</h2>
      {understood.length ? <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{understood.map((entry, index) => {
        const info = TEMPERATURE[entry.qualification!.temperature] ?? TEMPERATURE.cold
        const Icon = info.icon
        return <li key={entry.id} style={{ "--i": index } as CSSProperties} className={cn("fx-rise overflow-hidden rounded-2xl border bg-card p-4", info.fx)}>
          <div className="flex items-center gap-2">
            <p className="min-w-0 flex-1 truncate font-medium">{leadDisplayName(entry.consumer)}</p>
            <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold"
              style={{ color: info.color, background: `color-mix(in oklab, ${info.color} 15%, transparent)` }}><Icon className="size-3.5" aria-hidden="true" />{info.label}</span>
          </div>
          <p className="mt-1.5 line-clamp-2 text-sm text-muted-foreground">{entry.qualification!.recommendation || entry.qualification!.reasons?.[0] || "Conversa lida"}</p>
        </li>
      })}</ul>
        : <div className="flex items-center gap-3 rounded-2xl border border-dashed p-5">
          <IconBubble icon={MessageCircle} color="#94a3b8" />
          <div className="min-w-0 flex-1"><p className="font-medium">Ninguém respondeu ainda</p><p className="text-xs text-muted-foreground">A Kiara lê cada resposta e diz quem está quente</p></div>
          {hasWhatsApp ? <Button asChild size="sm" variant="outline"><Link href="/app/whatsapp/config">Conectar</Link></Button> : null}
        </div>}
    </section>

    <CustomersMessage onQueued={queued} />
    <p className="flex items-center justify-center gap-1.5 pb-20 text-center text-xs text-muted-foreground md:pb-0"><Send className="size-3.5" aria-hidden="true" />Nada sai sem você: toda mensagem é enviada do seu WhatsApp</p>
  </div>
}
