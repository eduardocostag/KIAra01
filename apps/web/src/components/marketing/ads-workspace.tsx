"use client"

import Link from "next/link"
import { useCallback, useEffect, useState } from "react"
import { CheckCircle2, CircleDollarSign, LoaderCircle, MessageCircle, MousePointerClick, Pause, Play, RefreshCw, Sparkles, TrendingUp, Users, Wallet, X, type LucideIcon } from "lucide-react"
import { KiaraOrb } from "@/components/brand/kiara-orb"
import { PageHeader } from "@/components/app-shell/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { cn } from "@/lib/utils"
import { formatMoney, META_AD_GOALS, metaAdStatus, parseMoney, type AdLead, type AdsAdvice, type AdsEvent, type GoogleLaunch, type MarketingData, type MetaAd, type MetaAdGoal, type MetaAdsPanel } from "@/lib/marketing"

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/marketing${path}`, {
    ...init, headers: init?.body ? { "Content-Type": "application/json" } : undefined, cache: "no-store",
  })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(body?.error?.message || "Não foi possível concluir agora. Tente de novo em instantes.")
  return body as T
}

const reais = (cents: number | null | undefined) => cents == null ? "" : String((cents / 100).toFixed(2)).replace(".", ",")
const PERMISSION_LABEL: Record<string, string> = {
  ads_management: "criar anúncios", ads_read: "ler resultados", pages_manage_ads: "anunciar pela Página", leads_retrieval: "receber leads dos formulários",
}
const STAGE_LABEL: Record<string, string> = { new: "Novo", qualified: "Qualificado", contacted: "Em conversa", opportunity: "Negociando", won: "Venda", lost: "Perdido" }
const when = (iso: string) => {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ""
  const days = Math.floor((Date.now() - date.getTime()) / 86_400_000)
  const time = date.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })
  return days <= 0 ? `hoje ${time}` : days === 1 ? `ontem ${time}` : date.toLocaleDateString("pt-BR", { day: "2-digit", month: "short" })
}
type Tab = "overview" | "campaigns" | "approve" | "leads" | "strategy"
const settingsBody = (panel: MetaAdsPanel, change: Record<string, unknown> = {}) => ({
  ad_account_id: panel.ad_account?.id ?? "", address: panel.settings.address ?? "", radius_km: panel.settings.radius_km ?? 5,
  daily_budget_cents: panel.settings.daily_budget_cents ?? 2000, days: panel.settings.days ?? 7,
  max_cost_per_conversation_cents: panel.settings.max_cost_per_conversation_cents ?? 1500, goal: panel.settings.goal ?? "whatsapp",
  website: panel.settings.website ?? "", monthly_budget_cents: panel.settings.monthly_budget_cents ?? 0, pilot: Boolean(panel.settings.pilot), ...change,
})

/** Anúncios: everything about paid traffic in one place. Kiara suggests, follows the numbers, pauses what got expensive and
 * explains what she learned; the owner approves anything that spends money and sets the month's budget. */
export function AdsWorkspace() {
  const [clientId, setClientId] = useState("")
  const [strategyText, setStrategyText] = useState("")
  const [panel, setPanel] = useState<MetaAdsPanel | null>(null)
  const [tab, setTab] = useState<Tab>("overview")
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await call<MarketingData>("")
      const brand = data.clients[0]
      if (!brand) return
      setClientId(brand.id); setStrategyText(brand.plan?.ads_strategy || "")
      setPanel(await call<MetaAdsPanel>(`/clients/${brand.id}/meta-ads`)); setError("")
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível carregar.") }
    finally { setLoading(false) }
  }, [])

  // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
  useEffect(() => { void load() }, [load])

  async function act(key: string, path: string, init?: RequestInit) {
    setBusy(key); setError("")
    try { setPanel(await call<MetaAdsPanel>(path, { method: "POST", ...init })) }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível concluir.") }
    finally { setBusy("") }
  }

  const ready = Boolean(panel?.meta_connected && panel.ad_account && panel.settings.latitude != null)
  const suggestions = panel?.ads.filter((ad) => (ad.status === "suggested" && !ad.auto_launch) || ad.status === "failed") ?? []
  const running = panel?.ads.filter((ad) => (ad.status === "suggested" && ad.auto_launch) || !["suggested", "failed", "dismissed"].includes(ad.status)) ?? []
  const google = panel?.google ?? []
  const toggle = (ad: MetaAd, resume: boolean) => act(`run-${ad.id}`, `/meta-ads/${ad.id}/${resume ? "resume" : "pause"}`)

  const actions = <>
    <Button variant="outline" size="sm" onClick={() => clientId ? void act("sync", `/clients/${clientId}/meta-ads/sync`) : void load()} disabled={loading || !!busy} aria-label="Atualizar">
      {loading || busy === "sync" ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}</Button>
    {ready ? <Button size="sm" onClick={() => { setTab("approve"); void act("suggest", `/clients/${clientId}/meta-ads/suggest`) }} disabled={!!busy}>
      {busy === "suggest" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}Pedir sugestões</Button> : null}
  </>

  return <div className="mx-auto w-full max-w-6xl space-y-5">
    <PageHeader eyebrow="KIARA Marketing" title="Anúncios"
      description="A Kiara cuida do seu tráfego pago no Instagram e Facebook. Você aprova o que gasta dinheiro." actions={actions} />
    {error ? <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}
    {!panel ? (loading ? <div className="h-32 animate-pulse rounded-2xl border bg-muted/20" /> : null) : <>
      {!panel.meta_connected || !panel.page_linked || !panel.instagram_linked ? <Notice>
        Conecte o Facebook e o Instagram da empresa para anunciar. <Link className="underline" href="/app/marketing/integracoes">Abrir Integrações</Link>
      </Notice> : null}
      {panel.problem ? <Notice tone="bad">{panel.problem}</Notice> : null}
      {panel.missing_permissions.length ? <Notice>
        O acesso da Meta ainda não permite {panel.missing_permissions.map((name) => PERMISSION_LABEL[name] || name).join(", ")}.
        Gere o token de novo marcando essas permissões em <Link className="underline" href="/app/marketing/integracoes">Integrações</Link>.
      </Notice> : null}
      {panel.meta_connected && !ready ? <Settings panel={panel} clientId={clientId} onSaved={setPanel} title="Configurar anúncios" /> : null}
      {ready ? <>
        <Pilot panel={panel} busy={busy === "pilot"} onBudget={() => setTab("strategy")} onToggle={async () => {
          setBusy("pilot"); setError("")
          try { setPanel(await call<MetaAdsPanel>(`/clients/${clientId}/meta-ads/settings`, { method: "PUT", body: JSON.stringify(settingsBody(panel, { pilot: !panel.settings.pilot })) })) }
          catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível concluir.") } finally { setBusy("") }
        }} />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
          <Metric icon={Wallet} label="Investido" value={formatMoney(panel.totals.spend_cents)} />
          <Metric icon={MessageCircle} label="Conversas" value={String(panel.totals.conversations)}
            hint={panel.totals.cost_per_conversation_cents != null ? `${formatMoney(panel.totals.cost_per_conversation_cents)} cada` : "WhatsApp e Direct"} />
          <Metric icon={MousePointerClick} label="Visitas ao site" value={String(panel.totals.clicks ?? 0)} />
          <Metric icon={Users} label="Leads no CRM" value={String(panel.totals.leads)} />
          <Metric icon={CheckCircle2} label="Vendas" value={String(panel.totals.sales)}
            hint={panel.totals.sales_value_cents ? formatMoney(panel.totals.sales_value_cents) : "marque no CRM"} />
          <Metric icon={TrendingUp} label="Retorno" value={panel.totals.return_ratio ? `${String(panel.totals.return_ratio).replace(".", ",")}×` : "—"}
            hint={panel.totals.return_ratio ? "em vendas por R$ 1" : "vendas ÷ investido"} />
        </div>
        <Tabs value={tab} onValueChange={(value) => setTab(value as Tab)} className="gap-4">
          <TabsList className="flex h-auto w-full justify-start gap-1 overflow-x-auto rounded-none border-b bg-transparent p-0">
            {([["overview", "Visão geral"], ["campaigns", "Campanhas"], ["approve", "Para aprovar"], ["leads", "Leads dos anúncios"], ["strategy", "Estratégia"]] as [Tab, string][]).map(([value, label]) =>
              <TabsTrigger key={value} value={value} className="h-10 shrink-0 flex-none rounded-none border-0 border-b-2 border-transparent px-3 data-active:border-primary data-active:bg-transparent data-active:text-primary data-active:shadow-none">
                {label}{value === "approve" && suggestions.length ? <span className="ml-1.5 rounded-full bg-primary px-1.5 text-[11px] text-primary-foreground">{suggestions.length}</span> : null}
              </TabsTrigger>)}
          </TabsList>

          <TabsContent value="overview" className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
            <div className="min-w-0 space-y-4">
              <Box title="Esperando você">
                {suggestions.length ? <ul className="divide-y">{suggestions.slice(0, 3).map((ad) => <li key={ad.id} className="flex items-center gap-3 py-3 first:pt-0 last:pb-0">
                  <Thumb ad={ad} />
                  <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">Impulsionar “{ad.title}”</p>
                    <p className="line-clamp-2 text-xs text-muted-foreground">{META_AD_GOALS[ad.goal ?? "whatsapp"].label} · {formatMoney(ad.daily_budget_cents)}/dia por {ad.days} dias · até {ad.radius_km} km</p></div>
                  <Button size="sm" onClick={() => setTab("approve")}>Ver</Button>
                </li>)}</ul> : <p className="text-sm text-muted-foreground">Nada esperando por você. A Kiara avisa quando um post merecer anúncio.</p>}
              </Box>
              <Box title="Campanhas no ar" action={running.length > 5 ? <button type="button" className="text-xs text-muted-foreground underline" onClick={() => setTab("campaigns")}>ver todas</button> : null}>
                {running.length ? <CampaignTable ads={running.slice(0, 5)} /> : <p className="text-sm text-muted-foreground">Nenhum anúncio ainda. Aprove uma sugestão para começar.</p>}
              </Box>
            </div>
            <div className="min-w-0 space-y-4">
              <Box title="O que a Kiara fez"><Events events={panel.events ?? []} /></Box>
              <Box title="O que a Kiara aprendeu"><Advice items={panel.learnings ?? []} empty="Ela aprende com os números dos seus anúncios. Aparece aqui depois dos primeiros dias." /></Box>
            </div>
          </TabsContent>

          <TabsContent value="campaigns" className="space-y-4">
            {running.length ? <ul className="space-y-2">{running.map((ad) => <RunningAd key={ad.id} ad={ad} busy={busy} onToggle={(resume) => void toggle(ad, resume)} />)}</ul>
              : <p className="text-sm text-muted-foreground">Nenhum anúncio ainda.</p>}
            {google.length ? <Box title="No Google"><GoogleLaunches items={google} /></Box> : null}
          </TabsContent>

          <TabsContent value="approve">
            {suggestions.length ? <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {suggestions.map((ad) => <Suggestion key={ad.id} ad={ad} busy={busy} hasSite={Boolean(panel.settings.website)} onApprove={(body) => act(`approve-${ad.id}`, `/meta-ads/${ad.id}/approve`, { body: JSON.stringify(body) })}
                onDismiss={() => act(`dismiss-${ad.id}`, `/meta-ads/${ad.id}/dismiss`)} />)}
            </div> : <p className="text-sm text-muted-foreground">Nenhuma sugestão agora. A Kiara sugere quando um post se destaca, ou toque em Pedir sugestões.</p>}
          </TabsContent>

          <TabsContent value="leads">{tab === "leads" ? <Leads clientId={clientId} /> : null}</TabsContent>

          <TabsContent value="strategy" className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_380px]">
            <Settings panel={panel} clientId={clientId} onSaved={setPanel} title="Verba e regras" />
            <div className="min-w-0 space-y-4">
              <Box title="Próximos passos"><Advice items={panel.plan ?? []} empty="Tudo em ordem por aqui." /></Box>
              {strategyText ? <Box title="Do seu plano de marketing"><p className="whitespace-pre-line text-sm text-muted-foreground">{strategyText}</p></Box> : null}
            </div>
          </TabsContent>
        </Tabs>
      </> : null}
    </>}
  </div>
}

function Notice({ children, tone }: { children: React.ReactNode; tone?: "bad" }) {
  return <p className={cn("rounded-xl border p-3 text-sm", tone === "bad" ? "border-red-400/30 bg-red-400/5 text-red-500 dark:text-red-200" : "border-amber-400/30 bg-amber-400/5 text-amber-700 dark:text-amber-100")}>{children}</p>
}

function Box({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return <section className="rounded-2xl border bg-card/60 p-4">
    <div className="mb-3 flex items-center justify-between gap-2"><h2 className="text-sm font-semibold">{title}</h2>{action}</div>
    {children}
  </section>
}

function Metric({ icon: Icon, label, value, hint }: { icon: LucideIcon; label: string; value: string; hint?: string }) {
  return <div className="rounded-2xl border bg-card/60 p-3.5">
    <div className="flex items-center gap-1.5 text-xs text-muted-foreground"><Icon className="size-3.5 text-primary" aria-hidden="true" />{label}</div>
    <p className="mt-1.5 text-xl font-semibold tabular-nums">{value}</p>
    {hint ? <p className="mt-0.5 truncate text-xs text-muted-foreground">{hint}</p> : null}
  </div>
}

/** The month's budget and what Kiara does on her own vs. what waits for the owner. */
function Pilot({ panel, busy, onBudget, onToggle }: { panel: MetaAdsPanel; busy: boolean; onBudget: () => void; onToggle: () => void }) {
  const on = Boolean(panel.settings.pilot)
  const month = panel.month
  const budget = month?.budget_cents ?? 0
  const used = month ? month.spent_cents : 0
  const share = budget ? Math.min(100, Math.round((used / budget) * 100)) : 0
  return <section className="flex flex-col gap-4 rounded-2xl border bg-gradient-to-r from-primary/10 to-transparent p-4 sm:flex-row sm:items-center">
    <KiaraOrb size="sm" mood="acting" className="shrink-0" />
    <div className="min-w-0 flex-1">
      <h2 className="text-sm font-semibold">{on ? "Piloto de tráfego ligado" : "A Kiara está cuidando dos seus anúncios"}</h2>
      {budget ? <>
        <p className="text-xs text-muted-foreground">Verba do mês: <b className="text-foreground">{formatMoney(used)} de {formatMoney(budget)}</b>
          {` · faltam ${month?.days_left} dias`}{month?.pace ? ` · ${month.pace}` : ""}</p>
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary" style={{ width: `${share}%` }} /></div>
      </> : <p className="text-xs text-muted-foreground">Sem verba do mês definida. <button type="button" onClick={onBudget} className="underline">Definir verba</button> e a Kiara nunca passa dela.</p>}
      <div className="mt-2.5 flex flex-wrap gap-1.5">
        {(on ? ["Pausa o que ficar caro", "Move verba para o que funciona", "Troca anúncio cansado", "Aumenta o que está barato, dentro da verba"]
          : ["Pausa o que ficar caro", "Sugere os posts que foram bem", "Leads do formulário viram contato"]).map((item) =>
          <span key={item} className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">{item}</span>)}
        <span className="rounded-full bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-200">{on ? "Nunca passa da verba do mês" : "Gastar dinheiro: pede para você"}</span>
      </div>
      {!on && budget ? <p className="mt-2 text-xs text-muted-foreground">Ligue o piloto e a Kiara ajusta a verba entre os anúncios sozinha, sem passar do valor do mês.</p> : null}
    </div>
    {budget ? <Button size="sm" variant={on ? "outline" : "default"} onClick={onToggle} disabled={busy} className="shrink-0">
      {busy ? <LoaderCircle className="animate-spin" /> : on ? <Pause /> : <Play />}{on ? "Desligar piloto" : "Ligar piloto"}</Button> : null}
  </section>
}

function Events({ events }: { events: AdsEvent[] }) {
  if (!events.length) return <p className="text-sm text-muted-foreground">Cada ação da Kiara aparece aqui, com o motivo.</p>
  const tone: Record<string, string> = { paused: "bg-amber-500", failed: "bg-red-500", leads: "bg-emerald-500", live: "bg-emerald-500", created: "bg-primary", budget: "bg-primary", replaced: "bg-sky-500" }
  return <ul className="divide-y">{events.slice(0, 6).map((event, index) => <li key={index} className="flex gap-2.5 py-2.5 first:pt-0 last:pb-0">
    <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", tone[event.kind] ?? "bg-muted-foreground")} />
    <div className="min-w-0 text-sm"><p className="font-medium">{event.title}</p>
      <p className="text-xs text-muted-foreground">{[event.detail, when(event.at)].filter(Boolean).join(" · ")}</p></div>
  </li>)}</ul>
}

function Advice({ items, empty }: { items: AdsAdvice[]; empty: string }) {
  if (!items.length) return <p className="text-sm text-muted-foreground">{empty}</p>
  return <ul className="divide-y">{items.map((item) => <li key={item.title} className="py-2.5 first:pt-0 last:pb-0 text-sm">
    <p className={cn("font-medium", item.tone === "warn" && "text-amber-700 dark:text-amber-200")}>{item.title}</p>
    <p className="text-xs text-muted-foreground">{item.detail}</p>
  </li>)}</ul>
}

function CampaignTable({ ads }: { ads: MetaAd[] }) {
  return <div className="-mx-1 overflow-x-auto"><table className="w-full text-sm">
    <thead><tr className="text-left text-xs text-muted-foreground">
      <th className="px-1 pb-2 font-medium">Anúncio</th><th className="hidden px-1 pb-2 font-medium sm:table-cell">Objetivo</th><th className="hidden px-1 pb-2 font-medium sm:table-cell">Status</th>
      <th className="px-1 pb-2 text-right font-medium">Gasto</th><th className="px-1 pb-2 text-right font-medium">Result.</th><th className="px-1 pb-2 text-right font-medium">Custo</th></tr></thead>
    <tbody>{ads.map((ad) => { const status = metaAdStatus(ad); return <tr key={ad.id} className="border-t">
      <td className="max-w-[160px] truncate px-1 py-2"><span className={cn("mr-1.5 inline-block size-1.5 rounded-full align-middle sm:hidden", ad.status === "active" ? "bg-emerald-500" : "bg-muted-foreground")} aria-hidden="true" />{ad.title}</td>
      <td className="hidden px-1 py-2 text-muted-foreground sm:table-cell">{META_AD_GOALS[ad.goal ?? "whatsapp"].short}</td>
      <td className="hidden px-1 py-2 sm:table-cell"><span className={cn("whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px]", status.tone)}>{status.label}</span></td>
      <td className="px-1 py-2 text-right tabular-nums">{formatMoney(ad.spend_cents)}</td>
      <td className="px-1 py-2 text-right tabular-nums">{ad.results}</td>
      <td className="px-1 py-2 text-right tabular-nums">{ad.cost_per_result_cents != null ? formatMoney(ad.cost_per_result_cents) : "—"}</td>
    </tr> })}</tbody>
  </table></div>
}

function Leads({ clientId }: { clientId: string }) {
  const [leads, setLeads] = useState<AdLead[] | null>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    let alive = true
    call<{ leads: AdLead[] }>(`/clients/${clientId}/meta-ads/leads`).then((body) => { if (alive) setLeads(body.leads) })
      .catch((problem) => { if (alive) setError(problem instanceof Error ? problem.message : "Não foi possível carregar.") })
    return () => { alive = false }
  }, [clientId])
  if (error) return <p role="alert" className="text-sm text-destructive">{error}</p>
  if (!leads) return <div className="h-24 animate-pulse rounded-2xl border bg-muted/20" />
  if (!leads.length) return <p className="text-sm text-muted-foreground">Quem chamar pelo anúncio ou preencher o formulário da Meta aparece aqui e no CRM.</p>
  return <ul className="divide-y rounded-2xl border bg-card/60">{leads.map((lead) => <li key={lead.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 p-3">
    <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{lead.name || lead.phone || "Contato"}</p>
      <p className="truncate text-xs text-muted-foreground">{[lead.source, lead.ad_title && `“${lead.ad_title}”`, when(lead.at)].filter(Boolean).join(" · ")}</p></div>
    <span className="rounded-full border px-2 py-0.5 text-[11px] text-muted-foreground">{STAGE_LABEL[lead.stage] ?? lead.stage}{lead.value_cents ? ` · ${formatMoney(lead.value_cents)}` : ""}</span>
    <Link href={`/app/leads/${encodeURIComponent(lead.id)}`} className="text-xs text-primary underline">Abrir</Link>
  </li>)}</ul>
}

/** Ad account, the month's budget, where the business is and the defaults. */
function Settings({ panel, clientId, onSaved, title }: { panel: MetaAdsPanel; clientId: string; onSaved: (panel: MetaAdsPanel) => void; title: string }) {
  const s = panel.settings
  const [form, setForm] = useState({
    ad_account_id: panel.ad_account?.id || (panel.ad_accounts.length === 1 ? panel.ad_accounts[0].id : ""),
    monthly: s.monthly_budget_cents ? reais(s.monthly_budget_cents) : "",
    address: s.address || "", radius_km: String(s.radius_km ?? 5), budget: reais(s.daily_budget_cents ?? 2000), days: String(s.days ?? 7),
    limit: reais(s.max_cost_per_conversation_cents ?? 1500), goal: (s.goal ?? "whatsapp") as MetaAdGoal, website: s.website || "",
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [saved, setSaved] = useState(false)
  const set = (key: keyof typeof form, value: string) => { setSaved(false); setForm((current) => ({ ...current, [key]: value })) }

  async function save(event: React.FormEvent) {
    event.preventDefault()
    const budget = parseMoney(form.budget), limit = parseMoney(form.limit)
    const monthly = form.monthly.trim() ? parseMoney(form.monthly) : 0
    if (!form.ad_account_id) return setError("Escolha a conta de anúncios.")
    if (!budget || !limit || monthly == null) return setError("Informe os valores em reais.")
    setBusy(true); setError("")
    try {
      onSaved(await call<MetaAdsPanel>(`/clients/${clientId}/meta-ads/settings`, { method: "PUT", body: JSON.stringify({
        ad_account_id: form.ad_account_id, address: form.address.trim(), radius_km: Number(form.radius_km) || 5,
        daily_budget_cents: budget, days: Number(form.days) || 7, max_cost_per_conversation_cents: limit,
        goal: form.goal, website: form.website.trim(), monthly_budget_cents: monthly, pilot: Boolean(panel.settings.pilot) && monthly > 0,
      }) }))
      setSaved(true)
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível salvar.") } finally { setBusy(false) }
  }

  return <section className="rounded-2xl border bg-card/60 p-4">
    <h2 className="text-sm font-semibold">{title}</h2>
    <form onSubmit={save} className="mt-4 grid gap-4 sm:grid-cols-2">
      <div className="grid gap-1.5 sm:col-span-2"><Label htmlFor="ad-monthly"><CircleDollarSign className="size-4 text-primary" />Verba do mês (R$)</Label>
        <Input id="ad-monthly" inputMode="decimal" value={form.monthly} onChange={(event) => set("monthly", event.target.value)} placeholder="Ex.: 600" />
        <p className="text-xs text-muted-foreground">O máximo para todos os anúncios no mês. Vazio: sem limite mensal.</p></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-account">Conta de anúncios</Label>
        <select id="ad-account" value={form.ad_account_id} onChange={(event) => set("ad_account_id", event.target.value)}
          className="h-8 rounded-lg border border-input bg-background px-2.5 text-sm dark:bg-input/30">
          <option value="">Escolha…</option>
          {panel.ad_accounts.map((account) => <option key={account.id} value={account.id} disabled={!account.active}>
            {account.name || account.id}{account.currency !== "BRL" ? ` (${account.currency})` : ""}{account.active ? "" : " · inativa"}</option>)}
        </select>
        {!panel.ad_accounts.length ? <p className="text-xs text-muted-foreground">Nenhuma conta encontrada. Crie uma no Gerenciador de Anúncios da Meta, com moeda em reais.</p> : null}
      </div>
      <div className="grid gap-1.5"><Label htmlFor="ad-goal">Objetivo padrão</Label>
        <GoalSelect id="ad-goal" value={form.goal} onChange={(goal) => set("goal", goal)} /></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-site">Site da empresa {form.goal === "website" ? "" : "(opcional)"}</Label>
        <Input id="ad-site" value={form.website} onChange={(event) => set("website", event.target.value)} maxLength={500} placeholder="www.suaempresa.com.br" /></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-address">Endereço do negócio</Label>
        <Input id="ad-address" value={form.address} onChange={(event) => set("address", event.target.value)} maxLength={300} placeholder="Rua, número, cidade" /></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-radius">Raio (km)</Label>
        <Input id="ad-radius" type="number" min={1} max={80} value={form.radius_km} onChange={(event) => set("radius_km", event.target.value)} /></div>
      <div className="grid grid-cols-2 gap-3">
        <div className="grid gap-1.5"><Label htmlFor="ad-budget">R$ por dia</Label>
          <Input id="ad-budget" inputMode="decimal" value={form.budget} onChange={(event) => set("budget", event.target.value)} /></div>
        <div className="grid gap-1.5"><Label htmlFor="ad-days">Dias</Label>
          <Input id="ad-days" type="number" min={1} max={30} value={form.days} onChange={(event) => set("days", event.target.value)} /></div>
      </div>
      <div className="grid gap-1.5 sm:col-span-2"><Label htmlFor="ad-limit">Pausar se cada conversa ou visita passar de (R$)</Label>
        <Input id="ad-limit" inputMode="decimal" value={form.limit} onChange={(event) => set("limit", event.target.value)} className="sm:max-w-[200px]" /></div>
      {error ? <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p> : null}
      <div className="flex items-center gap-3 sm:col-span-2"><Button type="submit" size="sm" disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : null}Salvar</Button>
        {saved ? <span className="text-sm text-emerald-600 dark:text-emerald-300">Salvo</span> : null}</div>
    </form>
  </section>
}

function Thumb({ ad }: { ad: MetaAd }) {
  if (!ad.preview) return <div className="size-12 shrink-0 rounded-lg bg-muted" />
  return ad.preview_kind === "video"
    ? <video src={ad.preview} muted playsInline className="size-12 shrink-0 rounded-lg object-cover" />
    // eslint-disable-next-line @next/next/no-img-element -- the brand's own post art, any host
    : <img src={ad.preview} alt="" className="size-12 shrink-0 rounded-lg object-cover" />
}

function Preview({ ad }: { ad: MetaAd }) {
  if (!ad.preview) return <div className="aspect-square w-full rounded-xl bg-muted/30" />
  return ad.preview_kind === "video"
    ? <video src={ad.preview} muted playsInline className="aspect-square w-full rounded-xl object-cover" />
    // eslint-disable-next-line @next/next/no-img-element -- the brand's own post art, any host
    : <img src={ad.preview} alt="" className="aspect-square w-full rounded-xl object-cover" />
}

function GoalSelect({ id, value, onChange, hasSite = true }: { id: string; value: MetaAdGoal; onChange: (goal: MetaAdGoal) => void; hasSite?: boolean }) {
  return <select id={id} value={value} onChange={(event) => onChange(event.target.value as MetaAdGoal)}
    className="h-8 rounded-lg border border-input bg-background px-2.5 text-sm dark:bg-input/30">
    {(Object.entries(META_AD_GOALS) as [MetaAdGoal, (typeof META_AD_GOALS)[MetaAdGoal]][]).map(([key, goal]) =>
      <option key={key} value={key} disabled={key === "website" && !hasSite}>{goal.label}{key === "website" && !hasSite ? " (informe o site em Estratégia)" : ""}</option>)}
  </select>
}

function Suggestion({ ad, busy, hasSite, onApprove, onDismiss }: {
  ad: MetaAd; busy: string; hasSite: boolean; onApprove: (body: { daily_budget_cents: number; days: number; radius_km: number; goal: MetaAdGoal }) => void; onDismiss: () => void
}) {
  const [goal, setGoal] = useState<MetaAdGoal>(ad.goal ?? "whatsapp")
  const [budget, setBudget] = useState(reais(ad.daily_budget_cents))
  const [days, setDays] = useState(String(ad.days))
  const [confirm, setConfirm] = useState(false)
  const cents = parseMoney(budget) || 0
  const total = cents * (Number(days) || 0)
  const working = busy === `approve-${ad.id}` || busy === `dismiss-${ad.id}`

  return <article className="flex flex-col gap-3 rounded-2xl border bg-card/60 p-3">
    <Preview ad={ad} />
    <div><h3 className="text-sm font-semibold">{ad.title}</h3><p className="text-xs text-muted-foreground">{ad.reason}</p></div>
    {ad.status === "failed" && ad.error ? <p className="text-xs text-red-500 dark:text-red-300">{ad.error}</p> : null}
    <div className="grid gap-1"><Label htmlFor={`g-${ad.id}`} className="text-xs">Objetivo</Label>
      <GoalSelect id={`g-${ad.id}`} value={goal} hasSite={hasSite} onChange={(next) => { setConfirm(false); setGoal(next) }} /></div>
    <div className="grid grid-cols-2 gap-2">
      <div className="grid gap-1"><Label htmlFor={`b-${ad.id}`} className="text-xs">R$ por dia</Label>
        <Input id={`b-${ad.id}`} inputMode="decimal" value={budget} onChange={(event) => { setConfirm(false); setBudget(event.target.value) }} /></div>
      <div className="grid gap-1"><Label htmlFor={`d-${ad.id}`} className="text-xs">Dias</Label>
        <Input id={`d-${ad.id}`} type="number" min={1} max={30} value={days} onChange={(event) => { setConfirm(false); setDays(event.target.value) }} /></div>
    </div>
    <p className="text-xs text-muted-foreground">Até {formatMoney(total)} no total, para quem está a {ad.radius_km} km.</p>
    <div className="mt-auto flex gap-2">
      {confirm
        ? <Button size="sm" className="flex-1" disabled={working || cents < 100}
          onClick={() => onApprove({ daily_budget_cents: cents, days: Number(days) || 1, radius_km: ad.radius_km, goal })}>
          {working ? <LoaderCircle className="animate-spin" /> : <CheckCircle2 />}Confirmar {formatMoney(total)}</Button>
        : <Button size="sm" className="flex-1" disabled={working || cents < 100} onClick={() => setConfirm(true)}>Aprovar anúncio</Button>}
      <Button size="sm" variant="outline" onClick={onDismiss} disabled={working} aria-label="Descartar"><X /></Button>
    </div>
  </article>
}

function GoogleLaunches({ items }: { items: GoogleLaunch[] }) {
  const label = { active: "No ar", paused: "Pausada", finished: "Encerrada", failed: "Não foi ao ar" }
  const date = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })
  return <ul className="divide-y">{items.map((item) => <li key={item.id} className="space-y-0.5 py-2.5 first:pt-0 last:pb-0 text-sm">
    <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{item.name}</span>
      <span className={cn("rounded-full border px-2 py-0.5 text-[11px]", item.status === "active" ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
        : item.status === "failed" ? "border-red-400/30 bg-red-400/10 text-red-300" : "text-muted-foreground")}>{label[item.status]}</span></div>
    <p className="text-xs text-muted-foreground">{formatMoney(item.daily_budget_cents)}/dia de {date(item.starts_on)} a {date(item.ends_on)} · {item.keywords} palavras-chave
      {item.status !== "failed" ? ` · ${formatMoney(item.spend_cents)} investidos · ${item.clicks} clique(s)` : ""}</p>
    {item.error ? <p className="text-xs text-red-600 dark:text-red-300">{item.error}</p> : null}
  </li>)}</ul>
}

function RunningAd({ ad, busy, onToggle }: { ad: MetaAd; busy: string; onToggle: (resume: boolean) => void }) {
  const status = metaAdStatus(ad)
  const goal = META_AD_GOALS[ad.goal ?? "whatsapp"]
  const canToggle = ad.status === "active" || ad.status === "paused"
  return <li className="flex flex-col gap-2 rounded-2xl border bg-card/60 p-3 sm:flex-row sm:items-center">
    <Thumb ad={ad} />
    <div className="min-w-0 flex-1">
      <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium">{ad.title}</span>
        <span className={cn("rounded-full border px-2 py-0.5 text-[11px]", status.tone)}>{status.label}</span>
        <span className="rounded-full border px-2 py-0.5 text-[11px] text-muted-foreground">{goal.short}</span></div>
      <p className="text-xs text-muted-foreground">
        {formatMoney(ad.spend_cents)} investidos · {ad.results} {goal.result}
        {ad.cost_per_result_cents != null ? ` · ${formatMoney(ad.cost_per_result_cents)} cada` : ""}{ad.goal !== "website" && ad.goal !== "reach" ? ` · ${ad.leads} lead(s)` : ""} · {formatMoney(ad.daily_budget_cents)}/dia
      </p>
      {ad.paused_reason && ad.status === "paused" ? <p className="text-xs text-amber-700 dark:text-amber-200">{ad.paused_reason}</p> : null}
    </div>
    {canToggle ? <Button size="sm" variant="outline" disabled={busy === `run-${ad.id}`} onClick={() => onToggle(ad.status === "paused")}>
      {busy === `run-${ad.id}` ? <LoaderCircle className="animate-spin" /> : ad.status === "paused" ? <Play /> : <Pause />}
      {ad.status === "paused" ? "Retomar" : "Pausar"}</Button> : null}
  </li>
}
