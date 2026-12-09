"use client"

import Link from "next/link"
import { useCallback, useEffect, useState } from "react"
import { CheckCircle2, LoaderCircle, MessageCircle, MousePointerClick, Pause, Play, RefreshCw, Settings2, Sparkles, Wallet, X, type LucideIcon } from "lucide-react"
import { PageHeader } from "@/components/app-shell/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"
import { formatMoney, META_AD_GOALS, META_AD_STATUS, parseMoney, type MarketingData, type MetaAd, type MetaAdGoal, type MetaAdsPanel } from "@/lib/marketing"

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

/** Anúncios: Kiara picks the posts that worked; the owner picks where people go (WhatsApp, Direct, site or just reach) and approves the budget. */
export function AdsWorkspace() {
  const [clientId, setClientId] = useState("")
  const [panel, setPanel] = useState<MetaAdsPanel | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await call<MarketingData>("")
      const brand = data.clients[0]
      if (!brand) return
      setClientId(brand.id)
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
  const suggestions = panel?.ads.filter((ad) => ad.status === "suggested" || ad.status === "failed") ?? []
  const running = panel?.ads.filter((ad) => !["suggested", "failed", "dismissed"].includes(ad.status)) ?? []

  const actions = <>
    <Button variant="outline" size="sm" onClick={() => clientId ? void act("sync", `/clients/${clientId}/meta-ads/sync`) : void load()} disabled={loading || !!busy} aria-label="Atualizar">
      {loading || busy === "sync" ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}</Button>
    {ready ? <Button size="sm" onClick={() => void act("suggest", `/clients/${clientId}/meta-ads/suggest`)} disabled={!!busy}>
      {busy === "suggest" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}Pedir sugestões</Button> : null}
  </>

  return <div className="mx-auto w-full max-w-6xl space-y-6">
    <PageHeader eyebrow="KIARA Marketing" title="Anúncios"
      description="A Kiara escolhe os posts que mais funcionaram e sugere anúncios. Você escolhe o objetivo e aprova o valor." actions={actions} />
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
      {panel.meta_connected ? <Settings panel={panel} clientId={clientId} open={!ready} onSaved={setPanel} /> : null}
      {ready ? <>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Metric icon={Wallet} label="Investido" value={formatMoney(panel.totals.spend_cents)} />
          <Metric icon={MessageCircle} label="Conversas" value={String(panel.totals.conversations)}
            hint={panel.totals.cost_per_conversation_cents != null ? `${formatMoney(panel.totals.cost_per_conversation_cents)} por conversa` : "WhatsApp e Direct"} />
          <Metric icon={MousePointerClick} label="Visitas ao site" value={String(panel.totals.clicks ?? 0)} />
          <Metric icon={CheckCircle2} label="Leads dos anúncios" value={String(panel.totals.leads)} hint={`${panel.totals.sales} venda(s)`} />
        </div>
        <section className="space-y-3">
          <h2 className="text-sm font-semibold">Sugestões da Kiara</h2>
          {suggestions.length ? <div className="grid gap-3 lg:grid-cols-3">
            {suggestions.map((ad) => <Suggestion key={ad.id} ad={ad} busy={busy} hasSite={Boolean(panel.settings.website)} onApprove={(body) => act(`approve-${ad.id}`, `/meta-ads/${ad.id}/approve`, { body: JSON.stringify(body) })}
              onDismiss={() => act(`dismiss-${ad.id}`, `/meta-ads/${ad.id}/dismiss`)} />)}
          </div> : <p className="text-sm text-muted-foreground">Nenhuma sugestão agora. A Kiara sugere quando um post se destaca.</p>}
        </section>
        {running.length ? <section className="space-y-3">
          <h2 className="text-sm font-semibold">Seus anúncios</h2>
          <ul className="space-y-2">{running.map((ad) => <RunningAd key={ad.id} ad={ad} busy={busy}
            onToggle={(resume) => act(`run-${ad.id}`, `/meta-ads/${ad.id}/${resume ? "resume" : "pause"}`)} />)}</ul>
        </section> : null}
      </> : null}
    </>}
  </div>
}

function Notice({ children, tone }: { children: React.ReactNode; tone?: "bad" }) {
  return <p className={cn("rounded-xl border p-3 text-sm", tone === "bad" ? "border-red-400/30 bg-red-400/5 text-red-200" : "border-amber-400/30 bg-amber-400/5 text-amber-100")}>{children}</p>
}

function Metric({ icon: Icon, label, value, hint }: { icon: LucideIcon; label: string; value: string; hint?: string }) {
  return <div className="rounded-2xl border bg-card/60 p-4">
    <div className="flex items-center gap-2 text-xs text-muted-foreground"><Icon className="size-4 text-primary" aria-hidden="true" />{label}</div>
    <p className="mt-2 text-2xl font-semibold tabular-nums">{value}</p>
    {hint ? <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p> : null}
  </div>
}

/** Ad account, where the business is and the defaults; collapsed once everything is set. */
function Settings({ panel, clientId, open, onSaved }: { panel: MetaAdsPanel; clientId: string; open: boolean; onSaved: (panel: MetaAdsPanel) => void }) {
  const s = panel.settings
  const [form, setForm] = useState({
    ad_account_id: panel.ad_account?.id || (panel.ad_accounts.length === 1 ? panel.ad_accounts[0].id : ""),
    address: s.address || "", radius_km: String(s.radius_km ?? 5), budget: reais(s.daily_budget_cents ?? 2000), days: String(s.days ?? 7),
    limit: reais(s.max_cost_per_conversation_cents ?? 1500), goal: (s.goal ?? "whatsapp") as MetaAdGoal, website: s.website || "",
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const set = (key: keyof typeof form, value: string) => setForm((current) => ({ ...current, [key]: value }))

  async function save(event: React.FormEvent) {
    event.preventDefault()
    const budget = parseMoney(form.budget), limit = parseMoney(form.limit)
    if (!form.ad_account_id) return setError("Escolha a conta de anúncios.")
    if (!budget || !limit) return setError("Informe os valores em reais.")
    setBusy(true); setError("")
    try {
      onSaved(await call<MetaAdsPanel>(`/clients/${clientId}/meta-ads/settings`, { method: "PUT", body: JSON.stringify({
        ad_account_id: form.ad_account_id, address: form.address.trim(), radius_km: Number(form.radius_km) || 5,
        daily_budget_cents: budget, days: Number(form.days) || 7, max_cost_per_conversation_cents: limit,
        goal: form.goal, website: form.website.trim(),
      }) }))
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível salvar.") } finally { setBusy(false) }
  }

  return <details open={open} className="rounded-2xl border bg-card/60 p-4">
    <summary className="flex cursor-pointer items-center gap-2 text-sm font-semibold"><Settings2 className="size-4 text-primary" aria-hidden="true" />
      {panel.ad_account ? `Conta: ${panel.ad_account.name || panel.ad_account.id}` : "Configurar anúncios"}</summary>
    <form onSubmit={save} className="mt-4 grid gap-4 sm:grid-cols-2">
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
        <GoalSelect id="ad-goal" value={form.goal} onChange={(goal) => set("goal", goal)} />
        <p className="text-xs text-muted-foreground">Para onde vai quem vê o anúncio. Dá para trocar em cada sugestão.</p></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-site">Site da empresa {form.goal === "website" ? "" : "(opcional)"}</Label>
        <Input id="ad-site" value={form.website} onChange={(event) => set("website", event.target.value)} maxLength={500} placeholder="www.suaempresa.com.br" /></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-address">Endereço do negócio</Label>
        <Input id="ad-address" value={form.address} onChange={(event) => set("address", event.target.value)} maxLength={300} placeholder="Rua, número, cidade" />
        <p className="text-xs text-muted-foreground">Os anúncios aparecem para quem está perto. Vazio: usa o endereço da Página.</p></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-radius">Raio (km)</Label>
        <Input id="ad-radius" type="number" min={1} max={80} value={form.radius_km} onChange={(event) => set("radius_km", event.target.value)} /></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-budget">Valor sugerido por dia (R$)</Label>
        <Input id="ad-budget" inputMode="decimal" value={form.budget} onChange={(event) => set("budget", event.target.value)} /></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-days">Dias</Label>
        <Input id="ad-days" type="number" min={1} max={30} value={form.days} onChange={(event) => set("days", event.target.value)} /></div>
      <div className="grid gap-1.5"><Label htmlFor="ad-limit">Pausar se cada conversa ou visita passar de (R$)</Label>
        <Input id="ad-limit" inputMode="decimal" value={form.limit} onChange={(event) => set("limit", event.target.value)} />
        <p className="text-xs text-muted-foreground">A Kiara só pausa, nunca aumenta o valor sem você.</p></div>
      {error ? <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p> : null}
      <div className="sm:col-span-2"><Button type="submit" size="sm" disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : null}Salvar</Button></div>
    </form>
  </details>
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
      <option key={key} value={key} disabled={key === "website" && !hasSite}>{goal.label}{key === "website" && !hasSite ? " (informe o site em Configurar)" : ""}</option>)}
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
    {ad.status === "failed" && ad.error ? <p className="text-xs text-red-300">{ad.error}</p> : null}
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

function RunningAd({ ad, busy, onToggle }: { ad: MetaAd; busy: string; onToggle: (resume: boolean) => void }) {
  const status = META_AD_STATUS[ad.status]
  const goal = META_AD_GOALS[ad.goal ?? "whatsapp"]
  const canToggle = ad.status === "active" || ad.status === "paused"
  return <li className="flex flex-col gap-2 rounded-2xl border bg-card/60 p-3 sm:flex-row sm:items-center">
    <div className="min-w-0 flex-1">
      <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium">{ad.title}</span>
        <span className={cn("rounded-full border px-2 py-0.5 text-[11px]", status.tone)}>{status.label}</span>
        <span className="rounded-full border px-2 py-0.5 text-[11px] text-muted-foreground">{goal.short}</span></div>
      <p className="text-xs text-muted-foreground">
        {formatMoney(ad.spend_cents)} investidos · {ad.results} {goal.result}
        {ad.cost_per_result_cents != null ? ` · ${formatMoney(ad.cost_per_result_cents)} cada` : ""}{ad.goal !== "website" && ad.goal !== "reach" ? ` · ${ad.leads} lead(s)` : ""} · {formatMoney(ad.daily_budget_cents)}/dia
      </p>
      {ad.paused_reason && ad.status === "paused" ? <p className="text-xs text-amber-200">{ad.paused_reason}</p> : null}
    </div>
    {canToggle ? <Button size="sm" variant="outline" disabled={busy === `run-${ad.id}`} onClick={() => onToggle(ad.status === "paused")}>
      {busy === `run-${ad.id}` ? <LoaderCircle className="animate-spin" /> : ad.status === "paused" ? <Play /> : <Pause />}
      {ad.status === "paused" ? "Retomar" : "Pausar"}</Button> : null}
  </li>
}
