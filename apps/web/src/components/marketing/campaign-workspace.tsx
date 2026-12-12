"use client"

import Link from "next/link"
import { useCallback, useEffect, useRef, useState } from "react"
import { Camera, Check, ChevronDown, LoaderCircle, Megaphone, RotateCcw, Search, Sparkles } from "lucide-react"
import { KiaraOrb } from "@/components/brand/kiara-orb"
import { PageHeader } from "@/components/app-shell/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import { formatMoney, parseMoney, type MarketingData } from "@/lib/marketing"

type Piece = { id: string; title: string; kind: string; due_date: string | null; status: string; caption: string; idea: string; media: { url: string }[] }
type Campaign = {
  id: string; brief: string; status: "working" | "ready" | "approved" | "failed"; error: string; next: string; progress: [number, number]
  log: { role: string; text: string }[]; strategy: { name: string; angle: string; audience: string; message: string; offer: string } | null
  ads: { variants?: { headline: string; text: string }[]; audience: string } | null; review: string[]; pieces: Piece[]; scheduled?: number
  traffic: Traffic | null
}
type Traffic = {
  budget_cents: number; total_cents: number; notes: string[]; audience: string; rule: string
  meta: { total_cents: number; ads: { n: number; title: string; kind: string; day: number; days: number; daily_cents: number; why: string }[] } | null
  google: { daily_cents: number; days: number; total_cents: number; keywords?: string[]; negatives?: string[]; headlines?: string[]
    descriptions?: string[]; final_url: string } | null
  launch: { meta: number; meta_browser?: number; google: { error: string; browser_run?: string } | null } | null
}
type Summary = { id: string; brief: string; status: string; name: string; created_at: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/marketing${path}`, {
    ...init, headers: init?.body ? { "Content-Type": "application/json" } : undefined, cache: "no-store",
  })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(body?.error?.message || "Não foi possível concluir agora. Tente de novo em instantes.")
  return body as T
}

const TEAM = [
  { step: "strategy", role: "Estrategista", doing: "pensando no ângulo e nas peças" },
  { step: "copy", role: "Redatora", doing: "escrevendo as legendas" },
  { step: "art", role: "Designer", doing: "criando as artes" },
  { step: "ads", role: "Gestor de tráfego", doing: "escolhendo o que impulsionar" },
  { step: "media", role: "Planejadora de mídia", doing: "dividindo a verba" },
  { step: "google", role: "Especialista Google Ads", doing: "montando palavras-chave e anúncios" },
  { step: "review", role: "Revisora", doing: "conferindo tudo" },
]
const KIND: Record<string, string> = { post: "Post", stories: "Stories", reels: "Reels" }
const EXAMPLES = ["Campanha de Natal com 20% de desconto", "Lançamento do nosso novo serviço", "Volta às aulas para trazer clientes novos"]
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
const day = (iso: string | null) => iso ? new Date(`${iso}T12:00:00`).toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "short" }) : ""

/** Campanha completa: one sentence, and Kiara's team delivers strategy, captions, arts, ad and review for one approval. */
export function CampaignWorkspace() {
  const [clientId, setClientId] = useState("")
  const [brief, setBrief] = useState("")
  const [days, setDays] = useState("14")
  const [pieces, setPieces] = useState("6")
  const [budget, setBudget] = useState("")
  const [campaign, setCampaign] = useState<Campaign | null>(null)
  const [history, setHistory] = useState<Summary[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const running = useRef(false)
  const [active, setActive] = useState(false)

  const loadHistory = useCallback(async (id: string) => {
    setHistory((await call<{ campaigns: Summary[] }>(`/clients/${id}/campaigns`)).campaigns)
  }, [])

  const work = useCallback(async (start: Campaign) => {
    if (running.current) return
    running.current = true; setActive(true); setError("")
    let current = start
    let failures = 0
    try {
      while (current.status === "working") {
        try {
          const next = await call<Campaign & { busy?: boolean }>(`/campaigns/${current.id}/advance`, { method: "POST" })
          current = next; setCampaign(next); failures = 0
          if (next.busy) await wait(5000)  // the step is still running on the server: check again shortly
        } catch (problem) {
          // A slow step can outlive the request; it goes on by itself, so look again before giving up.
          if (++failures > 3) throw problem
          await wait(5000)
          current = await call<Campaign>(`/campaigns/${current.id}`); setCampaign(current)
        }
      }
    } catch (problem) { setError(problem instanceof Error ? problem.message : "A equipe parou no meio.") }
    finally { running.current = false; setActive(false); setBusy("") }
  }, [])

  useEffect(() => {
    void (async () => {
      try {
        const data = await call<MarketingData>("")
        const brand = data.clients[0]
        if (!brand) return
        setClientId(brand.id)
        await loadHistory(brand.id)
      } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível carregar.") }
      finally { setLoading(false) }
    })()
  }, [loadHistory])

  async function create() {
    if (!clientId || brief.trim().length < 3) return
    setBusy("create"); setError("")
    try {
      const made = await call<Campaign>(`/clients/${clientId}/campaigns`, { method: "POST", body: JSON.stringify({ brief, days: Number(days), pieces: Number(pieces), ads_budget_cents: parseMoney(budget) ?? 0 }) })
      setCampaign(made)
      void work(made).then(() => loadHistory(clientId))
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível começar."); setBusy("") }
  }

  async function open(id: string) {
    setBusy(`open-${id}`); setError("")
    try {
      const found = await call<Campaign>(`/campaigns/${id}`)
      setCampaign(found)
      if (found.status === "working") void work(found)
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível abrir.") }
    finally { setBusy("") }
  }

  async function approve() {
    if (!campaign) return
    setBusy("approve"); setError("")
    try { setCampaign(await call<Campaign>(`/campaigns/${campaign.id}/approve`, { method: "POST" })); await loadHistory(clientId) }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível aprovar.") }
    finally { setBusy("") }
  }

  const working = campaign?.status === "working"
  return <div className="mx-auto w-full max-w-5xl space-y-5">
    <PageHeader eyebrow="KIARA Marketing" title="Campanha completa"
      description="Escreva o que você quer. A equipe da Kiara entrega posts, artes e anúncios no Instagram, Facebook e Google para você aprovar uma vez só." />
    {error ? <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}
    {loading ? <div className="h-40 animate-pulse rounded-2xl border bg-muted/20" /> : !clientId ? <p className="rounded-2xl border p-4 text-sm text-muted-foreground">
      Primeiro configure sua marca em <Link className="underline" href="/app/marketing">Posts</Link>.</p> : !campaign ? <>
      <section className="space-y-3 rounded-2xl border bg-card/60 p-4">
        <Label htmlFor="brief">O que você quer divulgar?</Label>
        <Textarea id="brief" value={brief} onChange={(event) => setBrief(event.target.value)} maxLength={1500} rows={3} />
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((text) => <button key={text} type="button" onClick={() => setBrief(text)}
            className="rounded-full border px-3 py-1 text-xs text-muted-foreground hover:bg-muted">{text}</button>)}
        </div>
        <div className="max-w-xs space-y-1">
          <Label htmlFor="budget">Verba para anúncios (opcional)</Label>
          <Input id="budget" inputMode="decimal" placeholder="Ex.: R$ 600" value={budget} onChange={(event) => setBudget(event.target.value)} />
          <p className="text-xs text-muted-foreground">A Kiara divide entre Instagram, Facebook e Google. Vazio: só posts.</p>
        </div>
        <details className="group text-sm">
          <summary className="flex cursor-pointer list-none items-center gap-1 text-muted-foreground"><ChevronDown className="size-4 transition group-open:rotate-180" />Opções</summary>
          <div className="mt-3 grid max-w-sm grid-cols-2 gap-3">
            <div className="space-y-1"><Label htmlFor="days">Duração (dias)</Label><Input id="days" type="number" min={3} max={45} value={days} onChange={(event) => setDays(event.target.value)} /></div>
            <div className="space-y-1"><Label htmlFor="pieces">Peças</Label><Input id="pieces" type="number" min={3} max={12} value={pieces} onChange={(event) => setPieces(event.target.value)} /></div>
          </div>
        </details>
        <Button onClick={() => void create()} disabled={brief.trim().length < 3 || !!busy}>
          {busy === "create" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}Criar campanha</Button>
      </section>
      {history.length ? <section className="rounded-2xl border bg-card/60 p-4">
        <h2 className="mb-3 text-sm font-semibold">Campanhas anteriores</h2>
        <ul className="divide-y">{history.map((item) => <li key={item.id}>
          <button type="button" onClick={() => void open(item.id)} className="flex w-full items-center justify-between gap-3 py-2 text-left text-sm hover:text-primary">
            <span className="truncate">{item.name || item.brief}</span>
            <span className="shrink-0 text-xs text-muted-foreground">{busy === `open-${item.id}` ? <LoaderCircle className="size-3.5 animate-spin" /> :
              { working: "montando", ready: "pronta para aprovar", approved: "aprovada", failed: "parou" }[item.status] ?? item.status}</span>
          </button></li>)}</ul>
      </section> : null}
    </> : <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">Pedido: <span className="text-foreground">{campaign.brief}</span></p>
        {!working ? <Button variant="ghost" size="sm" onClick={() => { setCampaign(null); setBrief("") }}><RotateCcw />Nova campanha</Button> : null}
      </div>
      <Team campaign={campaign} stalled={!!error && !active} onRetry={() => void work(campaign)} />
      {campaign.strategy ? <section className="rounded-2xl border bg-card/60 p-4 text-sm">
        <h2 className="text-base font-semibold">{campaign.strategy.name}</h2>
        <dl className="mt-2 grid gap-2 sm:grid-cols-2">
          <Item label="Ângulo" value={campaign.strategy.angle} /><Item label="Público" value={campaign.strategy.audience} />
          <Item label="Mensagem" value={campaign.strategy.message} />{campaign.strategy.offer ? <Item label="Oferta" value={campaign.strategy.offer} /> : null}
        </dl>
      </section> : null}
      {campaign.pieces.length ? <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {campaign.pieces.map((piece) => <article key={piece.id} className="overflow-hidden rounded-2xl border bg-card/60">
          {piece.media[0] ? (
            // eslint-disable-next-line @next/next/no-img-element -- arts live on the storage CDN
            <img src={piece.media[0].url} alt={piece.title} className="aspect-square w-full object-cover" />)
            : <div className="flex aspect-square items-center justify-center bg-muted/30 text-xs text-muted-foreground">{working ? "arte a caminho" : "sem arte"}</div>}
          <div className="space-y-1.5 p-3 text-sm">
            <p className="text-xs text-muted-foreground">{KIND[piece.kind] ?? piece.kind} · {day(piece.due_date)}</p>
            <p className="font-medium">{piece.title}</p>
            <p className="line-clamp-5 whitespace-pre-line text-muted-foreground">{piece.caption}</p>
            {piece.kind === "reels" && piece.idea ? <details className="text-xs"><summary className="cursor-pointer text-primary">Roteiro do vídeo</summary>
              <p className="mt-1 whitespace-pre-line text-muted-foreground">{piece.idea}</p></details> : null}
          </div>
        </article>)}
      </section> : null}
      {campaign.traffic ? <TrafficPlan traffic={campaign.traffic} pieces={campaign.pieces} /> : null}
      {!campaign.traffic && campaign.ads?.variants?.length ? <section className="rounded-2xl border bg-card/60 p-4 text-sm">
        <h2 className="mb-2 flex items-center gap-2 font-semibold"><Megaphone className="size-4" />Anúncio</h2>
        <div className="grid gap-3 sm:grid-cols-2">{campaign.ads.variants.map((variant, index) => <div key={index} className="rounded-xl border p-3">
          <p className="text-xs text-muted-foreground">Versão {index + 1}</p><p className="font-medium">{variant.headline}</p><p className="text-muted-foreground">{variant.text}</p>
        </div>)}</div>
        {campaign.ads.audience ? <p className="mt-2 text-muted-foreground">Público: {campaign.ads.audience}</p> : null}
        <p className="mt-2 text-xs text-muted-foreground">Para subir, use estes textos em <Link className="underline" href="/app/marketing/anuncios">Anúncios</Link>.</p>
      </section> : null}
      {campaign.status === "ready" ? <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-primary/30 bg-primary/5 p-4">
        <p className="text-sm">{campaign.traffic?.total_cents ? `Tudo pronto. Ao aprovar, as peças entram no calendário e os anúncios sobem, até ${formatMoney(campaign.traffic.total_cents)} no total.`
          : "Tudo pronto. Ao aprovar, as peças entram no calendário nos dias marcados."}</p>
        <Button onClick={() => void approve()} disabled={!!busy}>{busy === "approve" ? <LoaderCircle className="animate-spin" /> : <Check />}
          {campaign.traffic?.total_cents ? "Aprovar posts e anúncios" : "Aprovar e agendar tudo"}</Button>
      </section> : null}
      {campaign.status === "approved" ? <p className="rounded-2xl border border-emerald-400/30 bg-emerald-400/5 p-4 text-sm">
        Campanha aprovada.{campaign.scheduled ? ` ${campaign.scheduled} ${campaign.scheduled === 1 ? "peça agendada" : "peças agendadas"} para publicar.` : " As peças estão em Posts, aprovadas."}{" "}
        {launchText(campaign.traffic)}{" "}
        <Link className="underline" href="/app/marketing">Ver em Posts</Link>
        {campaign.traffic?.launch ? <> · <Link className="underline" href="/app/marketing/anuncios">Ver em Anúncios</Link></> : null}</p> : null}
      {campaign.status === "approved" && (campaign.traffic?.launch?.google?.browser_run || campaign.traffic?.launch?.meta_browser)
        ? <ChromeAgents campaignId={campaign.id} /> : null}
    </>}
  </div>
}

function Team({ campaign, stalled, onRetry }: { campaign: Campaign; stalled: boolean; onRetry: () => void }) {
  const done = campaign.status !== "working"
  const at = TEAM.findIndex((member) => member.step === campaign.next)
  return <section className="rounded-2xl border bg-card/60 p-4">
    <ol className="space-y-2.5">{TEAM.map((member, index) => {
      const entry = campaign.log.find((item) => item.role === member.role)
      const current = !done && index === at
      const skipped = !entry && (done || index < at)
      return <li key={member.step} className={cn("flex items-center gap-3 text-sm", !entry && !current && "text-muted-foreground/60")}>
        {current ? <KiaraOrb size="sm" active mood={stalled ? "error" : "acting"} />
          : <span className={cn("flex size-6 items-center justify-center rounded-full border", entry && "border-emerald-400/50 bg-emerald-400/10 text-emerald-500")}>
            {entry ? <Check className="size-3.5" /> : null}</span>}
        <span className="font-medium">{member.role}</span>
        <span className="truncate text-muted-foreground">{entry ? entry.text : current ? (member.step === "art" && campaign.progress[1]
          ? `criando a arte ${Math.min(campaign.progress[0] + 1, campaign.progress[1])} de ${campaign.progress[1]}` : member.doing) : skipped ? "não precisou" : ""}</span>
      </li>
    })}</ol>
    {stalled && !done ? <Button className="mt-3" size="sm" variant="outline" onClick={onRetry}><RotateCcw />Continuar de onde parou</Button> : null}
  </section>
}

function Item({ label, value }: { label: string; value: string }) {
  return value ? <div><dt className="text-xs text-muted-foreground">{label}</dt><dd>{value}</dd></div> : null
}

function launchText(traffic: Traffic | null): string {
  const launch = traffic?.launch
  if (!launch) return ""
  const parts = []
  if (launch.meta_browser) parts.push(`${launch.meta_browser === 1 ? "O anúncio" : `Os ${launch.meta_browser} anúncios`} da Meta ${launch.meta_browser === 1 ? "fica pronto" : "ficam prontos"} quando os agentes montarem no seu Chrome.`)
  if (launch.meta) parts.push(`${launch.meta === 1 ? "O anúncio" : `Os ${launch.meta} anúncios`} do Instagram e Facebook ${launch.meta === 1 ? "sobe" : "sobem"} quando o post sair.`)
  if (launch.google) parts.push(launch.google.error ? `O Google não aceitou a campanha: ${launch.google.error}`
    : launch.google.browser_run ? "O Google fica pronto quando os agentes montarem no seu Chrome." : "A campanha no Google foi criada.")
  return parts.join(" ")
}

/** The traffic side of the campaign: where the money goes and what the ads say, before the approval. */
function TrafficPlan({ traffic, pieces }: { traffic: Traffic; pieces: Piece[] }) {
  const google = traffic.google
  const host = google?.final_url ? google.final_url.replace(/^https?:\/\//, "").split("/")[0] : ""
  return <section className="space-y-3 rounded-2xl border bg-card/60 p-4 text-sm">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <h2 className="flex items-center gap-2 text-base font-semibold"><Megaphone className="size-4" />Anúncios</h2>
      {traffic.total_cents ? <p className="text-muted-foreground">Até <span className="font-medium text-foreground">{formatMoney(traffic.total_cents)}</span> de {formatMoney(traffic.budget_cents)}</p> : null}
    </div>
    {traffic.notes.length ? <ul className="space-y-1 rounded-xl border border-amber-400/30 bg-amber-400/5 p-3 text-xs">{traffic.notes.map((note) => <li key={note}>{note}</li>)}</ul> : null}
    <div className="grid gap-3 lg:grid-cols-2">
      {traffic.meta ? <div className="min-w-0 space-y-2 rounded-xl border p-3">
        <p className="flex items-center gap-2 font-medium"><Camera className="size-4" />Instagram e Facebook <span className="ml-auto text-xs font-normal text-muted-foreground">{formatMoney(traffic.meta.total_cents)}</span></p>
        <ul className="space-y-2">{traffic.meta.ads.map((ad) => { const piece = pieces.find((item) => item.title === ad.title); return <li key={ad.n} className="flex gap-3">
          {piece?.media[0] ? (
            // eslint-disable-next-line @next/next/no-img-element -- arts live on the storage CDN
            <img src={piece.media[0].url} alt="" className="size-12 shrink-0 rounded-lg object-cover" />) : <div className="size-12 shrink-0 rounded-lg bg-muted/40" />}
          <div className="min-w-0"><p className="truncate font-medium">Impulsionar “{ad.title}”</p>
            <p className="text-xs text-muted-foreground">{formatMoney(ad.daily_cents)}/dia por {ad.days} dias, a partir do dia em que o post sair</p>
            {ad.why ? <p className="text-xs text-muted-foreground">{ad.why}</p> : null}</div>
        </li> })}</ul>
        {traffic.audience ? <p className="text-xs text-muted-foreground">Público: {traffic.audience}</p> : null}
      </div> : null}
      {google ? <div className="min-w-0 space-y-2 rounded-xl border p-3">
        <p className="flex items-center gap-2 font-medium"><Search className="size-4" />Google <span className="ml-auto text-xs font-normal text-muted-foreground">{formatMoney(google.total_cents)}</span></p>
        <p className="text-xs text-muted-foreground">{formatMoney(google.daily_cents)}/dia por {google.days} dias, para quem procura perto de você</p>
        {google.headlines?.length ? <div className="rounded-lg border bg-background/60 p-3">
          <p className="text-[11px] text-muted-foreground">Patrocinado · {host}</p>
          <p className="truncate text-[15px] text-sky-600 dark:text-sky-300">{google.headlines.slice(0, 3).join(" | ")}</p>
          <p className="line-clamp-2 text-xs text-muted-foreground">{google.descriptions?.slice(0, 2).join(" ")}</p>
        </div> : null}
        {google.keywords?.length ? <div className="flex flex-wrap gap-1">{google.keywords.slice(0, 12).map((word) =>
          <span key={word} className="rounded-full border px-2 py-0.5 text-[11px] text-muted-foreground">{word}</span>)}</div> : null}
        {google.headlines && google.headlines.length > 3 ? <details className="text-xs"><summary className="cursor-pointer text-primary">Todos os títulos e descrições</summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted-foreground">{[...google.headlines, ...(google.descriptions ?? [])].map((text) => <li key={text}>{text}</li>)}</ul>
          {google.negatives?.length ? <p className="mt-1 text-muted-foreground">Não aparece para: {google.negatives.join(", ")}</p> : null}</details> : null}
      </div> : null}
    </div>
    {traffic.rule ? <p className="text-xs text-muted-foreground">Depois de no ar, o piloto de Anúncios acompanha os números. {traffic.rule}</p> : null}
  </section>
}

type BrowserRun = {
  id: string; status: "waiting" | "running" | "review" | "done" | "cancelled" | "failed"; note: string; tasks_done: number; tasks_total: number
  learned_steps: number; ai_steps: number; agents: Record<string, { name: string; color: string }>; platform: "google" | "meta"
  label: string; start_url: string; name: string; now: { agent: string; task: string; ok: boolean } | null
}
const RUN_STATUS: Record<BrowserRun["status"], string> = {
  waiting: "esperando você", running: "os agentes estão preenchendo", review: "preenchido: confira e clique em Publicar",
  done: "publicado", cancelled: "parado antes de publicar", failed: "parou no meio",
}

/** Without the ads APIs, Kiara's agents fill the Google campaign and each Meta ad in the owner's Chrome (extension Kiara Ads).
 * One at a time; the owner always clicks Publicar. */
function ChromeAgents({ campaignId }: { campaignId: string }) {
  const [runs, setRuns] = useState<BrowserRun[]>([])
  const [installed] = useState(() => typeof document !== "undefined" && !!document.documentElement.dataset.kiaraAds)
  const [error, setError] = useState("")
  const load = useCallback(async () => {
    try { setRuns((await call<{ runs: BrowserRun[] }>(`/campaigns/${campaignId}/ads-browser`)).runs) } catch { /* keeps the last state */ }
  }, [campaignId])
  useEffect(() => {
    const first = setTimeout(() => void load(), 0)
    const timer = setInterval(() => void load(), 2000)
    return () => { clearTimeout(first); clearInterval(timer) }
  }, [load])
  function start(run: BrowserRun) {
    setError("")
    const requestId = crypto.randomUUID()
    const listener = (event: MessageEvent) => {
      if (event.source !== window || event.data?.source !== "kiara-ads-extension" || event.data.requestId !== requestId) return
      window.removeEventListener("message", listener)
      if (event.data.error) setError(event.data.error)
    }
    window.addEventListener("message", listener)
    window.postMessage({ source: "kiara-app", type: "ads-browser-start", runId: run.id, startUrl: run.start_url, requestId }, window.location.origin)
  }
  if (!runs.length) return null
  const next = runs.find((run) => run.status === "waiting" || run.status === "running")
  const learned = runs.reduce((sum, run) => sum + run.learned_steps, 0)
  const total = runs.reduce((sum, run) => sum + run.learned_steps + run.ai_steps, 0)
  const agents = Object.assign({}, ...runs.map((run) => run.agents)) as BrowserRun["agents"]
  const live = runs.find((run) => run.status === "running")
  const busy = live?.now?.agent ? live.now.agent : ""
  return <section className="space-y-3 rounded-2xl border bg-card/60 p-4 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="flex items-center gap-2 font-semibold"><Sparkles className="size-4" />Anúncios pelo seu Chrome</h2>
      {total ? <span className="text-xs text-muted-foreground">{Math.round(100 * learned / total)}% a Kiara fez sozinha</span> : null}
    </div>
    <div className="flex flex-wrap gap-1.5">{Object.entries(agents).map(([key, agent]) =>
      <span key={key} className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold text-white transition", busy && busy !== key && "opacity-40",
        busy === key && "scale-110 ring-2 ring-white/70")} style={{ background: agent.color }}>{agent.name}</span>)}</div>
    {live ? <p className="flex items-center gap-2 text-xs"><KiaraOrb size="sm" active mood="acting" />
      Ao vivo na janela ao lado: {busy && agents[busy] ? `${agents[busy].name} está trabalhando` : "a equipe está começando"}</p> : null}
    <ul className="divide-y">{runs.map((run) => <li key={run.id} className="flex items-center gap-3 py-2">
      {run.platform === "google" ? <Search className="size-4 shrink-0" /> : <Camera className="size-4 shrink-0" />}
      <div className="min-w-0 flex-1"><p className="truncate font-medium">{run.platform === "google" ? "Google" : "Meta"} · {run.name}</p>
        <p className="text-xs text-muted-foreground">{run.tasks_done}/{run.tasks_total} campos · {RUN_STATUS[run.status]}{run.note && run.status !== "waiting" ? `. ${run.note}` : ""}</p></div>
      {installed && run.id === next?.id ? <Button size="sm" onClick={() => start(run)}>{run.status === "running" ? "Continuar" : "Montar"}</Button> : null}
    </li>)}</ul>
    {next && !installed ? <div className="space-y-1 rounded-xl border border-amber-400/30 bg-amber-400/5 p-3 text-xs">
      <p><a className="font-medium text-primary underline" href="/downloads/kiara-ads-extension.zip" download>Baixe a extensão Kiara Ads</a>,
        extraia o ZIP, abra <b>chrome://extensions</b>, ligue o Modo do desenvolvedor e clique em Carregar sem compactação. Depois recarregue esta página.</p>
      <p className="text-muted-foreground">Entre no Google Ads e no Facebook neste mesmo Chrome. A Kiara nunca publica nem mexe em pagamento: quem clica em Publicar é você.</p>
    </div> : null}
    {error ? <p className="text-xs text-destructive">{error}</p> : null}
  </section>
}
