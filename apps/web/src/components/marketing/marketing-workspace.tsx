"use client"

import { useCallback, useEffect, useMemo, useState, type CSSProperties } from "react"
import {
  AlertTriangle, AtSign, Bot, CalendarCheck, CalendarClock, CheckCircle2, ChevronLeft, ChevronRight, Columns3, LoaderCircle, Megaphone, Plus,
  RefreshCw, Save, Send, SlidersHorizontal, Sparkles, Trash2, type LucideIcon,
} from "lucide-react"
import { PageHeader } from "@/components/app-shell/page-header"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import { PushToggle } from "@/components/marketing/push-toggle"
import { CaptionButton, PublishingSection, PublishStatusPill, type PublishForm } from "@/components/marketing/publishing-panel"
import { AutomationPanel, AutopilotTab, SocialTab } from "@/components/marketing/client-automation"
import { MonthPackDialog } from "@/components/marketing/month-pack"
import { InsightsCard } from "@/components/marketing/insights-card"
import { CountUp } from "@/components/fx/fx"
import {
  addDays, CHANNELS, DEFAULT_AUTOPILOT, DELIVERABLE_KIND, DELIVERABLE_STATUS, formatDate, fromLocalInput, isLate, toLocalInput,
  monthGrid, monthLabel, shiftMonth, todayIso,
  type AgencyClient, type AutopilotSettings, type ContentPlan, type PlanPost, type Deliverable, type DeliverableKind, type DeliverableStatus, type MarketingData,
} from "@/lib/marketing"

export type MarketingView = "posts" | "automation"

const selectClass = "h-8 w-full rounded-lg border border-input bg-background px-2.5 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm dark:bg-input/30"

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/marketing${path}`, {
    ...init, headers: init?.body ? { "Content-Type": "application/json" } : undefined, cache: "no-store",
  })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(body?.error?.message || "Não foi possível concluir agora. Tente de novo em instantes.")
  return body as T
}

/**
 * KIARA Marketing: the marketing of the company that uses Kiara (its own brand, posts, calendar and automation).
 * The API keeps one marketing "client" row per workspace as the brand and creates it on first load.
 */
export function MarketingWorkspace({ view, admin = false }: { view: MarketingView; admin?: boolean }) {
  const [data, setData] = useState<MarketingData | null>(null)
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(true)
  const [postForm, setPostForm] = useState<Partial<Deliverable> | null>(null)
  const [planOpen, setPlanOpen] = useState(false)
  const [packOpen, setPackOpen] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try { setData(await call<MarketingData>("")); setError("") }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível carregar.") }
    finally { setLoading(false) }
  }, [])

  // eslint-disable-next-line react-hooks/set-state-in-effect -- first load of the module's data
  useEffect(() => { void load() }, [load])

  async function quickStatus(item: Deliverable, status: DeliverableStatus) {
    setData((current) => current && { ...current, deliverables: current.deliverables.map((entry) => entry.id === item.id ? { ...entry, status } : entry) })
    try { await call(`/deliverables/${item.id}`, { method: "PUT", body: JSON.stringify({ ...item, status }) }); void load() }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível mudar a etapa."); void load() }
  }

  const brand = data?.clients[0]
  const header = {
    posts: { title: brand ? `Marketing · ${brand.name}` : "Seu marketing", description: "Toque num dia para criar um post." },
    automation: { title: "Automação", description: "Conte sobre a sua marca e deixe a Kiara planejar, criar e publicar os posts por você." },
  }[view]

  const actions = <>
    <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading} aria-label="Atualizar">{loading ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}</Button>
    {view === "posts" ? <Button size="sm" variant="outline" onClick={() => setPackOpen(true)} disabled={!brand}><CalendarCheck />Agendar o mês</Button> : null}
    {view !== "automation" ? <Button size="sm" variant="outline" onClick={() => setPlanOpen(true)} disabled={!brand}><Sparkles />Mês com IA</Button> : null}
    {view !== "automation" ? <Button size="sm" onClick={() => setPostForm({})} disabled={!brand}><Plus />Novo post</Button> : null}
  </>

  return <div className="mx-auto w-full max-w-6xl space-y-6">
    <PageHeader eyebrow="KIARA Marketing" title={header.title} description={header.description} actions={actions} />
    {error ? <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}
    {!data || !brand ? (loading ? <LoadingCards /> : null) : view === "posts"
      ? <Posts data={data} brand={brand} onEdit={setPostForm} onNew={(day) => setPostForm(day ? { due_date: day } : {})} onStatus={quickStatus} onChanged={() => void load()} />
      : <div className="space-y-4"><BrandCard key={brand.id} brand={brand} onSaved={() => void load()} /><AutomationPanel client={brand} admin={admin} onChanged={() => void load()} /></div>}
    {packOpen && brand && data ? <MonthPackDialog items={data.deliverables} brand={brand} onClose={() => setPackOpen(false)} onSaved={() => void load()} /> : null}
    {planOpen && brand ? <ContentPlanDialog brand={brand} onClose={() => setPlanOpen(false)} onSaved={() => { setPlanOpen(false); void load() }} /> : null}
    {postForm && brand ? <DeliverableDialog item={postForm} brand={brand} onClose={() => setPostForm(null)} onSaved={() => { setPostForm(null); void load() }} /> : null}
  </div>
}

function LoadingCards() {
  return <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((index) => <div key={index} className="h-24 animate-pulse rounded-2xl border bg-muted/20" />)}</div>
}

function IconBubble({ icon: Icon, color, glow = false, className }: { icon: LucideIcon; color: string; glow?: boolean; className?: string }) {
  return <span className={cn("grid size-10 shrink-0 place-items-center rounded-2xl", className)}
    style={{ background: `color-mix(in oklab, ${color} 18%, transparent)`, color, boxShadow: glow ? `0 0 28px -6px ${color}` : undefined }}>
    <Icon className="size-5" aria-hidden="true" />
  </span>
}

function Switch({ on, busy, onChange, label }: { on: boolean; busy: boolean; onChange: () => void; label: string }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={busy} onClick={onChange}
    className={cn("relative h-7 w-12 shrink-0 rounded-full transition-colors disabled:opacity-60", on ? "bg-emerald-400" : "bg-muted")}>
    <span className={cn("absolute top-1 grid size-5 place-items-center rounded-full bg-white shadow transition-all", on ? "left-6" : "left-1")}>
      {busy ? <LoaderCircle className="size-3 animate-spin text-neutral-500" aria-hidden="true" /> : null}
    </span>
  </button>
}

/** One line: autopilot on/off, with its settings and the Instagram/Facebook accounts one tap away. */
function AutopilotBar({ brand, onChanged }: { brand: AgencyClient; onChanged: () => void }) {
  const stored = brand.autopilot ?? {}
  const on = Boolean(stored.enabled)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  // Accounts ask Meta: mounted only when opened, so the screen opens fast.
  const [open, setOpen] = useState<"settings" | "accounts" | null>(null)
  const settings: AutopilotSettings = { ...DEFAULT_AUTOPILOT, ...Object.fromEntries(Object.entries(stored).filter(([key]) => key in DEFAULT_AUTOPILOT)) }

  async function toggle() {
    setBusy(true); setError("")
    try { await call(`/clients/${brand.id}/autopilot`, { method: "PUT", body: JSON.stringify({ ...settings, enabled: !on }) }); onChanged() }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível salvar.") } finally { setBusy(false) }
  }

  const tab = (key: "settings" | "accounts", label: string, Icon: LucideIcon) => <Button type="button" size="sm" variant={open === key ? "secondary" : "ghost"} aria-expanded={open === key} aria-label={label}
    onClick={() => setOpen(open === key ? null : key)}><Icon /><span className="hidden sm:inline">{label}</span></Button>

  return <section data-tour="autopilot" className={cn("rounded-2xl border p-3 transition-colors", on ? "border-emerald-400/30" : "bg-card/60")}
    style={on ? { background: "linear-gradient(120deg, color-mix(in oklab, #34d399 12%, transparent), transparent 70%)" } : undefined}>
    <div className="flex flex-wrap items-center gap-3">
      <IconBubble icon={Bot} color={on ? "#34d399" : "#94a3b8"} glow={on} />
      <div className="min-w-0 flex-1">
        <p className="font-semibold leading-tight">Piloto automático</p>
        <p className="text-xs text-muted-foreground">{on ? `${settings.posts_per_week} por semana · ${settings.publish_time}` : "Desligado"}</p>
      </div>
      <div className="flex items-center gap-1">
        {tab("settings", "Ajustar", SlidersHorizontal)}
        {tab("accounts", "Contas", AtSign)}
      </div>
      <Switch on={on} busy={busy} onChange={() => void toggle()} label={on ? "Desligar o piloto automático" : "Ligar o piloto automático"} />
    </div>
    {error ? <p role="alert" className="mt-2 text-sm text-destructive">{error}</p> : null}
    {open === "settings" ? <div className="mt-3 border-t pt-3"><AutopilotTab key={String(on)} client={brand} onChanged={onChanged} /></div> : null}
    {open === "accounts" ? <div className="mt-3 border-t pt-3"><SocialTab client={brand} onChanged={onChanged} /></div> : null}
  </section>
}

type Focus = "week" | "ready" | "review" | "late"

const FOCUS: { key: Focus; label: string; icon: LucideIcon; color: string; empty: string }[] = [
  { key: "week", label: "Próximos 7 dias", icon: CalendarClock, color: "#38bdf8", empty: "Semana livre. Toque num dia para criar." },
  { key: "ready", label: "Prontos", icon: Send, color: "#e879f9", empty: "Nada esperando você postar." },
  { key: "review", label: "Revisar", icon: CheckCircle2, color: "#fbbf24", empty: "Nada para revisar." },
  { key: "late", label: "Atrasados", icon: AlertTriangle, color: "#fb7185", empty: "Nada atrasado." },
]

const dayLabel = (day: string) => new Date(`${day}T12:00:00`).toLocaleDateString("pt-BR", { weekday: "short", day: "numeric", month: "short" })

function PostRow({ item, today, onOpen }: { item: Deliverable; today: string; onOpen: (item: Deliverable) => void }) {
  const late = isLate(item, today)
  return <li><button type="button" onClick={() => onOpen(item)} className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-muted/40">
    <span className={cn("size-2 shrink-0 rounded-full", STATUS_DOT[item.status])} aria-hidden="true" />
    <span className="min-w-0 flex-1">
      <span className="block truncate text-sm font-medium">{item.title}</span>
      <span className={cn("block text-xs text-muted-foreground", late && "text-red-300")}>{item.due_date ? dayLabel(item.due_date) : "Sem data"}{item.channel ? ` · ${item.channel}` : ""}</span>
    </span>
  </button></li>
}

/** The company's own brand: what the AI needs to plan, write and design in its voice. */
function BrandCard({ brand, onSaved }: { brand: AgencyClient; onSaved: () => void }) {
  const [form, setForm] = useState({ name: brand.name, segment: brand.segment, goals: brand.goals, notes: brand.notes })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [saved, setSaved] = useState(false)
  const set = (key: keyof typeof form, value: string) => { setSaved(false); setForm((current) => ({ ...current, [key]: value })) }

  async function save(event: React.FormEvent) {
    event.preventDefault()
    if (!form.name.trim()) return setError("Informe o nome da marca.")
    setBusy(true); setError("")
    try {
      await call(`/clients/${brand.id}`, { method: "PUT", body: JSON.stringify({
        ...form, services: brand.services, status: "active", contact_name: brand.contact_name, contact_phone: brand.contact_phone,
        contact_email: brand.contact_email, monthly_fee_cents: brand.monthly_fee_cents, renewal_date: brand.renewal_date,
      }) })
      setSaved(true); onSaved()
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível salvar.") } finally { setBusy(false) }
  }

  return <form onSubmit={save} className="grid gap-4 rounded-2xl border bg-card/60 p-4 sm:grid-cols-2">
    <div className="sm:col-span-2"><h2 className="flex items-center gap-2 text-sm font-semibold"><Megaphone className="size-4 text-primary" aria-hidden="true" />Sua marca</h2>
      <p className="text-xs text-muted-foreground">A Kiara usa isto em tudo que cria: calendário, legendas, artes, plano de marketing e relatório.</p></div>
    <Field label="Nome da marca" htmlFor="br-name"><Input id="br-name" value={form.name} onChange={(event) => set("name", event.target.value)} maxLength={120} required /></Field>
    <Field label="Segmento" htmlFor="br-segment"><Input id="br-segment" value={form.segment} onChange={(event) => set("segment", event.target.value)} maxLength={80} placeholder="Ex.: Odontologia, Restaurante, Loja de roupas" /></Field>
    <Field label="Objetivos" htmlFor="br-goals" className="sm:col-span-2"><Textarea id="br-goals" value={form.goals} onChange={(event) => set("goals", event.target.value)} maxLength={2000} rows={2} placeholder="Ex.: 40 pedidos por mês no WhatsApp, lotar a agenda de terça" /></Field>
    <Field label="Tom de voz e observações" htmlFor="br-notes" className="sm:col-span-2"><Textarea id="br-notes" value={form.notes} onChange={(event) => set("notes", event.target.value)} maxLength={4000} rows={2} placeholder="Ex.: próximo e bem-humorado; mostrar a equipe; nunca falar de preço" /></Field>
    {error ? <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p> : null}
    <div className="flex items-center gap-3 sm:col-span-2"><Button type="submit" disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : <Save />}Salvar marca</Button>
      {saved ? <span className="inline-flex items-center gap-1 text-sm text-emerald-300"><CheckCircle2 className="size-4" />Salvo</span> : null}</div>
  </form>
}

const COLUMNS: DeliverableStatus[] = ["todo", "production", "review", "approved", "published"]

type PostsProps = {
  data: MarketingData; brand: AgencyClient; onEdit: (item: Deliverable) => void; onNew: (day?: string) => void
  onStatus: (item: Deliverable, status: DeliverableStatus) => void; onChanged: () => void
}

/** The single Marketing screen: autopilot, the numbers that need attention, a clickable calendar and the lists beside it. */
function Posts({ data, brand, onEdit, onNew, onStatus, onChanged }: PostsProps) {
  const today = todayIso()
  const { deliverables } = data
  const lists: Record<Focus, Deliverable[]> = useMemo(() => ({
    week: deliverables.filter((item) => item.due_date && item.due_date >= today && item.due_date <= addDays(today, 7) && item.status !== "published")
      .sort((a, b) => a.due_date!.localeCompare(b.due_date!)),
    ready: deliverables.filter((item) => item.publish_status === "ready"),
    review: deliverables.filter((item) => item.status === "review"),
    late: deliverables.filter((item) => isLate(item, today)),
  }), [deliverables, today])
  const [focus, setFocus] = useState<Focus>(lists.ready.length ? "ready" : lists.late.length ? "late" : "week")
  const [day, setDay] = useState<string | null>(null)
  const [layout, setLayout] = useState<"board" | "calendar">("calendar")
  const current = FOCUS.find((entry) => entry.key === focus)!
  const dayItems = day ? deliverables.filter((item) => item.due_date === day) : []

  return <div className="space-y-4">
    <AutopilotBar brand={brand} onChanged={onChanged} />
    <div data-tour="marketing-numbers" className="grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-4">
      {FOCUS.map((entry, index) => {
        const count = lists[entry.key].length
        const active = focus === entry.key && !day
        return <button key={entry.key} type="button" aria-pressed={active} onClick={() => { setFocus(entry.key); setDay(null) }}
          style={{ "--i": index, borderColor: active ? `color-mix(in oklab, ${entry.color} 55%, transparent)` : undefined,
            background: active ? `linear-gradient(150deg, color-mix(in oklab, ${entry.color} 14%, transparent), transparent 75%)` : undefined } as CSSProperties}
          className="fx-rise flex items-center gap-3 rounded-2xl border bg-card p-3 text-left transition-colors hover:bg-muted/30 sm:p-4">
          <IconBubble icon={entry.icon} color={count ? entry.color : "#94a3b8"} glow={count > 0 && entry.key !== "week"} />
          <span className="min-w-0">
            <CountUp value={count} className="block text-2xl font-semibold leading-none tabular-nums sm:text-3xl" />
            <span className="mt-1 block truncate text-[11px] text-muted-foreground sm:text-xs">{entry.label}</span>
          </span>
        </button>
      })}
    </div>
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="min-w-0 space-y-3">
        {layout === "calendar"
          ? <CalendarView items={deliverables} today={today} selected={day} onSelect={setDay} onEdit={onEdit} onNew={onNew}
            switcher={<LayoutSwitch layout={layout} onChange={setLayout} />} />
          : <><div className="flex justify-end"><LayoutSwitch layout={layout} onChange={setLayout} /></div><Board items={deliverables} today={today} onEdit={onEdit} onStatus={onStatus} /></>}
      </div>
      <aside className="h-fit rounded-2xl border bg-card/60 p-3 lg:sticky lg:top-4" aria-label={day ? dayLabel(day) : current.label}>
        <div className="mb-2 flex items-center gap-2 px-1">
          <h2 className="flex-1 text-sm font-semibold first-letter:uppercase">{day ? dayLabel(day) : current.label}</h2>
          {day ? <Button size="sm" variant="ghost" onClick={() => setDay(null)}>Voltar</Button> : null}
        </div>
        {day
          ? <>{dayItems.length ? <ul className="space-y-0.5">{dayItems.map((item) => <PostRow key={item.id} item={item} today={today} onOpen={onEdit} />)}</ul> : null}
            <Button className="mt-2 w-full" size="sm" variant="outline" onClick={() => onNew(day)}><Plus />Post neste dia</Button></>
          : lists[focus].length
            ? <>{focus === "ready" ? <p className="mb-1 px-1 text-xs text-muted-foreground">Abra e toque em Compartilhar post.</p> : null}
              <ul className="max-h-[420px] space-y-0.5 overflow-y-auto">{lists[focus].map((item) => <PostRow key={item.id} item={item} today={today} onOpen={onEdit} />)}</ul></>
            : <p className="px-1 py-4 text-center text-sm text-muted-foreground">{current.empty}</p>}
      </aside>
    </div>
    <div className="grid gap-3 lg:grid-cols-2">
      <InsightsCard clientId={brand.id} />
      <PushToggle />
    </div>
  </div>
}

function LayoutSwitch({ layout, onChange }: { layout: "board" | "calendar"; onChange: (layout: "board" | "calendar") => void }) {
  return <div role="group" aria-label="Forma de ver" className="flex rounded-lg border p-0.5">
    {([["calendar", "Calendário", CalendarCheck], ["board", "Quadro", Columns3]] as const).map(([key, label, Icon]) => <button key={key} type="button" aria-pressed={layout === key} onClick={() => onChange(key)}
      className={cn("inline-flex min-h-7 items-center justify-center gap-1.5 rounded-md px-2.5 text-xs font-medium", layout === key ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}>
      <Icon className="size-3.5" aria-hidden="true" /><span className="hidden sm:inline">{label}</span></button>)}
  </div>
}

function Board({ items, today, onEdit, onStatus }: { items: Deliverable[]; today: string; onEdit: (item: Deliverable) => void; onStatus: (item: Deliverable, status: DeliverableStatus) => void }) {
  const [hidePublished, setHidePublished] = useState(true)
  const columns = COLUMNS.filter((status) => !(hidePublished && status === "published"))
  return <div className="space-y-3">
    <label className="flex items-center gap-2 text-sm text-muted-foreground"><input type="checkbox" checked={hidePublished} onChange={(event) => setHidePublished(event.target.checked)} className="size-4 accent-primary" />Esconder publicados</label>
    <div className={cn("grid gap-3 md:grid-cols-2", columns.length === 5 ? "xl:grid-cols-5" : "xl:grid-cols-4")}>
      {columns.map((status) => {
        const shown = items.filter((item) => item.status === status)
        return <section key={status} className="rounded-2xl border bg-muted/10 p-3" aria-label={DELIVERABLE_STATUS[status]}>
          <h2 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground"><span className={cn("size-2 rounded-full", STATUS_DOT[status])} />{DELIVERABLE_STATUS[status]}<span className="ml-auto tabular-nums">{shown.length}</span></h2>
          <ul className="space-y-2">{shown.map((item) => {
            const late = isLate(item, today)
            return <li key={item.id} className={cn("rounded-xl border bg-card p-3", late && "border-red-400/40")}>
              <button type="button" onClick={() => onEdit(item)} className="block w-full text-left">
                <span className="block text-sm font-medium">{item.title}</span>
                <span className={cn("mt-0.5 block text-xs", late ? "text-red-300" : "text-muted-foreground")}>{DELIVERABLE_KIND[item.kind]} · {formatDate(item.due_date)}</span>
                {item.media?.length ? <span className="mt-1.5 flex gap-1">{item.media.slice(0, 4).map((media) => media.type === "image"
                  // eslint-disable-next-line @next/next/no-img-element -- public file in Storage
                  ? <img key={media.url} src={media.url} alt="" className="size-9 rounded-md object-cover" loading="lazy" />
                  : <span key={media.url} className="grid size-9 place-items-center rounded-md bg-muted text-[10px]">vídeo</span>)}</span> : null}
                <PublishStatusPill status={item.publish_status ?? "none"} className="mt-1.5" />
              </button>
              <select aria-label={`Etapa de ${item.title}`} value={item.status} onChange={(event) => onStatus(item, event.target.value as DeliverableStatus)} className={cn(selectClass, "mt-2 h-7 text-xs md:text-xs")}>
                {COLUMNS.map((option) => <option key={option} value={option}>{DELIVERABLE_STATUS[option]}</option>)}
              </select>
            </li>
          })}</ul>
        </section>
      })}
    </div>
  </div>
}

const capitalized = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

const STATUS_DOT: Record<DeliverableStatus, string> = {
  todo: "bg-muted-foreground", production: "bg-sky-400", review: "bg-amber-400", approved: "bg-emerald-400", published: "bg-violet-400",
}

type CalendarProps = {
  items: Deliverable[]; today: string; selected: string | null; onSelect: (day: string | null) => void
  onEdit: (item: Deliverable) => void; onNew: (day?: string) => void; switcher: React.ReactNode
}

/** Month calendar: tap an empty day to create a post on it, tap a post to edit, tap a busy day to see its posts beside. */
function CalendarView({ items, today, selected, onSelect, onEdit, onNew, switcher }: CalendarProps) {
  const [month, setMonth] = useState(today.slice(0, 7))
  const byDay = useMemo(() => {
    const map = new Map<string, Deliverable[]>()
    for (const item of items) if (item.due_date?.startsWith(month)) map.set(item.due_date, [...(map.get(item.due_date) ?? []), item])
    return map
  }, [items, month])
  const monthItems = [...byDay.values()].flat()
  const published = monthItems.filter((item) => item.status === "published").length
  const scheduled = monthItems.filter((item) => item.publish_status === "scheduled" || item.publish_status === "waiting_approval").length
  const undated = items.filter((item) => !item.due_date && item.status !== "published").length

  function open(day: string) {
    if (byDay.get(day)?.length) onSelect(selected === day ? null : day)
    else onNew(day)
  }

  return <section className="overflow-hidden rounded-2xl border bg-card/60" aria-label={`Calendário de ${monthLabel(month)}`}>
    <div className="flex flex-wrap items-center gap-2 border-b p-2.5">
      <Button size="icon" variant="ghost" className="size-8" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Mês anterior"><ChevronLeft /></Button>
      <h2 className="min-w-32 text-center text-sm font-semibold">{capitalized(monthLabel(month))}</h2>
      <Button size="icon" variant="ghost" className="size-8" onClick={() => setMonth(shiftMonth(month, 1))} aria-label="Próximo mês"><ChevronRight /></Button>
      {month !== today.slice(0, 7) ? <Button size="sm" variant="ghost" onClick={() => setMonth(today.slice(0, 7))}>Hoje</Button> : null}
      <p className="hidden text-xs text-muted-foreground md:block"><span className="font-semibold tabular-nums text-foreground">{monthItems.length}</span> posts · {published} publicados · {scheduled} agendados</p>
      <div className="ml-auto">{switcher}</div>
    </div>
    <div className="grid grid-cols-7 text-center text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
      {["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"].map((label) => <div key={label} className="py-2">{label}</div>)}
    </div>
    <div className="grid grid-cols-7 gap-px border-t bg-border/60">
      {monthGrid(month).flat().map((day, index) => {
        if (!day) return <div key={`empty-${index}`} className="min-h-14 bg-background/40 sm:min-h-24" />
        const posts = byDay.get(day) ?? []
        const isToday = day === today
        const past = day < today
        const isSelected = selected === day
        return <div key={day} role="button" tabIndex={0} aria-label={`${dayLabel(day)}: ${posts.length ? `${posts.length} post(s)` : "criar post"}`}
          onClick={() => open(day)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(day) } }}
          className={cn("group relative min-h-14 cursor-pointer bg-background p-1 text-left outline-none transition-colors hover:bg-primary/5 focus-visible:ring-2 focus-visible:ring-ring sm:min-h-24 sm:p-1.5",
            isSelected && "bg-primary/10 ring-1 ring-inset ring-primary/60")}>
          <div className="mb-1 flex items-center justify-between">
            <span className={cn("grid size-6 place-items-center rounded-full text-xs tabular-nums", isToday ? "bg-primary font-bold text-primary-foreground shadow-[0_0_16px_-2px_var(--primary)]" : past ? "text-muted-foreground/60" : "text-muted-foreground")}>{Number(day.slice(8))}</span>
            {!past || isToday ? <button type="button" tabIndex={-1} aria-hidden="true" onClick={(event) => { event.stopPropagation(); onNew(day) }}
              className="hidden size-5 place-items-center rounded-md text-muted-foreground opacity-0 transition-opacity hover:bg-primary hover:text-primary-foreground group-hover:opacity-100 sm:grid"><Plus className="size-3.5" /></button> : null}
          </div>
          {posts.length ? <div className="flex flex-wrap gap-1 px-0.5 sm:hidden">{posts.slice(0, 4).map((item) => <span key={item.id} className={cn("size-1.5 rounded-full", STATUS_DOT[item.status])} />)}</div> : null}
          <ul className="hidden space-y-1 sm:block">{posts.slice(0, 3).map((item) => <li key={item.id}>
            <button type="button" onClick={(event) => { event.stopPropagation(); onEdit(item) }} title={item.title}
              className={cn("flex w-full items-center gap-1.5 rounded-md border border-transparent bg-muted/50 px-1.5 py-1 text-left text-[11px] transition-colors hover:border-primary/40 hover:bg-muted",
                isLate(item, today) && "border-red-400/50", item.status === "published" && "opacity-60")}>
              <span className={cn("size-1.5 shrink-0 rounded-full", STATUS_DOT[item.status])} aria-hidden="true" />
              <span className="min-w-0 truncate font-medium">{item.title}</span>
            </button>
          </li>)}
            {posts.length > 3 ? <li className="px-1.5 text-[10px] text-muted-foreground">+{posts.length - 3}</li> : null}</ul>
        </div>
      })}
    </div>
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t px-3 py-2 text-[11px] text-muted-foreground">
      {COLUMNS.map((status) => <span key={status} className="inline-flex items-center gap-1"><span className={cn("size-2 rounded-full", STATUS_DOT[status])} />{DELIVERABLE_STATUS[status]}</span>)}
      {undated ? <span className="ml-auto">{undated} sem data</span> : null}
    </div>
  </section>
}

function ContentPlanDialog({ brand, onClose, onSaved }: { brand: AgencyClient; onClose: () => void; onSaved: () => void }) {
  const today = todayIso()
  const clientId = brand.id
  const [month, setMonth] = useState(Number(today.slice(8)) >= 20 ? shiftMonth(today.slice(0, 7), 1) : today.slice(0, 7))
  const [perWeek, setPerWeek] = useState(3)
  const [channels, setChannels] = useState<string[]>(["Instagram"])
  const [focus, setFocus] = useState("")
  const [plan, setPlan] = useState<ContentPlan | null>(null)
  const [chosen, setChosen] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState<"plan" | "save" | null>(null)
  const [error, setError] = useState("")
  const months = [0, 1, 2].map((delta) => shiftMonth(today.slice(0, 7), delta))

  async function generate() {
    if (!clientId) return
    setBusy("plan"); setError("")
    try {
      const body = await call<ContentPlan>(`/clients/${clientId}/content-plan`, { method: "POST", body: JSON.stringify({ month, posts_per_week: perWeek, channels, focus }) })
      setPlan(body); setChosen(new Set(body.posts.map((_, index) => index)))
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível montar o calendário.") } finally { setBusy(null) }
  }

  function update(index: number, patch: Partial<PlanPost>) {
    setPlan((current) => current && { ...current, posts: current.posts.map((post, position) => position === index ? { ...post, ...patch } : post) })
  }

  async function accept() {
    if (!plan) return
    const posts = plan.posts.filter((post, index) => chosen.has(index) && post.title.trim())
    if (!posts.length) return setError("Escolha pelo menos um post.")
    setBusy("save"); setError("")
    try { await call(`/clients/${clientId}/content-plan/accept`, { method: "POST", body: JSON.stringify({ posts }) }); onSaved() }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível salvar.") } finally { setBusy(null) }
  }

  return <Dialog open onOpenChange={(open) => { if (!open && busy !== "plan") onClose() }}>
    <DialogContent className="max-h-[94dvh] overflow-y-auto sm:max-w-3xl">
      <DialogHeader><DialogTitle className="flex items-center gap-2"><Sparkles className="size-5 text-primary" aria-hidden="true" />Calendário de conteúdo com IA</DialogTitle>
        <DialogDescription>A Kiara escolhe os dias, considera as datas comemorativas e escreve título, legenda e briefing de cada post. Você revisa antes de ir para o quadro.</DialogDescription></DialogHeader>
      {!plan ? <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Mês" htmlFor="cp-month"><select id="cp-month" value={month} onChange={(event) => setMonth(event.target.value)} className={selectClass}>
          {months.map((entry) => <option key={entry} value={entry}>{capitalized(monthLabel(entry))}</option>)}
        </select></Field>
        <Field label="Posts por semana" htmlFor="cp-week"><select id="cp-week" value={perWeek} onChange={(event) => setPerWeek(Number(event.target.value))} className={selectClass}>
          {[1, 2, 3, 4, 5, 6, 7].map((count) => <option key={count} value={count}>{count} {count === 1 ? "post" : "posts"} por semana</option>)}
        </select></Field>
        <fieldset className="space-y-1.5"><legend className="mb-1.5 text-sm font-medium">Canais</legend>
          <div className="flex flex-wrap gap-1.5">{CHANNELS.slice(0, 6).map((channel) => {
            const on = channels.includes(channel)
            return <button key={channel} type="button" aria-pressed={on} onClick={() => setChannels(on ? channels.filter((item) => item !== channel) : [...channels, channel])}
              className={cn("rounded-full border px-2.5 py-1 text-xs", on ? "border-primary bg-primary/15" : "text-muted-foreground hover:bg-muted/40")}>{channel}</button>
          })}</div>
        </fieldset>
        <Field label="Foco do mês (opcional)" htmlFor="cp-focus" className="sm:col-span-2"><Textarea id="cp-focus" value={focus} onChange={(event) => setFocus(event.target.value)} maxLength={600} rows={2}
          placeholder="Ex.: lançamento do panetone, promoção de Natal, mostrar a equipe" /></Field>
        {!brand.segment && !brand.goals ? <p className="text-xs text-amber-300 sm:col-span-2">Dica: preencha Minha empresa em Configurações para a IA acertar o tom.</p> : null}
        {error ? <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p> : null}
        <DialogFooter className="sm:col-span-2"><Button variant="ghost" onClick={onClose} disabled={busy !== null}>Cancelar</Button>
          <Button onClick={() => void generate()} disabled={busy !== null || !clientId || !channels.length}>{busy === "plan" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}{busy === "plan" ? "Escrevendo o mês… (até 1 minuto)" : "Gerar calendário"}</Button></DialogFooter>
      </div> : <div className="space-y-4">
        <p className="text-sm"><span className="font-medium">{brand.name}</span> · <span>{capitalized(monthLabel(plan.month))}</span> · {plan.posts.length} sugestões. Edite à vontade e desmarque o que não quiser.</p>
        {plan.commemorations.length ? <p className="text-xs text-muted-foreground">Datas do mês: {plan.commemorations.map((item) => `${formatDate(item.date).slice(0, 5)} ${item.name}`).join(" · ")}</p> : null}
        <ul className="space-y-3">{plan.posts.map((post, index) => {
          const on = chosen.has(index)
          return <li key={`${post.due_date}-${index}`} className={cn("space-y-2 rounded-2xl border p-3", !on && "opacity-50")}>
            <div className="flex flex-wrap items-center gap-2">
              <input type="checkbox" checked={on} aria-label={`Incluir ${post.title}`} onChange={() => setChosen((current) => { const next = new Set(current); if (next.has(index)) next.delete(index); else next.add(index); return next })} className="size-4 accent-primary" />
              <Input type="date" value={post.due_date} onChange={(event) => update(index, { due_date: event.target.value })} className="h-8 w-40" aria-label="Data" />
              <select value={post.kind} onChange={(event) => update(index, { kind: event.target.value as DeliverableKind })} className={cn(selectClass, "h-8 w-36")} aria-label="Formato">
                {Object.entries(DELIVERABLE_KIND).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select>
              <span className="text-xs text-muted-foreground">{post.channel}</span>
            </div>
            <Input value={post.title} onChange={(event) => update(index, { title: event.target.value })} maxLength={200} aria-label="Título" className="font-medium" />
            <Textarea value={post.caption} onChange={(event) => update(index, { caption: event.target.value })} maxLength={4000} rows={4} aria-label="Legenda" />
            {post.idea ? <p className="rounded-lg bg-muted/30 p-2 text-xs text-muted-foreground"><span className="font-medium text-foreground">Briefing: </span>{post.idea}</p> : null}
          </li>
        })}</ul>
        {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
        <DialogFooter className="gap-2 sm:justify-between">
          <Button variant="ghost" onClick={() => setPlan(null)} disabled={busy !== null}><ChevronLeft />Ajustar e gerar de novo</Button>
          <Button onClick={() => void accept()} disabled={busy !== null || !chosen.size}>{busy === "save" ? <LoaderCircle className="animate-spin" /> : <CalendarCheck />}Adicionar {chosen.size} ao quadro</Button>
        </DialogFooter>
      </div>}
    </DialogContent>
  </Dialog>
}

function Field({ label, htmlFor, children, className }: { label: string; htmlFor: string; children: React.ReactNode; className?: string }) {
  return <div className={cn("space-y-1.5", className)}><Label htmlFor={htmlFor}>{label}</Label>{children}</div>
}

function DeliverableDialog({ item, brand, onClose, onSaved }: { item: Partial<Deliverable>; brand: AgencyClient; onClose: () => void; onSaved: () => void }) {
  const existing = item.id ? (item as Deliverable) : null
  const [form, setForm] = useState({
    client_id: existing?.client_id ?? brand.id, title: existing?.title ?? "", kind: existing?.kind ?? "post" as DeliverableKind,
    channel: existing?.channel ?? "Instagram", due_date: item.due_date ?? "", status: existing?.status ?? "todo" as DeliverableStatus,
    owner: existing?.owner ?? "", notes: existing?.notes ?? "", preview_url: existing?.preview_url ?? "", caption: existing?.caption ?? "",
  })
  const [publish, setPublish] = useState<PublishForm>({
    media: existing?.media ?? [], publish_targets: existing?.publish_targets ?? [],
    publish_enabled: Boolean(existing?.publish_at) && existing?.publish_status !== "none",
    publish_at: toLocalInput(existing?.publish_at ?? null) || (item.due_date ? `${item.due_date}T18:00` : ""),
  })
  const [busy, setBusy] = useState<"save" | "delete" | null>(null)
  const [error, setError] = useState("")
  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm((current) => ({ ...current, [key]: value }))

  async function save(event: React.FormEvent) {
    event.preventDefault()
    if (!form.title.trim()) return setError("Dê um título para o post.")
    const publishAt = fromLocalInput(publish.publish_at)
    if (publish.publish_enabled && !publishAt) return setError("Escolha o dia e a hora da publicação.")
    setBusy("save"); setError("")
    try {
      await call(existing ? `/deliverables/${existing.id}` : "/deliverables", { method: existing ? "PUT" : "POST", body: JSON.stringify({
        ...form, preview_url: form.preview_url.trim(), due_date: form.due_date || null,
        media: publish.media, publish_targets: publish.publish_targets, publish_enabled: publish.publish_enabled, publish_at: publishAt,
      }) })
      onSaved()
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível salvar.") } finally { setBusy(null) }
  }

  async function remove() {
    if (!existing) return
    setBusy("delete"); setError("")
    try { await call(`/deliverables/${existing.id}`, { method: "DELETE" }); onSaved() }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível excluir.") } finally { setBusy(null) }
  }

  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-xl">
      <DialogHeader><DialogTitle>{existing ? "Editar post" : "Novo post"}</DialogTitle><DialogDescription>Post, reels, stories, campanha ou qualquer conteúdo da sua marca com data.</DialogDescription></DialogHeader>
      <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
        <Field label="Título do post" htmlFor="dl-title" className="sm:col-span-2"><Input id="dl-title" value={form.title} onChange={(event) => set("title", event.target.value)} maxLength={200} required autoFocus placeholder="Ex.: Carrossel promoção de Natal" /></Field>
        <Field label="Tipo" htmlFor="dl-kind"><select id="dl-kind" value={form.kind} onChange={(event) => set("kind", event.target.value as DeliverableKind)} className={selectClass}>
          {Object.entries(DELIVERABLE_KIND).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></Field>
        <Field label="Canal" htmlFor="dl-channel"><Input id="dl-channel" list="dl-channels" value={form.channel} onChange={(event) => set("channel", event.target.value)} maxLength={40} />
          <datalist id="dl-channels">{CHANNELS.map((channel) => <option key={channel} value={channel} />)}</datalist></Field>
        <Field label="Data" htmlFor="dl-due"><Input id="dl-due" type="date" value={form.due_date} onChange={(event) => set("due_date", event.target.value)} /></Field>
        <Field label="Etapa" htmlFor="dl-status"><select id="dl-status" value={form.status} onChange={(event) => set("status", event.target.value as DeliverableStatus)} className={selectClass}>
          {COLUMNS.map((status) => <option key={status} value={status}>{DELIVERABLE_STATUS[status]}</option>)}
        </select></Field>
        <Field label="Responsável (opcional)" htmlFor="dl-owner" className="sm:col-span-2"><Input id="dl-owner" value={form.owner} onChange={(event) => set("owner", event.target.value)} maxLength={80} placeholder="Ex.: Ana (design)" /></Field>
        <Field label="Link da arte ou arquivo (opcional)" htmlFor="dl-preview" className="sm:col-span-2"><Input id="dl-preview" type="url" value={form.preview_url} onChange={(event) => set("preview_url", event.target.value)} maxLength={1000} placeholder="https://… (Canva, Drive, imagem)" /></Field>
        <div className="space-y-1.5 sm:col-span-2"><div className="flex flex-wrap items-center justify-between gap-1"><Label htmlFor="dl-caption">Legenda (é o que vai publicado)</Label>
          <CaptionButton clientId={form.client_id} title={form.title} kind={form.kind} channel={form.channel} idea={form.notes} current={form.caption} onCaption={(caption) => set("caption", caption)} /></div><Textarea id="dl-caption" value={form.caption} onChange={(event) => set("caption", event.target.value)} maxLength={4000} rows={3} placeholder="A legenda como vai ser publicada" /></div>
        <PublishingSection client={brand} kind={form.kind} existing={existing} form={publish} onChange={(patch) => setPublish((current) => ({ ...current, ...patch }))} onPublished={onSaved} />
        <Field label="Briefing e observações" htmlFor="dl-notes" className="sm:col-span-2"><Textarea id="dl-notes" value={form.notes} onChange={(event) => set("notes", event.target.value)} maxLength={4000} rows={2} placeholder="Objetivo, referências, ideias…" /></Field>
        {error ? <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p> : null}
        <DialogFooter className="gap-2 sm:col-span-2 sm:justify-between">
          {existing ? <Button type="button" variant="ghost" onClick={() => void remove()} disabled={busy !== null}>{busy === "delete" ? <LoaderCircle className="animate-spin" /> : <Trash2 />}Excluir</Button> : <span />}
          <div className="flex gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancelar</Button>
            <Button type="submit" disabled={busy !== null}>{busy === "save" ? <LoaderCircle className="animate-spin" /> : <CalendarCheck />}Salvar</Button></div>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
}
