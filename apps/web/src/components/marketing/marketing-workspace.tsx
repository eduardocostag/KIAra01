"use client"

import Link from "next/link"
import { useCallback, useEffect, useMemo, useState } from "react"
import {
  AlertTriangle, Bot, CalendarCheck, CalendarClock, CheckCircle2, ChevronLeft, ChevronRight, Clock3, Columns3, LoaderCircle, Megaphone, Plus,
  RefreshCw, Save, Send, Sparkles, Trash2, type LucideIcon,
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
import { AutomationPanel } from "@/components/marketing/client-automation"
import { MonthPackDialog } from "@/components/marketing/month-pack"
import { InsightsCard } from "@/components/marketing/insights-card"
import {
  addDays, CHANNELS, DELIVERABLE_KIND, DELIVERABLE_STATUS, formatDate, fromLocalInput, isLate, toLocalInput,
  monthGrid, monthLabel, shiftMonth, todayIso,
  type AgencyClient, type ContentPlan, type PlanPost, type Deliverable, type DeliverableKind, type DeliverableStatus, type MarketingData,
} from "@/lib/marketing"

export type MarketingView = "overview" | "posts" | "automation"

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
  const [postForm, setPostForm] = useState<Deliverable | Record<string, never> | null>(null)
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
    overview: { title: brand ? `Marketing · ${brand.name}` : "Seu marketing", description: "Os posts da sua marca, o que sai hoje e o que precisa da sua atenção." },
    posts: { title: "Posts", description: "O calendário de conteúdo da sua marca, da ideia à publicação." },
    automation: { title: "Automação", description: "Conte sobre a sua marca e deixe a Kiara planejar, criar e publicar os posts por você." },
  }[view]

  const actions = <>
    <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading} aria-label="Atualizar">{loading ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}</Button>
    {view === "posts" ? <Button size="sm" variant="outline" onClick={() => setPackOpen(true)} disabled={!brand}><CalendarCheck />Agendar o mês</Button> : null}
    {view !== "automation" ? <Button size="sm" variant="outline" onClick={() => setPlanOpen(true)} disabled={!brand}><Sparkles />Calendário com IA</Button> : null}
    {view !== "automation" ? <Button size="sm" onClick={() => setPostForm({})} disabled={!brand}><Plus />Novo post</Button> : null}
  </>

  return <div className="mx-auto w-full max-w-6xl space-y-6">
    <PageHeader eyebrow="KIARA Marketing" title={header.title} description={header.description} actions={actions} />
    {error ? <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}
    {!data || !brand ? (loading ? <LoadingCards /> : null) : view === "overview"
      ? <Overview data={data} brand={brand} onOpen={setPostForm} onPlan={() => setPlanOpen(true)} />
      : view === "posts"
        ? <Posts data={data} onEdit={setPostForm} onStatus={quickStatus} />
        : <div className="space-y-4"><BrandCard key={brand.id} brand={brand} onSaved={() => void load()} /><AutomationPanel client={brand} admin={admin} onChanged={() => void load()} /></div>}
    {packOpen && brand && data ? <MonthPackDialog items={data.deliverables} brand={brand} onClose={() => setPackOpen(false)} onSaved={() => void load()} /> : null}
    {planOpen && brand ? <ContentPlanDialog brand={brand} onClose={() => setPlanOpen(false)} onSaved={() => { setPlanOpen(false); void load() }} /> : null}
    {postForm && brand ? <DeliverableDialog item={postForm} brand={brand} onClose={() => setPostForm(null)} onSaved={() => { setPostForm(null); void load() }} /> : null}
  </div>
}

function LoadingCards() {
  return <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((index) => <div key={index} className="h-24 animate-pulse rounded-2xl border bg-muted/20" />)}</div>
}

function Metric({ icon: Icon, label, value, hint, tone }: { icon: LucideIcon; label: string; value: string; hint?: string; tone?: "bad" | "warn" }) {
  return <div className="rounded-2xl border bg-card/60 p-4">
    <div className="flex items-center gap-2 text-xs text-muted-foreground"><Icon className={cn("size-4", tone === "bad" ? "text-red-400" : tone === "warn" ? "text-amber-400" : "text-primary")} aria-hidden="true" />{label}</div>
    <p className={cn("mt-2 text-2xl font-semibold tabular-nums", tone === "bad" && "text-red-300", tone === "warn" && "text-amber-200")}>{value}</p>
    {hint ? <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p> : null}
  </div>
}

function Overview({ data, brand, onOpen, onPlan }: { data: MarketingData; brand: AgencyClient; onOpen: (item: Deliverable) => void; onPlan: () => void }) {
  const { deliverables } = data
  const today = todayIso()
  const month = today.slice(0, 7)
  const thisMonth = deliverables.filter((item) => item.due_date?.startsWith(month))
  const published = thisMonth.filter((item) => item.status === "published").length
  const scheduled = deliverables.filter((item) => item.publish_status === "scheduled" || item.publish_status === "waiting_approval").length
  const late = deliverables.filter((item) => isLate(item, today))
  const week = deliverables.filter((item) => item.due_date && item.due_date >= today && item.due_date <= addDays(today, 7) && item.status !== "published")
    .sort((a, b) => a.due_date!.localeCompare(b.due_date!))
  const review = deliverables.filter((item) => item.status === "review")
  const ready = deliverables.filter((item) => item.publish_status === "ready")
  const setUp = Boolean(brand.segment || brand.goals)
  const autopilot = Boolean(brand.autopilot?.enabled)

  return <div className="space-y-6">
    {!setUp || !autopilot ? <section className="flex flex-col gap-3 rounded-2xl border border-primary/30 bg-primary/5 p-4 sm:flex-row sm:items-center">
      <Bot className="size-8 shrink-0 text-primary" aria-hidden="true" />
      <div className="min-w-0 flex-1"><h2 className="text-sm font-semibold">{!setUp ? "Conte sobre a sua marca" : "Ligue o piloto automático"}</h2>
        <p className="text-xs text-muted-foreground">{!setUp
          ? "Diga o segmento, os objetivos e o tom de voz da empresa. Com isso a Kiara monta o calendário do mês, escreve as legendas e cria as artes."
          : "Todo mês a Kiara planeja os posts, cria as artes e, no horário, publica ou avisa no seu celular para você postar em um toque."}</p></div>
      <div className="flex shrink-0 flex-wrap gap-2">
        <Button size="sm" asChild><Link href="/app/marketing/automacao"><Bot />{!setUp ? "Configurar a marca" : "Ligar piloto automático"}</Link></Button>
        {setUp ? <Button size="sm" variant="outline" onClick={onPlan}><Sparkles />Montar o mês agora</Button> : null}
      </div>
    </section> : null}
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Metric icon={CalendarCheck} label="Posts neste mês" value={String(thisMonth.length)} hint={`${published} já publicado(s)`} />
      <Metric icon={Clock3} label="Agendados" value={String(scheduled)} hint="saem sozinhos ou com aviso no celular" />
      <Metric icon={Send} label="Prontos para postar" value={String(ready.length)} hint="esperando você postar" tone={ready.length ? "warn" : undefined} />
      <Metric icon={AlertTriangle} label="Atrasados" value={String(late.length)} hint={`${week.length} nos próximos 7 dias`} tone={late.length ? "bad" : undefined} />
    </div>
    <InsightsCard clientId={brand.id} />
    <PushToggle />
    {ready.length ? <section className="rounded-2xl border border-fuchsia-400/30 bg-fuchsia-400/5 p-4">
      <h2 className="text-sm font-semibold">Prontos para postar agora ({ready.length})</h2>
      <p className="mt-1 text-xs text-muted-foreground">Chegou a hora destes posts. Abra pelo celular e toque em Compartilhar post: a arte vai para o Instagram ou Facebook e a legenda já fica copiada.</p>
      <ul className="mt-2 space-y-1">{ready.map((item) => <PostRow key={item.id} item={item} today={today} onOpen={onOpen} />)}</ul>
    </section> : null}
    <div className="grid gap-4 lg:grid-cols-3">
      <Panel title="Próximos 7 dias" icon={CalendarClock} empty="Nenhum post nesta semana. Use o Calendário com IA para montar o mês.">
        {week.map((item) => <PostRow key={item.id} item={item} today={today} onOpen={onOpen} />)}
      </Panel>
      <Panel title="Para você revisar" icon={CheckCircle2} empty="Nada esperando a sua revisão.">
        {review.map((item) => <PostRow key={item.id} item={item} today={today} onOpen={onOpen} />)}
      </Panel>
      <Panel title="Atrasados" icon={AlertTriangle} empty="Nada atrasado. Bom trabalho!">
        {late.map((item) => <PostRow key={item.id} item={item} today={today} onOpen={onOpen} />)}
      </Panel>
    </div>
  </div>
}

function Panel({ title, icon: Icon, empty, children }: { title: string; icon: LucideIcon; empty: string; children: React.ReactNode[] }) {
  return <section className="rounded-2xl border bg-card/60 p-4">
    <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold"><Icon className="size-4 text-primary" aria-hidden="true" />{title}</h2>
    {children.length ? <ul className="space-y-1.5">{children.slice(0, 8)}</ul> : <p className="text-sm text-muted-foreground">{empty}</p>}
  </section>
}

function PostRow({ item, today, onOpen }: { item: Deliverable; today: string; onOpen: (item: Deliverable) => void }) {
  const late = isLate(item, today)
  return <li><button type="button" onClick={() => onOpen(item)} className="flex w-full flex-col rounded-xl border border-transparent px-3 py-2 text-left hover:border-border hover:bg-muted/30">
    <span className="text-sm font-medium">{item.title}</span>
    <span className={cn("text-xs text-muted-foreground", late && "text-red-300")}>{DELIVERABLE_KIND[item.kind]}{item.channel ? ` · ${item.channel}` : ""} · {late ? "atrasado desde " : ""}{formatDate(item.due_date)}</span>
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

function Posts({ data, onEdit, onStatus }: { data: MarketingData; onEdit: (item: Deliverable) => void; onStatus: (item: Deliverable, status: DeliverableStatus) => void }) {
  const [hidePublished, setHidePublished] = useState(true)
  const [layout, setLayout] = useState<"board" | "calendar">("calendar")
  const today = todayIso()
  const shown = data.deliverables
  const columns = COLUMNS.filter((status) => !(hidePublished && status === "published"))
  return <div className="space-y-4">
    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
      {layout === "board" ? <label className="flex items-center gap-2 text-sm text-muted-foreground"><input type="checkbox" checked={hidePublished} onChange={(event) => setHidePublished(event.target.checked)} className="size-4 accent-primary" />Esconder publicados</label> : null}
      <div role="group" aria-label="Forma de ver" className="flex rounded-lg border p-0.5 sm:ml-auto">
        {([["calendar", "Calendário", CalendarCheck], ["board", "Quadro", Columns3]] as const).map(([key, label, Icon]) => <button key={key} type="button" aria-pressed={layout === key} onClick={() => setLayout(key)}
          className={cn("inline-flex min-h-8 flex-1 items-center justify-center gap-1.5 rounded-md px-3 text-xs font-medium", layout === key ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}><Icon className="size-3.5" aria-hidden="true" />{label}</button>)}
      </div>
    </div>
    {!shown.length ? <p className="rounded-2xl border border-dashed p-6 text-center text-sm text-muted-foreground">Nenhum post ainda. Use “Calendário com IA” para montar o mês inteiro, ou “Novo post”.</p> : null}
    {layout === "calendar" ? <CalendarView items={shown} today={today} onEdit={onEdit} /> : <div className={cn("grid gap-3 md:grid-cols-2", columns.length === 5 ? "xl:grid-cols-5" : "xl:grid-cols-4")}>
      {columns.map((status) => {
        const items = shown.filter((item) => item.status === status)
        return <section key={status} className="rounded-2xl border bg-muted/10 p-3" aria-label={DELIVERABLE_STATUS[status]}>
          <h2 className="mb-2 flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-muted-foreground">{DELIVERABLE_STATUS[status]}<span className="tabular-nums">{items.length}</span></h2>
          <ul className="space-y-2">{items.map((item) => {
            const late = isLate(item, today)
            return <li key={item.id} className={cn("rounded-xl border bg-card p-3", late && "border-red-400/40")}>
              <button type="button" onClick={() => onEdit(item)} className="block w-full text-left">
                <span className="block text-sm font-medium">{item.title}</span>
                <span className="mt-0.5 block text-xs text-muted-foreground">{DELIVERABLE_KIND[item.kind]}{item.channel ? ` · ${item.channel}` : ""}</span>
                <span className={cn("mt-1 block text-xs", late ? "text-red-300" : "text-muted-foreground")}>{late ? "Atrasado · " : ""}{formatDate(item.due_date)}{item.owner ? ` · ${item.owner}` : ""}</span>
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
    </div>}
  </div>
}

const capitalized = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

const STATUS_DOT: Record<DeliverableStatus, string> = {
  todo: "bg-muted-foreground", production: "bg-sky-400", review: "bg-amber-400", approved: "bg-emerald-400", published: "bg-violet-400",
}

function CalendarView({ items, today, onEdit }: { items: Deliverable[]; today: string; onEdit: (item: Deliverable) => void }) {
  const [month, setMonth] = useState(today.slice(0, 7))
  const byDay = useMemo(() => {
    const map = new Map<string, Deliverable[]>()
    for (const item of items) if (item.due_date?.startsWith(month)) map.set(item.due_date, [...(map.get(item.due_date) ?? []), item])
    return map
  }, [items, month])
  const undated = items.filter((item) => !item.due_date && item.status !== "published").length
  return <section className="space-y-3" aria-label={`Calendário de ${monthLabel(month)}`}>
    <div className="flex items-center gap-2">
      <Button size="icon" variant="outline" className="size-8" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Mês anterior"><ChevronLeft /></Button>
      <h2 className="min-w-40 text-center text-sm font-semibold">{capitalized(monthLabel(month))}</h2>
      <Button size="icon" variant="outline" className="size-8" onClick={() => setMonth(shiftMonth(month, 1))} aria-label="Próximo mês"><ChevronRight /></Button>
      {month !== today.slice(0, 7) ? <Button size="sm" variant="ghost" onClick={() => setMonth(today.slice(0, 7))}>Hoje</Button> : null}
      <div className="ml-auto hidden flex-wrap gap-3 text-[11px] text-muted-foreground lg:flex">{COLUMNS.map((status) => <span key={status} className="inline-flex items-center gap-1"><span className={cn("size-2 rounded-full", STATUS_DOT[status])} />{DELIVERABLE_STATUS[status]}</span>)}</div>
    </div>
    <div className="overflow-x-auto"><div className="grid min-w-[700px] grid-cols-7 gap-px overflow-hidden rounded-2xl border bg-border">
      {["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"].map((day) => <div key={day} className="bg-muted/30 px-2 py-1.5 text-center text-[11px] font-semibold uppercase text-muted-foreground">{day}</div>)}
      {monthGrid(month).flat().map((day, index) => <div key={day ?? `empty-${index}`} className={cn("min-h-28 bg-background p-1.5", !day && "bg-muted/10")}>
        {day ? <>
          <p className={cn("mb-1 text-right text-xs tabular-nums text-muted-foreground", day === today && "font-bold text-primary")}>{Number(day.slice(8))}</p>
          <ul className="space-y-1">{(byDay.get(day) ?? []).map((item) => <li key={item.id}>
            <button type="button" onClick={() => onEdit(item)} title={item.title}
              className={cn("flex w-full items-center gap-1.5 rounded-md bg-muted/40 px-1.5 py-1 text-left text-[11px] hover:bg-muted", isLate(item, today) && "ring-1 ring-red-400/50")}>
              <span className={cn("size-1.5 shrink-0 rounded-full", STATUS_DOT[item.status])} aria-hidden="true" />
              <span className="min-w-0 truncate font-medium">{item.title}</span>
            </button>
          </li>)}</ul>
        </> : null}
      </div>)}
    </div></div>
    {undated ? <p className="text-xs text-muted-foreground">{undated} post(s) sem data não aparecem no calendário.</p> : null}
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
        {!brand.segment && !brand.goals ? <p className="text-xs text-amber-300 sm:col-span-2">Dica: preencha o segmento e os objetivos da sua empresa em Automação para a IA acertar mais o tom e os temas.</p> : null}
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

function DeliverableDialog({ item, brand, onClose, onSaved }: { item: Deliverable | Record<string, never>; brand: AgencyClient; onClose: () => void; onSaved: () => void }) {
  const existing = "id" in item ? (item as Deliverable) : null
  const [form, setForm] = useState({
    client_id: existing?.client_id ?? brand.id, title: existing?.title ?? "", kind: existing?.kind ?? "post" as DeliverableKind,
    channel: existing?.channel ?? "Instagram", due_date: existing?.due_date ?? "", status: existing?.status ?? "todo" as DeliverableStatus,
    owner: existing?.owner ?? "", notes: existing?.notes ?? "", preview_url: existing?.preview_url ?? "", caption: existing?.caption ?? "",
  })
  const [publish, setPublish] = useState<PublishForm>({
    media: existing?.media ?? [], publish_targets: existing?.publish_targets ?? [],
    publish_enabled: Boolean(existing?.publish_at) && existing?.publish_status !== "none",
    publish_at: toLocalInput(existing?.publish_at ?? null) || (existing?.due_date ? `${existing.due_date}T18:00` : ""),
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
