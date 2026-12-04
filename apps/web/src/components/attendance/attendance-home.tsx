"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useState, useSyncExternalStore } from "react"
import { Activity, CircleAlert, Clock3, Copy, Headset, LoaderCircle, Plus, RefreshCw, Trash2, Workflow } from "lucide-react"
import { ImmersiveShell } from "@/components/app-shell/immersive-shell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { createFlow, deleteFlow, getOverview, getSettings, listFlows, saveSettings, type Overview, type ServerFlow, type Settings } from "@/lib/attendance/api"
import { emptyFlow, newId, templates } from "@/lib/attendance/catalog"
import { cn } from "@/lib/utils"
import { AttendanceNav } from "./attendance-nav"

const when = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo" })
const DAYS = [{ id: 1, label: "Seg" }, { id: 2, label: "Ter" }, { id: 3, label: "Qua" }, { id: 4, label: "Qui" }, { id: 5, label: "Sex" }, { id: 6, label: "Sáb" }, { id: 7, label: "Dom" }]
type Tab = "fluxos" | "atendimentos" | "filas"

function subscribe(listener: () => void) {
  window.addEventListener("hashchange", listener)
  return () => window.removeEventListener("hashchange", listener)
}

export function AttendanceHome({ hasWhatsApp }: { hasWhatsApp: boolean }) {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash, () => "")
  const tab: Tab = hash === "#atendimentos" ? "atendimentos" : hash === "#filas" ? "filas" : "fluxos"
  const title = { fluxos: "Fluxos de atendimento", atendimentos: "Atendimentos", filas: "Filas e horários" }[tab]
  return <ImmersiveShell label="KIARA Atendimento" sidebar={(close) => <AttendanceNav hasWhatsApp={hasWhatsApp} onNavigate={close} />}
    topBar={<><Headset className="size-4 shrink-0 text-sky-300" aria-hidden="true" /><h1 className="truncate text-sm font-semibold">{title}</h1></>}>
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6">
        {tab === "fluxos" ? <Flows hasWhatsApp={hasWhatsApp} /> : tab === "atendimentos" ? <Monitor hasWhatsApp={hasWhatsApp} /> : <QueuesAndHours />}
      </div>
    </div>
  </ImmersiveShell>
}

function Flows({ hasWhatsApp }: { hasWhatsApp: boolean }) {
  const router = useRouter()
  const [flows, setFlows] = useState<ServerFlow[] | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState("")

  useEffect(() => {
    listFlows().then(setFlows).catch((reason: unknown) => { setFlows([]); setError(reason instanceof Error ? reason.message : "Não foi possível carregar os fluxos.") })
  }, [])

  async function create(id: string) {
    setBusy(id); setError("")
    try {
      const made = id === "empty" ? emptyFlow() : templates.find((item) => item.id === id)!.build()
      const saved = await createFlow(made.name, made.definition)
      router.push(`/app/atendimento/${saved.id}`)
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível criar o fluxo."); setBusy("") }
  }
  async function duplicate(flow: ServerFlow) {
    setBusy(flow.id)
    try {
      // New option ids keep each copy's exits independent.
      const ids = new Map<string, string>()
      const definition = JSON.parse(JSON.stringify(flow.definition)) as ServerFlow["definition"]
      for (const node of definition.nodes) for (const key of ["options", "categories"]) {
        const list = node.config[key]
        if (Array.isArray(list)) node.config[key] = list.map((option: { id: string; label: string }) => { const id = newId("o"); ids.set(`${node.id}:${option.id}`, id); return { ...option, id } })
      }
      definition.edges = definition.edges.map((edge) => ({ ...edge, port: edge.port ? ids.get(`${edge.from}:${edge.port}`) ?? edge.port : undefined }))
      const saved = await createFlow(`${flow.name} (cópia)`.slice(0, 120), definition)
      setFlows((current) => [saved, ...(current ?? [])])
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível duplicar.") }
    setBusy("")
  }
  async function remove(flow: ServerFlow) {
    if (!window.confirm(`Apagar o fluxo "${flow.name}"? Conversas em andamento nele param de receber respostas automáticas.`)) return
    setBusy(flow.id)
    try { await deleteFlow(flow.id); setFlows((current) => (current ?? []).filter((item) => item.id !== flow.id)) }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível apagar.") }
    setBusy("")
  }

  return <div className="space-y-8">
    <section className="rounded-2xl border bg-card/60 p-5">
      <h2 className="text-base font-semibold">Atendimento automático no WhatsApp</h2>
      <p className="mt-1 text-sm text-muted-foreground">Monte o caminho da conversa com blocos: menu, coleta de dados, respostas da IA com o conhecimento da sua empresa e transferência para a fila certa (N1, N2, financeiro, recepção…).</p>
      <ul className="mt-3 grid gap-2 text-sm text-muted-foreground sm:grid-cols-3">
        <li className="rounded-xl bg-background/60 p-3"><b className="text-foreground">1. Monte</b> a partir de um modelo ou do zero.</li>
        <li className="rounded-xl bg-background/60 p-3"><b className="text-foreground">2. Teste</b> no simulador, como se fosse o cliente.</li>
        <li className="rounded-xl bg-background/60 p-3"><b className="text-foreground">3. Ative</b> e ele responde no seu WhatsApp conectado.</li>
      </ul>
      {!hasWhatsApp ? <p className="mt-3 flex items-start gap-2 rounded-xl border border-amber-400/30 bg-amber-400/5 p-3 text-sm text-amber-200"><CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />Para os fluxos responderem e para a equipe atender as transferências, sua conta também precisa do KIARA WhatsApp (conexão e caixa de entrada). Peça ao administrador.</p> : null}
    </section>
    {error ? <p role="alert" className="rounded-xl border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}
    <section aria-labelledby="meus-fluxos">
      <h2 id="meus-fluxos" className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted-foreground">Seus fluxos</h2>
      {flows === null ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" />Carregando…</p>
        : !flows.length ? <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">Nenhum fluxo ainda. Comece por um modelo abaixo.</p>
          : <ul className="grid gap-3 sm:grid-cols-2">{flows.map((flow) => <li key={flow.id} className="flex flex-col rounded-2xl border bg-card/60 p-4">
            <div className="flex items-start justify-between gap-3">
              <Link href={`/app/atendimento/${flow.id}`} className="min-w-0 font-semibold hover:text-primary"><span className="line-clamp-2">{flow.name}</span></Link>
              <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-xs font-medium", flow.enabled ? "bg-emerald-400/15 text-emerald-300" : "bg-muted text-muted-foreground")}>{flow.enabled ? "Ativo" : "Rascunho"}</span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">{flow.blocks} blocos{flow.updated_at ? ` · editado em ${when.format(new Date(flow.updated_at))}` : ""}</p>
            <div className="mt-4 flex gap-2">
              <Button asChild size="sm"><Link href={`/app/atendimento/${flow.id}`}><Workflow />Abrir</Link></Button>
              <Button size="sm" variant="outline" disabled={busy === flow.id} onClick={() => void duplicate(flow)}><Copy />Duplicar</Button>
              <Button size="sm" variant="ghost" className="ml-auto text-muted-foreground hover:text-destructive" disabled={busy === flow.id} onClick={() => void remove(flow)} aria-label={`Apagar ${flow.name}`}><Trash2 /></Button>
            </div>
          </li>)}</ul>}
    </section>
    <section aria-labelledby="novo-fluxo">
      <h2 id="novo-fluxo" className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted-foreground">Criar fluxo</h2>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {templates.map((template) => <li key={template.id}>
          <button type="button" disabled={Boolean(busy)} onClick={() => void create(template.id)} className="flex h-full w-full flex-col rounded-2xl border bg-card/40 p-4 text-left transition hover:border-primary/50 hover:bg-card disabled:opacity-60">
            <span className="font-semibold">{template.title}</span>
            <span className="mt-1 text-sm text-muted-foreground">{template.description}</span>
            <span className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-primary">{busy === template.id ? <LoaderCircle className="size-3.5 animate-spin" /> : <Plus className="size-3.5" />}Usar modelo</span>
          </button>
        </li>)}
        <li><button type="button" disabled={Boolean(busy)} onClick={() => void create("empty")} className="flex h-full w-full flex-col items-start justify-center rounded-2xl border border-dashed p-4 text-left transition hover:border-primary/50 disabled:opacity-60">
          <span className="font-semibold">Fluxo em branco</span><span className="mt-1 text-sm text-muted-foreground">Só o bloco Início, para montar do seu jeito.</span>
        </button></li>
      </ul>
    </section>
  </div>
}

const statusLabel = { waiting: "Aguardando o cliente", handoff: "Com a equipe", done: "Encerrado" } as const

function Monitor({ hasWhatsApp }: { hasWhatsApp: boolean }) {
  const [data, setData] = useState<Overview | null>(null)
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  const fetchOverview = () => getOverview().then((value) => { setData(value); setError("") })
    .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Não foi possível carregar."))
  function load() {
    setLoading(true)
    void fetchOverview().finally(() => setLoading(false))
  }
  useEffect(() => { void fetchOverview() }, [])
  return <div className="space-y-6">
    <div className="flex items-center justify-between gap-3">
      <p className="text-sm text-muted-foreground">Conversas que passaram pelos fluxos nos últimos 7 dias.</p>
      <Button size="sm" variant="outline" onClick={load} disabled={loading}><RefreshCw className={cn(loading && "animate-spin")} />Atualizar</Button>
    </div>
    {error ? <p role="alert" className="rounded-xl border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}
    {data ? <>
      <div className="grid grid-cols-3 gap-3">
        {(["handoff", "waiting", "done"] as const).map((key) => <div key={key} className="rounded-2xl border bg-card/60 p-4">
          <p className="text-xs text-muted-foreground">{statusLabel[key]}</p><p className="mt-1 text-2xl font-semibold tabular-nums">{data.counts[key] ?? 0}</p>
        </div>)}
      </div>
      {Object.keys(data.queues).length ? <div className="flex flex-wrap gap-2" aria-label="Conversas com a equipe por fila">
        {Object.entries(data.queues).map(([queue, total]) => <span key={queue} className="rounded-full border px-3 py-1 text-sm">{queue || "Equipe"} <b className="tabular-nums">{total}</b></span>)}
      </div> : null}
      {!data.items.length ? <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">Nenhum atendimento ainda. Ative um fluxo para começar.</p>
        : <ul className="divide-y rounded-2xl border bg-card/40">{data.items.map((item) => <li key={item.thread_id} className="flex flex-col gap-1 p-4 sm:flex-row sm:items-center sm:gap-4">
          <div className="min-w-0 flex-1">
            <p className="font-medium">{item.name || "Contato"} <span className="text-xs font-normal text-muted-foreground">· {item.flow}{item.protocol ? ` · protocolo ${item.protocol}` : ""}</span></p>
            {Object.keys(item.data).length ? <p className="truncate text-xs text-muted-foreground">{Object.entries(item.data).map(([key, value]) => `${key}: ${value}`).join(" · ")}</p> : null}
          </div>
          <span className={cn("w-fit rounded-full px-2 py-0.5 text-xs", item.status === "handoff" ? "bg-amber-400/15 text-amber-200" : item.status === "waiting" ? "bg-sky-400/15 text-sky-200" : "bg-muted text-muted-foreground")}>
            {item.status === "handoff" ? `Fila ${item.queue || "equipe"}` : statusLabel[item.status]}
          </span>
          <span className="text-xs text-muted-foreground">{when.format(new Date(item.updated_at))}</span>
          {hasWhatsApp && item.status === "handoff" ? <Button asChild size="sm" variant="outline"><Link href="/app/inbox">Atender</Link></Button> : null}
        </li>)}</ul>}
    </> : !error ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" />Carregando…</p> : null}
    <p className="flex items-start gap-2 text-xs text-muted-foreground"><Activity className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />Quando o fluxo transfere, a IA para naquela conversa e a equipe recebe um aviso na Central de aprovações com os dados coletados. Para devolver a conversa ao fluxo, use &quot;Retomar IA&quot; na caixa de entrada.</p>
  </div>
}

function QueuesAndHours() {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle")
  const [error, setError] = useState("")
  useEffect(() => { getSettings().then(setSettings).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Não foi possível carregar.")) }, [])
  if (!settings) return error ? <p role="alert" className="text-sm text-destructive">{error}</p> : <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" />Carregando…</p>
  const change = (next: Settings) => { setSettings(next); setState("idle") }
  async function save() {
    setState("saving"); setError("")
    try {
      const clean = { ...settings!, queues: settings!.queues.filter((queue) => queue.name.trim()).map((queue) => ({ ...queue, name: queue.name.trim() })) }
      setSettings(await saveSettings(clean)); setState("saved")
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível salvar."); setState("idle") }
  }
  return <div className="space-y-8">
    <section aria-labelledby="filas" className="space-y-3">
      <div><h2 id="filas" className="font-semibold">Filas de atendimento</h2><p className="text-sm text-muted-foreground">Para onde o bloco &quot;Transferir para atendente&quot; manda a conversa. Ex.: Suporte N1, Suporte N2, Financeiro, Recepção.</p></div>
      <ul className="space-y-2">{settings.queues.map((queue, index) => <li key={queue.id} className="grid gap-2 rounded-xl border bg-card/40 p-3 sm:grid-cols-[1fr_2fr_auto]">
        <Input aria-label="Nome da fila" value={queue.name} maxLength={60} placeholder="Suporte N1" onChange={(event) => change({ ...settings, queues: settings.queues.map((item, at) => at === index ? { ...item, name: event.target.value } : item) })} />
        <Input aria-label="Para que serve" value={queue.description} maxLength={200} placeholder="Para que serve esta fila" onChange={(event) => change({ ...settings, queues: settings.queues.map((item, at) => at === index ? { ...item, description: event.target.value } : item) })} />
        <Button variant="ghost" size="icon" aria-label={`Remover ${queue.name || "fila"}`} onClick={() => change({ ...settings, queues: settings.queues.filter((_, at) => at !== index) })}><Trash2 /></Button>
      </li>)}</ul>
      <Button variant="outline" size="sm" disabled={settings.queues.length >= 20} onClick={() => change({ ...settings, queues: [...settings.queues, { id: newId("q").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 40), name: "", description: "" }] })}><Plus />Adicionar fila</Button>
    </section>
    <section aria-labelledby="horario" className="space-y-3">
      <div><h2 id="horario" className="font-semibold">Horário de atendimento humano</h2><p className="text-sm text-muted-foreground">Usado pelo bloco &quot;Horário de atendimento&quot; (horário de Brasília). A IA e os menus respondem 24 horas.</p></div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Dias de atendimento">
        {DAYS.map((day) => { const on = settings.hours.days.includes(day.id); return <button key={day.id} type="button" aria-pressed={on}
          onClick={() => change({ ...settings, hours: { ...settings.hours, days: on ? settings.hours.days.filter((item) => item !== day.id) : [...settings.hours.days, day.id].sort() } })}
          className={cn("h-9 min-w-12 rounded-lg border px-3 text-sm", on ? "border-primary/60 bg-primary/15 text-foreground" : "text-muted-foreground")}>{day.label}</button> })}
      </div>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">Das <Input type="time" className="w-32" value={settings.hours.start} onChange={(event) => change({ ...settings, hours: { ...settings.hours, start: event.target.value } })} /></label>
        <label className="flex items-center gap-2">às <Input type="time" className="w-32" value={settings.hours.end} onChange={(event) => change({ ...settings, hours: { ...settings.hours, end: event.target.value } })} /></label>
      </div>
    </section>
    {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
    <div className="flex items-center gap-3">
      <Button onClick={() => void save()} disabled={state === "saving"}>{state === "saving" ? <LoaderCircle className="animate-spin" /> : <Clock3 />}Salvar filas e horário</Button>
      {state === "saved" ? <span role="status" className="text-sm text-emerald-300">Salvo.</span> : null}
    </div>
  </div>
}
