"use client"

import Link from "next/link"
import { useCallback, useEffect, useMemo, useState } from "react"
import {
  AlertTriangle, Bot, BriefcaseBusiness, CalendarClock, CalendarCheck, Check, CircleDollarSign, Clock3, Copy, ExternalLink, Link2,
  ChevronLeft, ChevronRight, Columns3, LoaderCircle, MessageCircle, MessageSquareWarning, Pencil, Plus, RefreshCw, Search, Sparkles,
  Trash2, TrendingUp, UserRoundCheck, UsersRound, type LucideIcon,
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
import { ClientAutomationDialog } from "@/components/marketing/client-automation"
import {
  addDays, approvalUrl, CHANNELS, CLIENT_STATUS, DELIVERABLE_KIND, DELIVERABLE_STATUS, formatDate, formatMoney, fromLocalInput, isLate, parseMoney, toLocalInput,
  monthGrid, monthLabel, SERVICE_SUGGESTIONS, shiftMonth, todayIso, whatsappLink,
  type AgencyClient, type ContentPlan, type PlanPost, type ClientStatus, type Deliverable, type DeliverableKind, type DeliverableStatus, type Feedback, type MarketingData,
} from "@/lib/marketing"

export type MarketingView = "overview" | "clients" | "deliverables"

const selectClass = "h-8 w-full rounded-lg border border-input bg-background px-2.5 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm dark:bg-input/30"

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/marketing${path}`, {
    ...init, headers: init?.body ? { "Content-Type": "application/json" } : undefined, cache: "no-store",
  })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(body?.error?.message || "Não foi possível concluir agora. Tente de novo em instantes.")
  return body as T
}

/** KIARA Marketing: the agency's client portfolio, the deliveries it owes and the day's summary. */
export function MarketingWorkspace({ view }: { view: MarketingView }) {
  const [data, setData] = useState<MarketingData | null>(null)
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(true)
  const [clientForm, setClientForm] = useState<AgencyClient | "new" | null>(null)
  const [deliverableForm, setDeliverableForm] = useState<Deliverable | { client_id?: string } | null>(null)
  const [linkFor, setLinkFor] = useState<string | null>(null)
  const [planOpen, setPlanOpen] = useState(false)
  const [automationFor, setAutomationFor] = useState<string | null>(null)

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

  const header = {
    overview: { title: "Visão geral da agência", description: "Receita recorrente, entregas e clientes que precisam de atenção hoje." },
    clients: { title: "Clientes da agência", description: "Cada cliente com o valor mensal, o que você cuida e quando o contrato renova." },
    deliverables: { title: "Entregas", description: "Posts, campanhas e relatórios de todos os clientes, do pedido à publicação." },
  }[view]

  const actions = <>
    <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading} aria-label="Atualizar">{loading ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}</Button>
    {view !== "deliverables" ? <Button size="sm" variant={view === "overview" ? "outline" : "default"} onClick={() => setClientForm("new")}><Plus />Novo cliente</Button> : null}
    {view !== "clients" ? <Button size="sm" variant="outline" onClick={() => setPlanOpen(true)} disabled={!data?.clients.length}><Sparkles />Calendário com IA</Button> : null}
    {view !== "clients" ? <Button size="sm" onClick={() => setDeliverableForm({})} disabled={!data?.clients.length}><Plus />Nova entrega</Button> : null}
  </>

  return <div className="mx-auto w-full max-w-6xl space-y-6">
    <PageHeader eyebrow="KIARA Marketing" title={header.title} description={header.description} actions={actions} />
    {error ? <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}
    {!data ? (loading ? <LoadingCards /> : null) : view === "overview"
      ? <Overview data={data} onNewClient={() => setClientForm("new")} onOpen={setDeliverableForm} />
      : view === "clients"
        ? <Clients data={data} onEdit={setClientForm} onNew={() => setClientForm("new")} onNewDeliverable={(clientId) => setDeliverableForm({ client_id: clientId })} onLink={setLinkFor} onAutomation={setAutomationFor} />
        : <Deliverables data={data} onEdit={setDeliverableForm} onStatus={quickStatus} onNewClient={() => setClientForm("new")} />}
    {clientForm ? <ClientDialog client={clientForm === "new" ? null : clientForm} onClose={() => setClientForm(null)} onSaved={() => { setClientForm(null); void load() }} /> : null}
    {planOpen && data ? <ContentPlanDialog clients={data.clients} onClose={() => setPlanOpen(false)} onSaved={() => { setPlanOpen(false); void load() }} /> : null}
    {linkFor && data?.clients.some((client) => client.id === linkFor) ? <ApprovalLinkDialog client={data.clients.find((client) => client.id === linkFor)!}
      waiting={data.deliverables.filter((item) => item.client_id === linkFor && item.status === "review").length}
      onClose={() => setLinkFor(null)} onChanged={() => void load()} /> : null}
    {automationFor && data?.clients.some((client) => client.id === automationFor) ? <ClientAutomationDialog client={data.clients.find((client) => client.id === automationFor)!}
      onClose={() => setAutomationFor(null)} onChanged={() => void load()} /> : null}
    {deliverableForm && data ? <DeliverableDialog item={deliverableForm} clients={data.clients} feedback={data.feedback} onClose={() => setDeliverableForm(null)} onSaved={() => { setDeliverableForm(null); void load() }} /> : null}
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

function EmptyState({ title, text, action }: { title: string; text: string; action: React.ReactNode }) {
  return <div className="flex flex-col items-center rounded-3xl border border-dashed p-10 text-center">
    <span className="mb-4 rounded-2xl bg-primary/10 p-4 text-primary"><BriefcaseBusiness className="size-7" aria-hidden="true" /></span>
    <h2 className="text-lg font-semibold">{title}</h2>
    <p className="mt-1 max-w-md text-sm text-muted-foreground">{text}</p>
    <div className="mt-5">{action}</div>
  </div>
}

function Overview({ data, onNewClient, onOpen }: { data: MarketingData; onNewClient: () => void; onOpen: (item: Deliverable) => void }) {
  const { summary, clients, deliverables } = data
  const today = todayIso()
  const names = useMemo(() => new Map(clients.map((client) => [client.id, client.name])), [clients])
  if (!clients.length) {
    return <EmptyState title="Comece pela carteira de clientes" text="Cadastre os clientes da agência com o valor mensal e o que você entrega. A Kiara passa a mostrar receita, prazos e renovações aqui."
      action={<Button onClick={onNewClient}><Plus />Cadastrar o primeiro cliente</Button>} />
  }
  const late = deliverables.filter((item) => isLate(item, today))
  const week = deliverables.filter((item) => item.due_date && item.due_date >= today && item.due_date <= addDays(today, 7) && item.status !== "approved" && item.status !== "published")
  const review = deliverables.filter((item) => item.status === "review")
  const ready = deliverables.filter((item) => item.publish_status === "ready")
  const horizon = addDays(today, 30)
  const renewals = clients.filter((client) => ["onboarding", "active", "at_risk"].includes(client.status) && client.renewal_date && client.renewal_date >= today && client.renewal_date <= horizon)
    .sort((a, b) => a.renewal_date!.localeCompare(b.renewal_date!))
  const atRisk = clients.filter((client) => client.status === "at_risk")

  return <div className="space-y-6">
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Metric icon={CircleDollarSign} label="Receita mensal recorrente" value={formatMoney(summary.monthly_revenue_cents)} hint={`${summary.active_clients} cliente(s) atendidos`} />
      <Metric icon={TrendingUp} label="Ticket médio" value={formatMoney(summary.average_fee_cents)} hint="por cliente ao mês" />
      <Metric icon={AlertTriangle} label="Entregas atrasadas" value={String(summary.late_deliverables)} hint={`${summary.due_this_week} vencem nos próximos 7 dias`} tone={summary.late_deliverables ? "bad" : undefined} />
      <Metric icon={UserRoundCheck} label="Aguardando o cliente aprovar" value={String(summary.waiting_approval)} hint={`${summary.renewals_next_30_days} renovação(ões) em 30 dias · ${summary.at_risk_clients} em risco`} tone={summary.at_risk_clients ? "warn" : undefined} />
    </div>
    <PushToggle />
    {ready.length ? <section className="rounded-2xl border border-fuchsia-400/30 bg-fuchsia-400/5 p-4">
      <h2 className="text-sm font-semibold">Prontos para postar agora ({ready.length})</h2>
      <p className="mt-1 text-xs text-muted-foreground">Chegou a hora destes posts. Abra pelo celular e toque em Compartilhar post: a arte vai para o Instagram ou Facebook e a legenda já fica copiada.</p>
      <ul className="mt-2 space-y-1">{ready.map((item) => <DeliverableRow key={item.id} item={item} client={names.get(item.client_id)} today={today} onOpen={onOpen} />)}</ul>
    </section> : null}
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Precisa de atenção" icon={AlertTriangle} empty="Nada atrasado e nenhum cliente em risco. Bom trabalho!">
        {[...late.map((item) => <DeliverableRow key={item.id} item={item} client={names.get(item.client_id)} today={today} onOpen={onOpen} />),
          ...atRisk.map((client) => <Row key={client.id} title={client.name} detail={`Cliente em risco${client.notes ? ` · ${client.notes.slice(0, 80)}` : ""}`} tone="warn" href="/app/marketing/clientes" />)]}
      </Panel>
      <Panel title="Próximos 7 dias" icon={CalendarClock} empty="Nenhuma entrega com prazo nesta semana.">
        {week.map((item) => <DeliverableRow key={item.id} item={item} client={names.get(item.client_id)} today={today} onOpen={onOpen} />)}
      </Panel>
      <Panel title="Esperando aprovação do cliente" icon={Clock3} empty="Nada parado com o cliente.">
        {review.map((item) => <DeliverableRow key={item.id} item={item} client={names.get(item.client_id)} today={today} onOpen={onOpen} />)}
      </Panel>
      <Panel title="Respostas dos clientes" icon={MessageCircle} empty="Quando um cliente aprovar ou pedir ajuste pelo link de aprovação, aparece aqui.">
        {data.feedback.slice(0, 8).map((entry) => {
          const item = deliverables.find((deliverable) => deliverable.id === entry.deliverable_id)
          return <li key={entry.id}><button type="button" disabled={!item} onClick={() => item && onOpen(item)} className="flex w-full items-start gap-2 rounded-xl border border-transparent px-3 py-2 text-left hover:border-border hover:bg-muted/30">
            {entry.decision === "approved" ? <Check className="mt-0.5 size-4 shrink-0 text-emerald-400" aria-hidden="true" /> : <MessageSquareWarning className="mt-0.5 size-4 shrink-0 text-amber-400" aria-hidden="true" />}
            <span className="min-w-0"><span className="block truncate text-sm font-medium">{item?.title ?? "Entrega"} · {item ? names.get(item.client_id) : ""}</span>
              <span className="block text-xs text-muted-foreground">{entry.decision === "approved" ? "Aprovou" : `Pediu ajuste: ${entry.comment}`}{entry.author ? ` · ${entry.author}` : ""} · {new Date(entry.created_at).toLocaleDateString("pt-BR")}</span></span>
          </button></li>
        })}
      </Panel>
      <Panel title="Renovações nos próximos 30 dias" icon={RefreshCw} empty="Nenhum contrato renova nos próximos 30 dias.">
        {renewals.map((client) => <Row key={client.id} title={client.name} detail={`Renova em ${formatDate(client.renewal_date)} · ${formatMoney(client.monthly_fee_cents)}/mês`} href="/app/marketing/clientes" />)}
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

function Row({ title, detail, tone, href }: { title: string; detail: string; tone?: "warn"; href: string }) {
  return <li><Link href={href} className="flex flex-col rounded-xl border border-transparent px-3 py-2 hover:border-border hover:bg-muted/30">
    <span className="text-sm font-medium">{title}</span>
    <span className={cn("text-xs text-muted-foreground", tone === "warn" && "text-amber-300")}>{detail}</span>
  </Link></li>
}

function DeliverableRow({ item, client, today, onOpen }: { item: Deliverable; client?: string; today: string; onOpen: (item: Deliverable) => void }) {
  const late = isLate(item, today)
  return <li><button type="button" onClick={() => onOpen(item)} className="flex w-full flex-col rounded-xl border border-transparent px-3 py-2 text-left hover:border-border hover:bg-muted/30">
    <span className="text-sm font-medium">{item.title}</span>
    <span className={cn("text-xs text-muted-foreground", late && "text-red-300")}>{client ?? "Cliente"} · {DELIVERABLE_KIND[item.kind]} · {late ? "atrasada desde " : "prazo "}{formatDate(item.due_date)}</span>
  </button></li>
}

function StatusPill({ status }: { status: ClientStatus }) {
  const info = CLIENT_STATUS[status]
  return <span className={cn("inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium", info.tone)}>{info.label}</span>
}

function Clients({ data, onEdit, onNew, onNewDeliverable, onLink, onAutomation }: { data: MarketingData; onEdit: (client: AgencyClient) => void; onNew: () => void; onNewDeliverable: (clientId: string) => void; onLink: (clientId: string) => void; onAutomation: (clientId: string) => void }) {
  const [query, setQuery] = useState("")
  const [status, setStatus] = useState<ClientStatus | "all">("all")
  const open = useMemo(() => {
    const counts = new Map<string, number>()
    for (const item of data.deliverables) if (item.status !== "approved" && item.status !== "published") counts.set(item.client_id, (counts.get(item.client_id) ?? 0) + 1)
    return counts
  }, [data.deliverables])
  if (!data.clients.length) return <EmptyState title="Nenhum cliente ainda" text="Cadastre os clientes que a agência atende. Só o nome é obrigatório; o resto você completa quando quiser." action={<Button onClick={onNew}><Plus />Novo cliente</Button>} />
  const term = query.trim().toLowerCase()
  const shown = data.clients.filter((client) => (status === "all" || client.status === status)
    && (!term || [client.name, client.segment, client.contact_name, ...client.services].some((value) => value.toLowerCase().includes(term))))
  return <div className="space-y-4">
    <div className="flex flex-col gap-2 sm:flex-row">
      <label className="relative flex-1"><span className="sr-only">Buscar cliente</span><Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Buscar por nome, segmento ou serviço" className="h-9 pl-8" /></label>
      <select aria-label="Filtrar por status" value={status} onChange={(event) => setStatus(event.target.value as ClientStatus | "all")} className={cn(selectClass, "h-9 sm:w-48")}>
        <option value="all">Todos os status</option>
        {Object.entries(CLIENT_STATUS).map(([key, info]) => <option key={key} value={key}>{info.label}</option>)}
      </select>
    </div>
    {!shown.length ? <p className="text-sm text-muted-foreground">Nenhum cliente com esse filtro.</p> : null}
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {shown.map((client) => {
        const late = data.summary.late_by_client[client.id] ?? 0
        return <article key={client.id} className="flex flex-col rounded-2xl border bg-card/60 p-4">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0"><h3 className="truncate font-semibold">{client.name}</h3><p className="truncate text-xs text-muted-foreground">{client.segment || "Segmento não informado"}</p></div>
            <StatusPill status={client.status} />
          </div>
          <p className="mt-3 text-xl font-semibold tabular-nums">{formatMoney(client.monthly_fee_cents)}<span className="text-xs font-normal text-muted-foreground">/mês</span></p>
          {client.services.length ? <div className="mt-2 flex flex-wrap gap-1">{client.services.map((service) => <span key={service} className="rounded-md bg-muted/50 px-1.5 py-0.5 text-[11px]">{service}</span>)}</div> : null}
          <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
            <div><dt className="text-muted-foreground">Renovação</dt><dd>{formatDate(client.renewal_date)}</dd></div>
            <div><dt className="text-muted-foreground">Entregas abertas</dt><dd className={cn(late && "text-red-300")}>{open.get(client.id) ?? 0}{late ? ` · ${late} atrasada(s)` : ""}</dd></div>
            {client.contact_name || client.contact_phone ? <div className="col-span-2"><dt className="text-muted-foreground">Contato</dt><dd className="truncate">{[client.contact_name, client.contact_phone].filter(Boolean).join(" · ")}</dd></div> : null}
          </dl>
          <div className="mt-3 flex flex-wrap gap-1 text-[11px]">
            <span className={cn("rounded-md px-1.5 py-0.5", client.ig_user_id ? "bg-pink-400/10 text-pink-200" : "bg-muted/40 text-muted-foreground")}>{client.ig_username ? `@${client.ig_username}` : client.ig_user_id ? "Instagram ligado" : "Instagram não ligado"}</span>
            <span className={cn("rounded-md px-1.5 py-0.5", client.fb_page_id ? "bg-sky-400/10 text-sky-200" : "bg-muted/40 text-muted-foreground")}>{client.fb_page_id ? "Facebook ligado" : "Facebook não ligado"}</span>
            {client.google_ads_customer_id ? <span className="rounded-md bg-amber-400/10 px-1.5 py-0.5 text-amber-200">Google Ads</span> : null}
            {client.autopilot?.enabled ? <span className="rounded-md bg-primary/15 px-1.5 py-0.5 text-primary">Piloto automático</span> : null}
          </div>
          <div className="mt-auto flex flex-wrap gap-2 pt-4">
            <Button size="sm" variant="outline" onClick={() => onEdit(client)}><Pencil />Editar</Button>
            <Button size="sm" onClick={() => onAutomation(client.id)}><Bot />Automação</Button>
            <Button size="sm" variant="ghost" onClick={() => onNewDeliverable(client.id)}><Plus />Entrega</Button>
            <Button size="sm" variant="ghost" onClick={() => onLink(client.id)} className={cn(client.approval_token && "text-primary")}><Link2 />Aprovação</Button>
          </div>
        </article>
      })}
    </div>
  </div>
}

const COLUMNS: DeliverableStatus[] = ["todo", "production", "review", "approved", "published"]

function Deliverables({ data, onEdit, onStatus, onNewClient }: { data: MarketingData; onEdit: (item: Deliverable) => void; onStatus: (item: Deliverable, status: DeliverableStatus) => void; onNewClient: () => void }) {
  const [clientId, setClientId] = useState("all")
  const [hidePublished, setHidePublished] = useState(true)
  const [layout, setLayout] = useState<"board" | "calendar">("board")
  const today = todayIso()
  const names = useMemo(() => new Map(data.clients.map((client) => [client.id, client.name])), [data.clients])
  const latest = useMemo(() => {
    const map = new Map<string, Feedback>()
    for (const entry of data.feedback) if (!map.has(entry.deliverable_id)) map.set(entry.deliverable_id, entry)
    return map
  }, [data.feedback])
  if (!data.clients.length) return <EmptyState title="Cadastre um cliente primeiro" text="Cada entrega pertence a um cliente da agência." action={<Button onClick={onNewClient}><Plus />Novo cliente</Button>} />
  const shown = data.deliverables.filter((item) => clientId === "all" || item.client_id === clientId)
  const columns = COLUMNS.filter((status) => !(hidePublished && status === "published"))
  return <div className="space-y-4">
    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
      <select aria-label="Filtrar por cliente" value={clientId} onChange={(event) => setClientId(event.target.value)} className={cn(selectClass, "h-9 sm:w-64")}>
        <option value="all">Todos os clientes</option>
        {data.clients.map((client) => <option key={client.id} value={client.id}>{client.name}</option>)}
      </select>
      {layout === "board" ? <label className="flex items-center gap-2 text-sm text-muted-foreground"><input type="checkbox" checked={hidePublished} onChange={(event) => setHidePublished(event.target.checked)} className="size-4 accent-primary" />Esconder publicados</label> : null}
      <div role="group" aria-label="Forma de ver" className="flex rounded-lg border p-0.5 sm:ml-auto">
        {([["board", "Quadro", Columns3], ["calendar", "Calendário", CalendarCheck]] as const).map(([key, label, Icon]) => <button key={key} type="button" aria-pressed={layout === key} onClick={() => setLayout(key)}
          className={cn("inline-flex min-h-8 flex-1 items-center justify-center gap-1.5 rounded-md px-3 text-xs font-medium", layout === key ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}><Icon className="size-3.5" aria-hidden="true" />{label}</button>)}
      </div>
    </div>
    {!shown.length ? <p className="rounded-2xl border border-dashed p-6 text-center text-sm text-muted-foreground">Nenhuma entrega ainda. Use “Nova entrega” para planejar posts, campanhas e relatórios.</p> : null}
    {layout === "calendar" ? <CalendarView items={shown} names={names} today={today} onEdit={onEdit} /> : <div className={cn("grid gap-3 md:grid-cols-2", columns.length === 5 ? "xl:grid-cols-5" : "xl:grid-cols-4")}>
      {columns.map((status) => {
        const items = shown.filter((item) => item.status === status)
        return <section key={status} className="rounded-2xl border bg-muted/10 p-3" aria-label={DELIVERABLE_STATUS[status]}>
          <h2 className="mb-2 flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-muted-foreground">{DELIVERABLE_STATUS[status]}<span className="tabular-nums">{items.length}</span></h2>
          <ul className="space-y-2">{items.map((item) => {
            const late = isLate(item, today)
            return <li key={item.id} className={cn("rounded-xl border bg-card p-3", late && "border-red-400/40")}>
              <button type="button" onClick={() => onEdit(item)} className="block w-full text-left">
                <span className="block text-sm font-medium">{item.title}</span>
                <span className="mt-0.5 block text-xs text-muted-foreground">{names.get(item.client_id)} · {DELIVERABLE_KIND[item.kind]}{item.channel ? ` · ${item.channel}` : ""}</span>
                <span className={cn("mt-1 block text-xs", late ? "text-red-300" : "text-muted-foreground")}>{late ? "Atrasada · " : ""}{formatDate(item.due_date)}{item.owner ? ` · ${item.owner}` : ""}</span>
                {item.media?.length ? <span className="mt-1.5 flex gap-1">{item.media.slice(0, 4).map((media) => media.type === "image"
                  // eslint-disable-next-line @next/next/no-img-element -- public file in Storage
                  ? <img key={media.url} src={media.url} alt="" className="size-9 rounded-md object-cover" loading="lazy" />
                  : <span key={media.url} className="grid size-9 place-items-center rounded-md bg-muted text-[10px]">vídeo</span>)}</span> : null}
                <PublishStatusPill status={item.publish_status ?? "none"} className="mt-1.5" />
                {latest.get(item.id)?.decision === "changes" && item.status !== "approved" && item.status !== "published"
                  ? <span className="mt-1.5 block rounded-lg bg-amber-400/10 px-2 py-1 text-xs text-amber-200"><MessageSquareWarning className="mr-1 inline size-3.5" aria-hidden="true" />Cliente pediu: {latest.get(item.id)!.comment}</span> : null}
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

function CalendarView({ items, names, today, onEdit }: { items: Deliverable[]; names: Map<string, string>; today: string; onEdit: (item: Deliverable) => void }) {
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
            <button type="button" onClick={() => onEdit(item)} title={`${item.title} · ${names.get(item.client_id) ?? ""}`}
              className={cn("flex w-full items-center gap-1.5 rounded-md bg-muted/40 px-1.5 py-1 text-left text-[11px] hover:bg-muted", isLate(item, today) && "ring-1 ring-red-400/50")}>
              <span className={cn("size-1.5 shrink-0 rounded-full", STATUS_DOT[item.status])} aria-hidden="true" />
              <span className="min-w-0 truncate"><span className="font-medium">{item.title}</span><span className="block truncate text-muted-foreground">{names.get(item.client_id)}</span></span>
            </button>
          </li>)}</ul>
        </> : null}
      </div>)}
    </div></div>
    {undated ? <p className="text-xs text-muted-foreground">{undated} entrega(s) sem data não aparecem no calendário.</p> : null}
  </section>
}

function ContentPlanDialog({ clients, onClose, onSaved }: { clients: AgencyClient[]; onClose: () => void; onSaved: () => void }) {
  const today = todayIso()
  const [clientId, setClientId] = useState(clients.find((client) => ["active", "onboarding", "at_risk"].includes(client.status))?.id ?? clients[0]?.id ?? "")
  const [month, setMonth] = useState(Number(today.slice(8)) >= 20 ? shiftMonth(today.slice(0, 7), 1) : today.slice(0, 7))
  const [perWeek, setPerWeek] = useState(3)
  const [channels, setChannels] = useState<string[]>(["Instagram"])
  const [focus, setFocus] = useState("")
  const [plan, setPlan] = useState<ContentPlan | null>(null)
  const [chosen, setChosen] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState<"plan" | "save" | null>(null)
  const [error, setError] = useState("")
  const months = [0, 1, 2].map((delta) => shiftMonth(today.slice(0, 7), delta))
  const client = clients.find((entry) => entry.id === clientId)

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
        <Field label="Cliente" htmlFor="cp-client"><select id="cp-client" value={clientId} onChange={(event) => setClientId(event.target.value)} className={selectClass}>
          {clients.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}
        </select></Field>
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
        {client && !client.segment && !client.goals ? <p className="text-xs text-amber-300 sm:col-span-2">Dica: preencha o segmento e os objetivos do cliente para a IA acertar mais o tom e os temas.</p> : null}
        {error ? <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p> : null}
        <DialogFooter className="sm:col-span-2"><Button variant="ghost" onClick={onClose} disabled={busy !== null}>Cancelar</Button>
          <Button onClick={() => void generate()} disabled={busy !== null || !clientId || !channels.length}>{busy === "plan" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}{busy === "plan" ? "Escrevendo o mês… (até 1 minuto)" : "Gerar calendário"}</Button></DialogFooter>
      </div> : <div className="space-y-4">
        <p className="text-sm"><span className="font-medium">{client?.name}</span> · <span>{capitalized(monthLabel(plan.month))}</span> · {plan.posts.length} sugestões. Edite à vontade e desmarque o que não quiser.</p>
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

function ClientDialog({ client, onClose, onSaved }: { client: AgencyClient | null; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({
    name: client?.name ?? "", segment: client?.segment ?? "", contact_name: client?.contact_name ?? "", contact_phone: client?.contact_phone ?? "",
    contact_email: client?.contact_email ?? "", fee: client ? (client.monthly_fee_cents / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2 }) : "",
    status: client?.status ?? "active" as ClientStatus, services: client?.services ?? [], renewal_date: client?.renewal_date ?? "",
    goals: client?.goals ?? "", notes: client?.notes ?? "",
  })
  const [extra, setExtra] = useState("")
  const [busy, setBusy] = useState<"save" | "delete" | null>(null)
  const [error, setError] = useState("")
  const [confirmDelete, setConfirmDelete] = useState(false)
  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm((current) => ({ ...current, [key]: value }))
  const toggleService = (service: string) => set("services", form.services.includes(service) ? form.services.filter((item) => item !== service) : [...form.services, service])

  async function save(event: React.FormEvent) {
    event.preventDefault()
    const fee = parseMoney(form.fee)
    if (!form.name.trim()) return setError("Informe o nome do cliente.")
    if (fee === null) return setError("Valor mensal inválido. Ex.: 1.500,00")
    const services = extra.trim() ? [...form.services, ...extra.split(",").map((item) => item.trim()).filter(Boolean)] : form.services
    setBusy("save"); setError("")
    try {
      const body = JSON.stringify({ ...form, fee: undefined, services, monthly_fee_cents: fee, renewal_date: form.renewal_date || null })
      await call(client ? `/clients/${client.id}` : "/clients", { method: client ? "PUT" : "POST", body })
      onSaved()
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível salvar.") } finally { setBusy(null) }
  }

  async function remove() {
    if (!client) return
    setBusy("delete"); setError("")
    try { await call(`/clients/${client.id}`, { method: "DELETE" }); onSaved() }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível excluir.") } finally { setBusy(null) }
  }

  const custom = form.services.filter((service) => !SERVICE_SUGGESTIONS.includes(service))
  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-2xl">
      <DialogHeader><DialogTitle>{client ? "Editar cliente" : "Novo cliente da agência"}</DialogTitle><DialogDescription>Só o nome é obrigatório.</DialogDescription></DialogHeader>
      <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
        <Field label="Nome do cliente" htmlFor="mk-name"><Input id="mk-name" value={form.name} onChange={(event) => set("name", event.target.value)} maxLength={120} required autoFocus /></Field>
        <Field label="Segmento" htmlFor="mk-segment"><Input id="mk-segment" value={form.segment} onChange={(event) => set("segment", event.target.value)} maxLength={80} placeholder="Ex.: Odontologia, Restaurante" /></Field>
        <Field label="Valor mensal (R$)" htmlFor="mk-fee"><Input id="mk-fee" inputMode="decimal" value={form.fee} onChange={(event) => set("fee", event.target.value)} placeholder="1.500,00" /></Field>
        <Field label="Status" htmlFor="mk-status"><select id="mk-status" value={form.status} onChange={(event) => set("status", event.target.value as ClientStatus)} className={selectClass}>
          {Object.entries(CLIENT_STATUS).map(([key, info]) => <option key={key} value={key}>{info.label}</option>)}
        </select></Field>
        <Field label="Renovação do contrato" htmlFor="mk-renewal"><Input id="mk-renewal" type="date" value={form.renewal_date} onChange={(event) => set("renewal_date", event.target.value)} /></Field>
        <Field label="Responsável no cliente" htmlFor="mk-contact"><Input id="mk-contact" value={form.contact_name} onChange={(event) => set("contact_name", event.target.value)} maxLength={120} /></Field>
        <Field label="WhatsApp / telefone" htmlFor="mk-phone"><Input id="mk-phone" value={form.contact_phone} onChange={(event) => set("contact_phone", event.target.value)} maxLength={40} inputMode="tel" /></Field>
        <Field label="E-mail" htmlFor="mk-email"><Input id="mk-email" type="email" value={form.contact_email} onChange={(event) => set("contact_email", event.target.value)} maxLength={200} /></Field>
        <fieldset className="space-y-2 sm:col-span-2">
          <legend className="mb-1.5 text-sm font-medium">O que a agência cuida</legend>
          <div className="flex flex-wrap gap-1.5">{[...SERVICE_SUGGESTIONS, ...custom].map((service) => {
            const on = form.services.includes(service)
            return <button key={service} type="button" aria-pressed={on} onClick={() => toggleService(service)} className={cn("rounded-full border px-2.5 py-1 text-xs transition-colors", on ? "border-primary bg-primary/15 text-foreground" : "text-muted-foreground hover:bg-muted/40")}>{service}</button>
          })}</div>
          <Input aria-label="Outros serviços" value={extra} onChange={(event) => setExtra(event.target.value)} placeholder="Outros, separados por vírgula" />
        </fieldset>
        <Field label="Objetivos do cliente" htmlFor="mk-goals" className="sm:col-span-2"><Textarea id="mk-goals" value={form.goals} onChange={(event) => set("goals", event.target.value)} maxLength={2000} rows={2} placeholder="Ex.: 40 leads por mês no WhatsApp, abrir a 2ª loja" /></Field>
        <Field label="Observações" htmlFor="mk-notes" className="sm:col-span-2"><Textarea id="mk-notes" value={form.notes} onChange={(event) => set("notes", event.target.value)} maxLength={4000} rows={2} placeholder="Tom de voz, quem aprova, acessos, combinados…" /></Field>
        {error ? <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p> : null}
        <DialogFooter className="gap-2 sm:col-span-2 sm:justify-between">
          {client ? (confirmDelete
            ? <Button type="button" variant="destructive" onClick={() => void remove()} disabled={busy !== null}>{busy === "delete" ? <LoaderCircle className="animate-spin" /> : <Trash2 />}Excluir cliente e entregas</Button>
            : <Button type="button" variant="ghost" onClick={() => setConfirmDelete(true)}><Trash2 />Excluir</Button>) : <span />}
          <div className="flex gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancelar</Button>
            <Button type="submit" disabled={busy !== null}>{busy === "save" ? <LoaderCircle className="animate-spin" /> : <UsersRound />}Salvar</Button></div>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
}

function DeliverableDialog({ item, clients, feedback, onClose, onSaved }: { item: Deliverable | { client_id?: string }; clients: AgencyClient[]; feedback: Feedback[]; onClose: () => void; onSaved: () => void }) {
  const existing = "id" in item ? item : null
  const [form, setForm] = useState({
    client_id: item.client_id ?? clients[0]?.id ?? "", title: existing?.title ?? "", kind: existing?.kind ?? "post" as DeliverableKind,
    channel: existing?.channel ?? "Instagram", due_date: existing?.due_date ?? "", status: existing?.status ?? "todo" as DeliverableStatus,
    owner: existing?.owner ?? "", notes: existing?.notes ?? "", preview_url: existing?.preview_url ?? "", caption: existing?.caption ?? "",
  })
  const [publish, setPublish] = useState<PublishForm>({
    media: existing?.media ?? [], publish_targets: existing?.publish_targets ?? [],
    publish_enabled: Boolean(existing?.publish_at) && existing?.publish_status !== "none",
    publish_at: toLocalInput(existing?.publish_at ?? null) || (existing?.due_date ? `${existing.due_date}T18:00` : ""),
  })
  const history = existing ? feedback.filter((entry) => entry.deliverable_id === existing.id) : []
  const selected = clients.find((client) => client.id === form.client_id)
  const linked = selected?.approval_token
  const [busy, setBusy] = useState<"save" | "delete" | null>(null)
  const [error, setError] = useState("")
  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm((current) => ({ ...current, [key]: value }))

  async function save(event: React.FormEvent) {
    event.preventDefault()
    if (!form.title.trim()) return setError("Informe o que será entregue.")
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
      <DialogHeader><DialogTitle>{existing ? "Editar entrega" : "Nova entrega"}</DialogTitle><DialogDescription>Post, campanha, relatório ou qualquer trabalho com prazo.</DialogDescription></DialogHeader>
      <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
        <Field label="Cliente" htmlFor="dl-client" className="sm:col-span-2"><select id="dl-client" value={form.client_id} onChange={(event) => set("client_id", event.target.value)} className={selectClass}>
          {clients.map((client) => <option key={client.id} value={client.id}>{client.name}</option>)}
        </select></Field>
        <Field label="O que será entregue" htmlFor="dl-title" className="sm:col-span-2"><Input id="dl-title" value={form.title} onChange={(event) => set("title", event.target.value)} maxLength={200} required autoFocus placeholder="Ex.: Carrossel promoção de Natal" /></Field>
        <Field label="Tipo" htmlFor="dl-kind"><select id="dl-kind" value={form.kind} onChange={(event) => set("kind", event.target.value as DeliverableKind)} className={selectClass}>
          {Object.entries(DELIVERABLE_KIND).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></Field>
        <Field label="Canal" htmlFor="dl-channel"><Input id="dl-channel" list="dl-channels" value={form.channel} onChange={(event) => set("channel", event.target.value)} maxLength={40} />
          <datalist id="dl-channels">{CHANNELS.map((channel) => <option key={channel} value={channel} />)}</datalist></Field>
        <Field label="Prazo" htmlFor="dl-due"><Input id="dl-due" type="date" value={form.due_date} onChange={(event) => set("due_date", event.target.value)} /></Field>
        <Field label="Etapa" htmlFor="dl-status"><select id="dl-status" value={form.status} onChange={(event) => set("status", event.target.value as DeliverableStatus)} className={selectClass}>
          {COLUMNS.map((status) => <option key={status} value={status}>{DELIVERABLE_STATUS[status]}</option>)}
        </select></Field>
        <Field label="Responsável na agência" htmlFor="dl-owner" className="sm:col-span-2"><Input id="dl-owner" value={form.owner} onChange={(event) => set("owner", event.target.value)} maxLength={80} placeholder="Ex.: Ana (design)" /></Field>
        <Field label="Link da arte ou arquivo (o cliente vê)" htmlFor="dl-preview" className="sm:col-span-2"><Input id="dl-preview" type="url" value={form.preview_url} onChange={(event) => set("preview_url", event.target.value)} maxLength={1000} placeholder="https://… (Canva, Drive, imagem)" /></Field>
        <div className="space-y-1.5 sm:col-span-2"><div className="flex flex-wrap items-center justify-between gap-1"><Label htmlFor="dl-caption">Texto / legenda (o cliente vê e é o que vai publicado)</Label>
          <CaptionButton clientId={form.client_id} title={form.title} kind={form.kind} channel={form.channel} idea={form.notes} current={form.caption} onCaption={(caption) => set("caption", caption)} /></div><Textarea id="dl-caption" value={form.caption} onChange={(event) => set("caption", event.target.value)} maxLength={4000} rows={3} placeholder="A legenda como vai ser publicada" /></div>
        <PublishingSection client={selected} kind={form.kind} existing={existing} form={publish} onChange={(patch) => setPublish((current) => ({ ...current, ...patch }))} onPublished={onSaved} />
        <Field label="Briefing e observações internas" htmlFor="dl-notes" className="sm:col-span-2"><Textarea id="dl-notes" value={form.notes} onChange={(event) => set("notes", event.target.value)} maxLength={4000} rows={2} placeholder="Objetivo, referências… (o cliente não vê)" /></Field>
        {form.status === "review" ? <p className="rounded-xl bg-primary/10 p-3 text-xs text-muted-foreground sm:col-span-2">{linked
          ? "Na etapa Aprovação do cliente, esta peça aparece no link de aprovação do cliente."
          : "Crie o link de aprovação do cliente (em Clientes → Aprovação) para ele aprovar sem precisar de login."}</p> : null}
        {history.length ? <div className="space-y-1.5 sm:col-span-2"><p className="text-sm font-medium">Respostas do cliente</p>
          <ul className="space-y-1.5">{history.map((entry) => <li key={entry.id} className="flex items-start gap-2 rounded-xl border p-2 text-xs">
            {entry.decision === "approved" ? <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-400" aria-hidden="true" /> : <MessageSquareWarning className="mt-0.5 size-3.5 shrink-0 text-amber-400" aria-hidden="true" />}
            <span>{entry.decision === "approved" ? "Aprovou" : `Pediu ajuste: ${entry.comment}`}{entry.author ? ` · ${entry.author}` : ""} · {new Date(entry.created_at).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}</span>
          </li>)}</ul></div> : null}
        {error ? <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p> : null}
        <DialogFooter className="gap-2 sm:col-span-2 sm:justify-between">
          {existing ? <Button type="button" variant="ghost" onClick={() => void remove()} disabled={busy !== null}>{busy === "delete" ? <LoaderCircle className="animate-spin" /> : <Trash2 />}Excluir</Button> : <span />}
          <div className="flex gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancelar</Button>
            <Button type="submit" disabled={busy !== null || !form.client_id}>{busy === "save" ? <LoaderCircle className="animate-spin" /> : <CalendarCheck />}Salvar</Button></div>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
}

function ApprovalLinkDialog({ client, waiting, onClose, onChanged }: { client: AgencyClient; waiting: number; onClose: () => void; onChanged: () => void }) {
  const [token, setToken] = useState(client.approval_token)
  const [busy, setBusy] = useState<"create" | "revoke" | null>(null)
  const [error, setError] = useState("")
  const [copied, setCopied] = useState(false)
  const [confirmNew, setConfirmNew] = useState(false)
  const url = token ? approvalUrl(window.location.origin, token) : ""
  const message = `Olá${client.contact_name ? `, ${client.contact_name.split(" ")[0]}` : ""}! ${waiting ? `Tem ${waiting === 1 ? "1 peça" : `${waiting} peças`} esperando a sua aprovação.` : "Este é o seu link de aprovação de conteúdo."} É só abrir, ver e aprovar ou pedir ajuste: ${url}`
  const whatsapp = token ? whatsappLink(client.contact_phone, message) : null

  async function act(kind: "create" | "revoke") {
    setBusy(kind); setError(""); setCopied(false)
    try {
      const body = await call<{ client: AgencyClient }>(`/clients/${client.id}/approval-link`, { method: kind === "create" ? "POST" : "DELETE" })
      setToken(body.client.approval_token); setConfirmNew(false); onChanged()
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível concluir.") } finally { setBusy(null) }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(url); setCopied(true) } catch { setError("Não foi possível copiar. Selecione o link e copie.") }
  }

  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent className="sm:max-w-lg">
      <DialogHeader><DialogTitle>Link de aprovação · {client.name}</DialogTitle>
        <DialogDescription>O cliente abre o link, sem login, vê as peças na etapa “Aprovação do cliente” e aprova ou pede ajuste. A resposta move a entrega aqui.</DialogDescription></DialogHeader>
      <p className="text-sm">{waiting ? `${waiting} ${waiting === 1 ? "peça esperando" : "peças esperando"} a aprovação deste cliente.` : "Nenhuma peça na etapa Aprovação do cliente agora."}</p>
      {token ? <div className="space-y-3">
        <Input readOnly value={url} onFocus={(event) => event.currentTarget.select()} aria-label="Link de aprovação" />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => void copy()}>{copied ? <Check /> : <Copy />}{copied ? "Copiado" : "Copiar link"}</Button>
          {whatsapp ? <Button size="sm" variant="outline" asChild><a href={whatsapp} target="_blank" rel="noreferrer"><MessageCircle />Enviar no WhatsApp</a></Button> : null}
          <Button size="sm" variant="ghost" asChild><a href={url} target="_blank" rel="noreferrer"><ExternalLink />Ver como o cliente</a></Button>
        </div>
        {!whatsapp ? <p className="text-xs text-muted-foreground">Cadastre o WhatsApp do cliente para enviar o link com um toque.</p> : null}
        <div className="flex flex-wrap gap-2 border-t pt-3">
          {confirmNew
            ? <Button size="sm" variant="outline" onClick={() => void act("create")} disabled={busy !== null}>{busy === "create" ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}Confirmar: o link antigo para de funcionar</Button>
            : <Button size="sm" variant="ghost" onClick={() => setConfirmNew(true)}><RefreshCw />Gerar novo link</Button>}
          <Button size="sm" variant="ghost" onClick={() => void act("revoke")} disabled={busy !== null} className="text-destructive">{busy === "revoke" ? <LoaderCircle className="animate-spin" /> : <Trash2 />}Desativar link</Button>
        </div>
      </div> : <Button onClick={() => void act("create")} disabled={busy !== null}>{busy === "create" ? <LoaderCircle className="animate-spin" /> : <Link2 />}Criar link de aprovação</Button>}
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
    </DialogContent>
  </Dialog>
}
