"use client"

import Link from "next/link"
import { useCallback, useEffect, useState } from "react"
import { Bot, Check, ChevronRight, CircleDollarSign, LoaderCircle, Megaphone, Pause, Play, RefreshCw, Save, Share2, Sparkles, Target } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import {
  CHANNELS, DEFAULT_AUTOPILOT, formatDateTime, formatMoney, monthLabel, parseMoney, TARGET_LABEL,
  type AdsCampaigns, type AdsStatus, type AgencyClient, type AutopilotSettings, type MarketingPlan, type PublishTarget, type SocialStatus,
} from "@/lib/marketing"
import { marketingCall } from "@/components/marketing/reports-workspace"

const selectClass = "h-8 w-full rounded-lg border border-input bg-background px-2.5 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm dark:bg-input/30"
type Tab = "social" | "autopilot" | "plan" | "ads"
const TABS: { key: Tab; label: string; icon: typeof Bot }[] = [
  { key: "social", label: "Redes sociais", icon: Share2 }, { key: "autopilot", label: "Piloto automático", icon: Bot },
  { key: "plan", label: "Plano de marketing", icon: Target }, { key: "ads", label: "Google Ads", icon: Megaphone },
]

const errorText = (problem: unknown, fallback: string) => problem instanceof Error ? problem.message : fallback

/** Clientes → Automação: where the client's posts go, the autopilot, the marketing plan and its Google Ads. */
export function ClientAutomationDialog({ client, onClose, onChanged }: { client: AgencyClient; onClose: () => void; onChanged: () => void }) {
  const [tab, setTab] = useState<Tab>("social")
  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent className="max-h-[94dvh] overflow-y-auto sm:max-w-3xl">
      <DialogHeader><DialogTitle className="flex items-center gap-2"><Bot className="size-5 text-primary" aria-hidden="true" />Automação · {client.name}</DialogTitle>
        <DialogDescription>Ligue as contas do cliente e deixe a Kiara planejar, criar, mandar para aprovação, publicar e acompanhar os anúncios.</DialogDescription></DialogHeader>
      <div role="tablist" aria-label="Partes da automação" className="flex gap-1 overflow-x-auto rounded-xl border p-1">
        {TABS.map(({ key, label, icon: Icon }) => <button key={key} role="tab" type="button" aria-selected={tab === key} onClick={() => setTab(key)}
          className={cn("inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-lg px-3 text-xs font-medium", tab === key ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}>
          <Icon className="size-3.5" aria-hidden="true" />{label}</button>)}
      </div>
      <div role="tabpanel">
        {tab === "social" ? <SocialTab client={client} onChanged={onChanged} /> : null}
        {tab === "autopilot" ? <AutopilotTab client={client} onChanged={onChanged} /> : null}
        {tab === "plan" ? <PlanTab client={client} onChanged={onChanged} /> : null}
        {tab === "ads" ? <AdsTab client={client} onChanged={onChanged} /> : null}
      </div>
    </DialogContent>
  </Dialog>
}

function Notice({ children, tone }: { children: React.ReactNode; tone?: "warn" | "ok" | "bad" }) {
  return <p className={cn("rounded-xl p-3 text-xs", tone === "warn" ? "bg-amber-400/10 text-amber-100" : tone === "ok" ? "bg-emerald-400/10 text-emerald-100"
    : tone === "bad" ? "bg-red-400/10 text-red-200" : "bg-muted/40 text-muted-foreground")}>{children}</p>
}

// ------------------------------------------------------------------ social

function SocialTab({ client, onChanged }: { client: AgencyClient; onChanged: () => void }) {
  const [status, setStatus] = useState<SocialStatus | null>(null)
  const [page, setPage] = useState(client.fb_page_id)
  const [insta, setInsta] = useState(client.ig_user_id)
  const [approval, setApproval] = useState(client.require_approval)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    let alive = true
    marketingCall<SocialStatus>("/social").then((body) => { if (alive) setStatus(body) }).catch((problem) => { if (alive) setError(errorText(problem, "Não foi possível carregar.")) })
    return () => { alive = false }
  }, [])

  async function save() {
    setBusy(true); setError(""); setSaved(false)
    try {
      await marketingCall(`/clients/${client.id}/channels`, { method: "PUT", body: JSON.stringify({ fb_page_id: page, ig_user_id: insta, require_approval: approval }) })
      setSaved(true); onChanged()
    } catch (problem) { setError(errorText(problem, "Não foi possível salvar.")) } finally { setBusy(false) }
  }

  if (!status) return error ? <Notice tone="bad">{error}</Notice> : <LoaderCircle className="mx-auto my-8 animate-spin text-muted-foreground" />
  if (!status.connected) return <div className="space-y-3">
    <Notice tone="warn">A agência ainda não conectou a Meta (Facebook e Instagram). Faça isso uma vez em Integrações; depois é só escolher aqui as contas de cada cliente.</Notice>
    <Button asChild><Link href="/app/marketing/integracoes"><ChevronRight />Ir para Integrações</Link></Button>
  </div>
  const instagrams = status.accounts.filter((account) => account.ig_user_id)
  return <div className="space-y-4">
    {status.problem ? <Notice tone="bad">{status.problem}</Notice> : null}
    <div className="grid gap-4 sm:grid-cols-2">
      <div className="space-y-1.5"><Label htmlFor="so-ig">Instagram do cliente</Label>
        <select id="so-ig" value={insta} onChange={(event) => setInsta(event.target.value)} className={selectClass}>
          <option value="">Não publicar no Instagram</option>
          {instagrams.map((account) => <option key={account.ig_user_id} value={account.ig_user_id}>@{account.ig_username || account.ig_user_id} ({account.page_name})</option>)}
        </select></div>
      <div className="space-y-1.5"><Label htmlFor="so-fb">Página do Facebook do cliente</Label>
        <select id="so-fb" value={page} onChange={(event) => setPage(event.target.value)} className={selectClass}>
          <option value="">Não publicar no Facebook</option>
          {status.accounts.map((account) => <option key={account.page_id} value={account.page_id}>{account.page_name}</option>)}
        </select></div>
    </div>
    {!instagrams.length ? <Notice>Nenhum Instagram profissional aparece. O Instagram precisa ser conta Profissional e estar ligado à Página do Facebook do cliente.</Notice> : null}
    <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={approval} onChange={(event) => setApproval(event.target.checked)} />
      <span>O cliente aprova antes de publicar<span className="block text-xs text-muted-foreground">Recomendado. A peça só sai depois do OK no link de aprovação; se ele aprovar depois do horário, sai na hora.</span></span></label>
    {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
    <div className="flex items-center gap-3"><Button onClick={() => void save()} disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : <Save />}Salvar contas</Button>
      {saved ? <span className="inline-flex items-center gap-1 text-sm text-emerald-300"><Check className="size-4" />Salvo</span> : null}</div>
  </div>
}

// ------------------------------------------------------------------ autopilot

function AutopilotTab({ client, onChanged }: { client: AgencyClient; onChanged: () => void }) {
  const stored = client.autopilot ?? {}
  const [form, setForm] = useState<AutopilotSettings>({ ...DEFAULT_AUTOPILOT, ...Object.fromEntries(Object.entries(stored).filter(([key]) => key in DEFAULT_AUTOPILOT)) })
  const [state, setState] = useState(stored)
  const [busy, setBusy] = useState<"save" | "run" | null>(null)
  const [error, setError] = useState("")
  const [message, setMessage] = useState("")
  const set = <K extends keyof AutopilotSettings>(key: K, value: AutopilotSettings[K]) => setForm((current) => ({ ...current, [key]: value }))
  const linked: Record<PublishTarget, boolean> = { instagram: Boolean(client.ig_user_id), facebook: Boolean(client.fb_page_id) }

  async function save(run: boolean) {
    setBusy(run ? "run" : "save"); setError(""); setMessage("")
    try {
      const body = await marketingCall<{ client: AgencyClient }>(`/clients/${client.id}/autopilot`, { method: "PUT", body: JSON.stringify(form) })
      setState(body.client.autopilot)
      if (run && form.enabled) {
        const result = await marketingCall<{ done: string[]; error: string; client: AgencyClient }>(`/clients/${client.id}/autopilot/run`, { method: "POST" })
        setState(result.client.autopilot)
        setMessage(result.error ? "" : result.done.length ? `Feito: ${result.done.join(", ")}. As artes vão aparecendo nas Entregas, uma por minuto.` : "Tudo em dia: nada novo para planejar agora.")
        if (result.error) setError(result.error)
      } else setMessage(form.enabled ? "Piloto automático ligado. A Kiara começa no próximo minuto." : "Piloto automático desligado.")
      onChanged()
    } catch (problem) { setError(errorText(problem, "Não foi possível salvar.")) } finally { setBusy(null) }
  }

  return <div className="space-y-4">
    <label className="flex items-start gap-3 rounded-2xl border p-3"><input type="checkbox" className="mt-1 size-5 accent-primary" checked={form.enabled} onChange={(event) => set("enabled", event.target.checked)} />
      <span><span className="font-medium">Ligar o piloto automático</span>
        <span className="block text-xs text-muted-foreground">Todo mês a Kiara monta o calendário com legendas, cria as artes, manda para o cliente aprovar, publica no horário e escreve o relatório do mês anterior.</span></span></label>
    <div className={cn("grid gap-4 sm:grid-cols-2", !form.enabled && "opacity-60")}>
      <div className="space-y-1.5"><Label htmlFor="ap-week">Posts por semana</Label>
        <select id="ap-week" value={form.posts_per_week} onChange={(event) => set("posts_per_week", Number(event.target.value))} className={selectClass}>
          {[1, 2, 3, 4, 5, 6, 7].map((count) => <option key={count} value={count}>{count} por semana</option>)}</select></div>
      <div className="space-y-1.5"><Label htmlFor="ap-day">Planejar o mês seguinte a partir do dia</Label>
        <select id="ap-day" value={form.plan_day} onChange={(event) => set("plan_day", Number(event.target.value))} className={selectClass}>
          {Array.from({ length: 28 }, (_, index) => index + 1).map((day) => <option key={day} value={day}>dia {day}</option>)}</select></div>
      <fieldset className="space-y-1.5 sm:col-span-2"><legend className="mb-1.5 text-sm font-medium">Canais do calendário</legend>
        <div className="flex flex-wrap gap-1.5">{CHANNELS.slice(0, 6).map((channel) => {
          const on = form.channels.includes(channel)
          return <button key={channel} type="button" aria-pressed={on} onClick={() => set("channels", on ? form.channels.filter((item) => item !== channel) : [...form.channels, channel])}
            className={cn("rounded-full border px-2.5 py-1 text-xs", on ? "border-primary bg-primary/15" : "text-muted-foreground hover:bg-muted/40")}>{channel}</button>
        })}</div></fieldset>
      <label className="flex items-start gap-2 text-sm sm:col-span-2"><input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={form.generate_art} onChange={(event) => set("generate_art", event.target.checked)} />
        <span>Criar as artes com IA<span className="block text-xs text-muted-foreground">Posts, stories e campanhas ganham uma imagem. Reels ficam com a equipe (precisam de vídeo).</span></span></label>
      <fieldset className="space-y-1.5"><legend className="mb-1.5 text-sm font-medium">Publicar sozinha em</legend>
        <div className="flex flex-wrap gap-1.5">{(["instagram", "facebook"] as PublishTarget[]).map((target) => {
          const on = form.publish_targets.includes(target)
          return <button key={target} type="button" aria-pressed={on} onClick={() => set("publish_targets", on ? form.publish_targets.filter((item) => item !== target) : [...form.publish_targets, target])}
            className={cn("rounded-full border px-2.5 py-1 text-xs disabled:opacity-40", on ? "border-primary bg-primary/15" : "text-muted-foreground hover:bg-muted/40")}>{TARGET_LABEL[target]}</button>
        })}</div>
        {form.publish_targets.some((target) => !linked[target]) ? <p className="text-xs text-muted-foreground">Contas não ligadas à Meta ficam em postagem assistida: no horário o post aparece como Pronto para postar e sai do celular em um toque.</p> : null}</fieldset>
      <div className="space-y-1.5"><Label htmlFor="ap-time">Horário das publicações</Label>
        <Input id="ap-time" type="time" value={form.publish_time} onChange={(event) => set("publish_time", event.target.value || "18:00")} /></div>
      <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="ap-focus">Foco fixo (opcional)</Label>
        <Textarea id="ap-focus" value={form.focus} onChange={(event) => set("focus", event.target.value)} maxLength={600} rows={2} placeholder="Ex.: sempre puxar para o pedido no WhatsApp; destacar o delivery" /></div>
      <label className="flex items-start gap-2 text-sm sm:col-span-2"><input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={form.monthly_report} onChange={(event) => set("monthly_report", event.target.checked)} />
        <span>Escrever o relatório do mês anterior no dia 1º<span className="block text-xs text-muted-foreground">Fica como rascunho em Relatórios para você revisar e publicar. Com o Google Ads ligado, já vem com o investimento e os cliques.</span></span></label>
    </div>
    <Notice>Como fica: {client.require_approval ? "as peças vão para a etapa Aprovação do cliente e só saem depois do OK no link de aprovação." : "o cliente não aprova antes, então as peças saem direto no horário."} Tudo que a Kiara cria aparece em Entregas com o responsável “Kiara” e pode ser editado antes de sair.</Notice>
    {state.last_run_at ? <p className="text-xs text-muted-foreground">Última execução: {formatDateTime(state.last_run_at)}{state.last_result ? ` · ${state.last_result}` : ""}
      {state.planned_month ? ` · planejado até ${monthLabel(state.planned_month)}` : ""}</p> : null}
    {state.last_error ? <Notice tone="bad">{state.last_error}</Notice> : null}
    {message ? <Notice tone="ok">{message}</Notice> : null}
    {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
    <div className="flex flex-wrap gap-2">
      <Button onClick={() => void save(true)} disabled={busy !== null || (form.enabled && !form.channels.length)}>{busy === "run" ? <LoaderCircle className="animate-spin" /> : <Play />}{busy === "run" ? "Planejando… (até 1 minuto)" : form.enabled ? "Salvar e rodar agora" : "Salvar"}</Button>
      {form.enabled ? <Button variant="outline" onClick={() => void save(false)} disabled={busy !== null}>{busy === "save" ? <LoaderCircle className="animate-spin" /> : <Save />}Só salvar</Button> : null}
    </div>
  </div>
}

// ------------------------------------------------------------------ marketing plan

const EMPTY_PLAN: MarketingPlan = { summary: "", audience: "", positioning: "", pillars: [], channels: [], goals: [], kpis: [], ads_budget: "", ads_strategy: "", next_90_days: [] }
const lines = (items: string[]) => items.join("\n")
const toLines = (text: string) => text.split("\n").map((item) => item.trim()).filter(Boolean)

function PlanTab({ client, onChanged }: { client: AgencyClient; onChanged: () => void }) {
  const [plan, setPlan] = useState<MarketingPlan>({ ...EMPTY_PLAN, ...client.plan })
  const [stamp, setStamp] = useState(client.plan?.generated_at ?? "")
  const [budget, setBudget] = useState("")
  const [notes, setNotes] = useState("")
  const [busy, setBusy] = useState<"generate" | "save" | null>(null)
  const [error, setError] = useState("")
  const [saved, setSaved] = useState(false)
  const has = Boolean(plan.summary || plan.pillars.length)
  const set = <K extends keyof MarketingPlan>(key: K, value: MarketingPlan[K]) => { setSaved(false); setPlan((current) => ({ ...current, [key]: value })) }

  async function generate() {
    setBusy("generate"); setError("")
    try {
      const body = await marketingCall<{ client: AgencyClient }>(`/clients/${client.id}/marketing-plan`, { method: "POST", body: JSON.stringify({ budget, notes }) })
      setPlan({ ...EMPTY_PLAN, ...body.client.plan }); setStamp(body.client.plan?.generated_at ?? ""); onChanged()
    } catch (problem) { setError(errorText(problem, "Não foi possível gerar.")) } finally { setBusy(null) }
  }
  async function save() {
    setBusy("save"); setError("")
    try { await marketingCall(`/clients/${client.id}/marketing-plan`, { method: "PUT", body: JSON.stringify(plan) }); setSaved(true); onChanged() }
    catch (problem) { setError(errorText(problem, "Não foi possível salvar.")) } finally { setBusy(null) }
  }

  return <div className="space-y-4">
    <div className="grid gap-3 rounded-2xl border p-3 sm:grid-cols-2">
      <div className="space-y-1.5"><Label htmlFor="pl-budget">Verba de anúncios do cliente (opcional)</Label>
        <Input id="pl-budget" value={budget} onChange={(event) => setBudget(event.target.value)} maxLength={200} placeholder="Ex.: R$ 1.000 por mês" /></div>
      <div className="space-y-1.5"><Label htmlFor="pl-notes">O que você quer no plano (opcional)</Label>
        <Input id="pl-notes" value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={1500} placeholder="Ex.: foco em delivery e Dia das Mães" /></div>
      <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
        <Button onClick={() => void generate()} disabled={busy !== null}>{busy === "generate" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}{busy === "generate" ? "Escrevendo o plano…" : has ? "Gerar de novo" : "Gerar plano com IA"}</Button>
        <span className="text-xs text-muted-foreground">{stamp ? `Gerado em ${formatDateTime(stamp)}. ` : ""}Usa o segmento, os objetivos e as observações do cliente.</span>
      </div>
    </div>
    {has ? <div className="grid gap-3">
      <PlanField label="Resumo" value={plan.summary} onChange={(value) => set("summary", value)} rows={3} />
      <div className="grid gap-3 sm:grid-cols-2">
        <PlanField label="Público" value={plan.audience} onChange={(value) => set("audience", value)} />
        <PlanField label="Posicionamento" value={plan.positioning} onChange={(value) => set("positioning", value)} />
      </div>
      <PlanField label="Pilares de conteúdo (um por linha: nome — o que postar)" rows={4}
        value={plan.pillars.map((item) => `${item.name} — ${item.description}`).join("\n")}
        onChange={(value) => set("pillars", toLines(value).slice(0, 8).map((line) => { const [name, ...rest] = line.split(/\s+[—-]\s+/); return { name: name.slice(0, 80), description: rest.join(" — ").slice(0, 600) } }))} />
      <PlanField label="Canais (um por linha: canal — papel — ritmo)" rows={3}
        value={plan.channels.map((item) => [item.name, item.role, item.frequency].filter(Boolean).join(" — ")).join("\n")}
        onChange={(value) => set("channels", toLines(value).slice(0, 8).map((line) => { const [name = "", role = "", frequency = ""] = line.split(/\s+[—-]\s+/); return { name: name.slice(0, 60), role: role.slice(0, 400), frequency: frequency.slice(0, 120) } }))} />
      <div className="grid gap-3 sm:grid-cols-2">
        <PlanField label="Metas (uma por linha)" value={lines(plan.goals)} onChange={(value) => set("goals", toLines(value).slice(0, 10))} />
        <PlanField label="Indicadores (um por linha)" value={lines(plan.kpis)} onChange={(value) => set("kpis", toLines(value).slice(0, 10))} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <PlanField label="Verba sugerida de anúncios" value={plan.ads_budget} onChange={(value) => set("ads_budget", value)} rows={1} />
        <PlanField label="Estratégia de anúncios" value={plan.ads_strategy} onChange={(value) => set("ads_strategy", value)} />
      </div>
      <PlanField label="Próximos 90 dias (um mês por linha)" value={lines(plan.next_90_days)} onChange={(value) => set("next_90_days", toLines(value).slice(0, 6))} />
      <Notice>O piloto automático segue os pilares e o posicionamento deste plano ao montar cada mês.</Notice>
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      <div className="flex items-center gap-3"><Button variant="outline" onClick={() => void save()} disabled={busy !== null}>{busy === "save" ? <LoaderCircle className="animate-spin" /> : <Save />}Salvar ajustes</Button>
        {saved ? <span className="inline-flex items-center gap-1 text-sm text-emerald-300"><Check className="size-4" />Salvo</span> : null}</div>
    </div> : error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
  </div>
}

function PlanField({ label, value, onChange, rows = 2 }: { label: string; value: string; onChange: (value: string) => void; rows?: number }) {
  return <label className="space-y-1.5 text-sm font-medium"><span>{label}</span>
    <Textarea value={value} onChange={(event) => onChange(event.target.value)} rows={rows} className="font-normal" /></label>
}

// ------------------------------------------------------------------ Google Ads

function AdsTab({ client, onChanged }: { client: AgencyClient; onChanged: () => void }) {
  const [status, setStatus] = useState<AdsStatus | null>(null)
  const [customer, setCustomer] = useState(client.google_ads_customer_id)
  const [data, setData] = useState<AdsCampaigns | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState("")
  const [budgets, setBudgets] = useState<Record<string, string>>({})

  const loadCampaigns = useCallback(async () => {
    try { setData(await marketingCall<AdsCampaigns>(`/clients/${client.id}/google-ads/campaigns`)) } catch (problem) { setError(errorText(problem, "Não foi possível carregar.")) }
  }, [client.id])

  useEffect(() => {
    let alive = true
    marketingCall<AdsStatus>("/ads/google").then((body) => { if (alive) setStatus(body) }).catch((problem) => { if (alive) setError(errorText(problem, "Não foi possível carregar.")) })
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load of the linked account's campaigns
    if (client.google_ads_customer_id) void loadCampaigns()
    return () => { alive = false }
  }, [client.google_ads_customer_id, loadCampaigns])

  async function act(key: string, run: () => Promise<AdsCampaigns | unknown>) {
    setBusy(key); setError("")
    try { const result = await run(); if (result && typeof result === "object" && "campaigns" in result) setData(result as AdsCampaigns) }
    catch (problem) { setError(errorText(problem, "Não foi possível concluir.")) } finally { setBusy(null) }
  }

  if (!status) return error ? <Notice tone="bad">{error}</Notice> : <LoaderCircle className="mx-auto my-8 animate-spin text-muted-foreground" />
  const money = <Notice><CircleDollarSign className="mr-1 inline size-3.5" aria-hidden="true" />O cliente paga os anúncios direto ao Google, com o cartão ou boleto cadastrado na conta Google Ads dele (Faturamento). A Kiara não cobra nem passa dinheiro: ela mostra os números, pausa e retoma campanhas e muda o orçamento diário.</Notice>
  if (!status.connected) return <div className="space-y-3">{money}
    <Notice tone="warn">A agência ainda não conectou o Google Ads. Faça isso uma vez em Integrações; depois é só escolher a conta de anúncios de cada cliente.</Notice>
    <Button asChild><Link href="/app/marketing/integracoes"><ChevronRight />Ir para Integrações</Link></Button></div>

  return <div className="space-y-4">
    {money}
    {status.problem ? <Notice tone="bad">{status.problem}</Notice> : null}
    <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
      <div className="flex-1 space-y-1.5"><Label htmlFor="ads-account">Conta do Google Ads deste cliente</Label>
        <select id="ads-account" value={customer} onChange={(event) => setCustomer(event.target.value)} className={selectClass}>
          <option value="">Nenhuma</option>
          {status.accounts.map((account) => <option key={account.customer_id} value={account.customer_id}>{account.name} · {account.customer_id.replace(/(\d{3})(\d{3})(\d{4})/, "$1-$2-$3")}</option>)}
        </select></div>
      <Button onClick={() => void act("link", async () => { await marketingCall(`/clients/${client.id}/google-ads`, { method: "PUT", body: JSON.stringify({ customer_id: customer }) }); onChanged(); if (customer) await loadCampaigns(); else setData(null) })}
        disabled={busy !== null || customer === client.google_ads_customer_id && Boolean(data)}>{busy === "link" ? <LoaderCircle className="animate-spin" /> : <Save />}Ligar conta</Button>
    </div>
    {data?.customer_id ? <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Este mês</h3>
        <span className="text-xs text-muted-foreground">{data.synced_at ? `Atualizado ${formatDateTime(data.synced_at)} · a Kiara atualiza a cada 6 horas` : "Ainda sem dados"}</span>
        <Button size="sm" variant="outline" className="ml-auto" onClick={() => void act("sync", () => marketingCall<AdsCampaigns>(`/clients/${client.id}/google-ads/sync`, { method: "POST" }))} disabled={busy !== null}>
          {busy === "sync" ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}Atualizar agora</Button>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[["Investido", formatMoney(data.totals.cost_cents)], ["Cliques", data.totals.clicks.toLocaleString("pt-BR")], ["Conversões", data.totals.conversions.toLocaleString("pt-BR")],
          ["Orçamento/dia ativo", formatMoney(data.totals.daily_budget_cents)]].map(([label, value]) => <div key={label} className="rounded-xl border p-2.5">
          <p className="text-[11px] text-muted-foreground">{label}</p><p className="text-base font-semibold tabular-nums">{value}</p></div>)}
      </div>
      {!data.campaigns.length ? <Notice>Nenhuma campanha nessa conta ainda. Crie as campanhas no Google Ads; elas aparecem aqui.</Notice> : <ul className="space-y-2">
        {data.campaigns.map((campaign) => {
          const enabled = campaign.status === "ENABLED"
          const typed = budgets[campaign.campaign_id] ?? (campaign.daily_budget_cents / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2 })
          return <li key={campaign.campaign_id} className="space-y-2 rounded-xl border p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className={cn("rounded-full border px-2 py-0.5 text-[11px]", enabled ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300" : "border-white/15 text-muted-foreground")}>{enabled ? "Ativa" : "Pausada"}</span>
              <span className="min-w-0 flex-1 truncate text-sm font-medium">{campaign.name}</span>
              <Button size="sm" variant="ghost" disabled={busy !== null}
                onClick={() => void act(`st-${campaign.campaign_id}`, () => marketingCall<AdsCampaigns>(`/clients/${client.id}/google-ads/campaigns/${campaign.campaign_id}/status`, { method: "POST", body: JSON.stringify({ status: enabled ? "PAUSED" : "ENABLED" }) }))}>
                {busy === `st-${campaign.campaign_id}` ? <LoaderCircle className="animate-spin" /> : enabled ? <Pause /> : <Play />}{enabled ? "Pausar" : "Retomar"}</Button>
            </div>
            <p className="text-xs text-muted-foreground">{formatMoney(campaign.cost_cents)} investidos · {campaign.clicks.toLocaleString("pt-BR")} cliques · {campaign.impressions.toLocaleString("pt-BR")} impressões · {campaign.conversions.toLocaleString("pt-BR")} conversões</p>
            <div className="flex flex-wrap items-center gap-2">
              <Label htmlFor={`bd-${campaign.campaign_id}`} className="text-xs">Orçamento por dia (R$)</Label>
              <Input id={`bd-${campaign.campaign_id}`} inputMode="decimal" value={typed} onChange={(event) => setBudgets((current) => ({ ...current, [campaign.campaign_id]: event.target.value }))} className="h-8 w-28" />
              {budgets[campaign.campaign_id] !== undefined ? <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => {
                const cents = parseMoney(budgets[campaign.campaign_id])
                if (!cents || cents < 100) { setError("Orçamento inválido: mínimo R$ 1,00 por dia."); return }
                void act(`bd-${campaign.campaign_id}`, async () => { const result = await marketingCall<AdsCampaigns>(`/clients/${client.id}/google-ads/campaigns/${campaign.campaign_id}/budget`, { method: "POST", body: JSON.stringify({ daily_budget_cents: cents }) }); setBudgets((current) => { const next = { ...current }; delete next[campaign.campaign_id]; return next }); return result })
              }}>{busy === `bd-${campaign.campaign_id}` ? <LoaderCircle className="animate-spin" /> : <Check />}Aplicar no Google</Button> : null}
            </div>
          </li>
        })}</ul>}
      <p className="text-xs text-muted-foreground">Os números deste cliente entram sozinhos no relatório mensal (investimento, cliques e conversões).</p>
    </section> : null}
    {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
  </div>
}
