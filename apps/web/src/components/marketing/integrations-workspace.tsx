"use client"

import Link from "next/link"
import { useEffect, useState } from "react"
import { Bot, Camera, Check, Copy, ExternalLink, LoaderCircle, Megaphone, Plug, Trash2, TriangleAlert } from "lucide-react"
import { PageHeader } from "@/components/app-shell/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"
import { formatDateTime, type AdsStatus, type AiStatus, type SocialStatus } from "@/lib/marketing"
import { marketingCall } from "@/components/marketing/reports-workspace"

const errorText = (problem: unknown, fallback: string) => problem instanceof Error ? problem.message : fallback

/** KIARA Marketing → Integrações: the agency connects its own Meta, Google Ads and (optional) Meta AI once. */
export function IntegrationsWorkspace({ notice }: { notice?: string }) {
  return <div className="mx-auto w-full max-w-4xl space-y-6">
    <PageHeader eyebrow="KIARA Marketing" title="Integrações da agência"
      description="Conecte uma vez as contas da agência. Depois, em Clientes → Automação, você escolhe o Instagram, a Página e a conta de anúncios de cada cliente." />
    {notice ? <p className="rounded-xl bg-emerald-400/10 p-3 text-sm text-emerald-100">{notice}</p> : null}
    <MetaCard />
    <GoogleAdsCard />
    <MuseCard />
  </div>
}

function Card({ icon: Icon, title, subtitle, connected, children }: { icon: typeof Plug; title: string; subtitle: string; connected?: boolean; children: React.ReactNode }) {
  return <section className="space-y-4 rounded-3xl border bg-card/60 p-5">
    <header className="flex items-start gap-3">
      <span className="rounded-2xl bg-primary/10 p-2.5 text-primary"><Icon className="size-5" aria-hidden="true" /></span>
      <div className="min-w-0 flex-1"><h2 className="font-semibold">{title}</h2><p className="text-sm text-muted-foreground">{subtitle}</p></div>
      {connected !== undefined ? <span className={cn("shrink-0 rounded-full border px-2 py-0.5 text-[11px]", connected ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300" : "border-white/15 text-muted-foreground")}>{connected ? "Conectado" : "Não conectado"}</span> : null}
    </header>
    {children}
  </section>
}

function Steps({ items }: { items: React.ReactNode[] }) {
  return <ol className="space-y-2 text-sm">{items.map((item, index) => <li key={index} className="flex gap-3">
    <span className="grid size-6 shrink-0 place-items-center rounded-full bg-primary/15 text-xs font-semibold text-primary">{index + 1}</span><span className="pt-0.5">{item}</span>
  </li>)}</ol>
}

function A({ href, children }: { href: string; children: React.ReactNode }) {
  return <a href={href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-primary underline-offset-2 hover:underline">{children}<ExternalLink className="size-3" aria-hidden="true" /></a>
}

function Problem({ text }: { text?: string }) {
  return text ? <p role="alert" className="flex gap-2 rounded-xl bg-red-400/10 p-3 text-sm text-red-200"><TriangleAlert className="size-4 shrink-0" aria-hidden="true" />{text}</p> : null
}

// ------------------------------------------------------------------ Meta

function MetaCard() {
  const [status, setStatus] = useState<SocialStatus | null>(null)
  const [token, setToken] = useState("")
  const [secret, setSecret] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => { marketingCall<SocialStatus>("/social").then(setStatus).catch((problem) => setError(errorText(problem, "Não foi possível carregar."))) }, [])

  async function connect(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true); setError("")
    try { setStatus(await marketingCall<SocialStatus>("/social/connect", { method: "POST", body: JSON.stringify({ access_token: token.trim(), app_secret: secret.trim().toLowerCase() }) })); setToken(""); setSecret("") }
    catch (problem) { setError(errorText(problem, "Não foi possível conectar.")) } finally { setBusy(false) }
  }
  async function disconnect() {
    setBusy(true); setError("")
    try { setStatus(await marketingCall<SocialStatus>("/social/connect", { method: "DELETE" })) } catch (problem) { setError(errorText(problem, "Não foi possível desconectar.")) } finally { setBusy(false) }
  }

  return <Card icon={Camera} title="Instagram e Facebook (Meta)" subtitle="Para a Kiara publicar posts, carrosséis, Reels e Stories nas contas dos clientes." connected={status?.connected}>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : status.connected ? <div className="space-y-3">
      <p className="text-sm">Conectado como <span className="font-medium">{status.name || "usuário do sistema"}</span>{status.connected_at ? ` em ${formatDateTime(status.connected_at)}` : ""}.</p>
      <Problem text={status.problem} />
      <div><p className="mb-1.5 text-sm font-medium">{status.accounts.length} Página(s) visível(is)</p>
        <ul className="grid gap-1.5 sm:grid-cols-2">{status.accounts.map((account) => <li key={account.page_id} className="rounded-xl border px-3 py-2 text-sm">
          <span className="block truncate font-medium">{account.page_name}</span>
          <span className="block truncate text-xs text-muted-foreground">{account.ig_user_id ? `Instagram @${account.ig_username || account.ig_user_id}` : "Sem Instagram profissional ligado"}</span></li>)}</ul></div>
      <p className="text-xs text-muted-foreground">Cliente novo? Adicione a Página e o Instagram dele ao usuário do sistema no Gerenciador de Negócios; ele aparece aqui sozinho.</p>
      <div className="flex flex-wrap gap-2"><Button variant="outline" asChild><Link href="/app/marketing/clientes">Escolher as contas de cada cliente</Link></Button>
        <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Desconectar</Button></div>
    </div> : <div className="space-y-4">
      <Steps items={[
        <>No <A href="https://business.facebook.com/settings">Gerenciador de Negócios</A> da agência, em Contas → Páginas e Contas do Instagram, adicione (ou peça acesso a) a Página e o Instagram de cada cliente. O Instagram precisa ser conta Profissional ligada à Página.</>,
        <>Em <A href="https://developers.facebook.com/apps">Meta for Developers</A>, crie um app do tipo <b>Empresa</b> ligado ao seu negócio (é da agência; a Kiara não tem app próprio).</>,
        <>De volta ao Gerenciador, em Usuários → <b>Usuários do sistema</b>, crie um usuário Administrador e use “Atribuir ativos” para dar controle total das Páginas, dos Instagrams e do app.</>,
        <>Clique em <b>Gerar novo token</b>, escolha o app, validade <b>Nunca expira</b> e marque: pages_show_list, pages_read_engagement, pages_manage_posts, instagram_basic, instagram_content_publish e business_management.</>,
        <>Cole o token abaixo. A Chave Secreta do app (Configurações → Básico) é opcional e deixa as chamadas mais seguras.</>,
      ]} />
      <form onSubmit={connect} className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="meta-token">Token do usuário do sistema</Label>
          <Input id="meta-token" value={token} onChange={(event) => setToken(event.target.value)} required minLength={20} autoComplete="off" placeholder="EAAG…" /></div>
        <div className="space-y-1.5"><Label htmlFor="meta-secret">Chave Secreta do app (opcional)</Label>
          <Input id="meta-secret" value={secret} onChange={(event) => setSecret(event.target.value)} autoComplete="off" pattern="[a-fA-F0-9]{0,64}" /></div>
        <div className="flex items-end"><Button type="submit" disabled={busy || token.trim().length < 20}>{busy ? <LoaderCircle className="animate-spin" /> : <Plug />}Conectar Meta</Button></div>
      </form>
      <Problem text={error} />
    </div>}
    {status?.connected ? <Problem text={error} /> : null}
  </Card>
}

// ------------------------------------------------------------------ Google Ads

function GoogleAdsCard() {
  const [status, setStatus] = useState<AdsStatus | null>(null)
  const [form, setForm] = useState({ client_id: "", client_secret: "", login_customer_id: "", developer_token: "" })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [copied, setCopied] = useState(false)
  const [origin, setOrigin] = useState("")
  const redirect = `${origin}/app/marketing/integracoes/google`

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the address is only known in the browser
    setOrigin(window.location.origin)
    marketingCall<AdsStatus>("/ads/google").then((body) => {
      setStatus(body); setForm((current) => ({ ...current, client_id: body.client_id, login_customer_id: body.login_customer_id }))
    }).catch((problem) => setError(errorText(problem, "Não foi possível carregar.")))
  }, [])

  async function connect(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true); setError("")
    try {
      const body = await marketingCall<{ auth_url: string }>("/ads/google/setup", { method: "POST", body: JSON.stringify({ ...form, client_id: form.client_id.trim(), client_secret: form.client_secret.trim(), developer_token: form.developer_token.trim(), redirect_uri: redirect }) })
      window.location.assign(body.auth_url)
    } catch (problem) { setError(errorText(problem, "Não foi possível conectar.")); setBusy(false) }
  }
  async function disconnect() {
    setBusy(true); setError("")
    try { await marketingCall("/ads/google", { method: "DELETE" }); setStatus(await marketingCall<AdsStatus>("/ads/google")) } catch (problem) { setError(errorText(problem, "Não foi possível desconectar.")) } finally { setBusy(false) }
  }
  const set = (key: keyof typeof form, value: string) => setForm((current) => ({ ...current, [key]: value }))

  return <Card icon={Megaphone} title="Google Ads" subtitle="Campanhas, investimento e resultados de cada cliente, sincronizados a cada 6 horas e no relatório mensal." connected={status?.connected}>
    <p className="rounded-xl bg-muted/40 p-3 text-xs text-muted-foreground">Quem paga os anúncios é o cliente, direto ao Google (cartão ou boleto em Faturamento, na conta Google Ads dele). A Kiara só lê os números e ajusta campanhas e orçamentos com a autorização da agência.</p>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : <>
      {status.connected ? <div className="space-y-3">
        <p className="text-sm">Conectado{status.connected_at ? ` em ${formatDateTime(status.connected_at)}` : ""}{status.login_customer_id ? ` · conta de administrador ${status.login_customer_id.replace(/(\d{3})(\d{3})(\d{4})/, "$1-$2-$3")}` : ""}.</p>
        <Problem text={status.problem} />
        <div><p className="mb-1.5 text-sm font-medium">{status.accounts.length} conta(s) de anúncios</p>
          <ul className="grid gap-1.5 sm:grid-cols-2">{status.accounts.map((account) => <li key={account.customer_id} className="rounded-xl border px-3 py-2 text-sm">
            <span className="block truncate font-medium">{account.name}</span><span className="text-xs text-muted-foreground">{account.customer_id.replace(/(\d{3})(\d{3})(\d{4})/, "$1-$2-$3")}{account.currency ? ` · ${account.currency}` : ""}</span></li>)}</ul></div>
        <div className="flex flex-wrap gap-2"><Button variant="outline" asChild><Link href="/app/marketing/clientes">Ligar a conta de cada cliente</Link></Button>
          <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Desconectar</Button></div>
        <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Trocar as credenciais ou reconectar</summary><div className="pt-3">{googleForm()}</div></details>
      </div> : googleForm()}
    </>}
  </Card>

  function googleForm() {
    return <div className="space-y-4">
      <Steps items={[
        <>No <A href="https://console.cloud.google.com/projectcreate">Google Cloud</A>, crie um projeto da agência e ative a <A href="https://console.cloud.google.com/apis/library/googleads.googleapis.com">Google Ads API</A>.</>,
        <>Em APIs e serviços → <b>Tela de permissão OAuth</b>, escolha Externo, preencha o nome da agência e clique em <b>Publicar app</b> (em modo teste o acesso expira em 7 dias).</>,
        <>Em <A href="https://console.cloud.google.com/apis/credentials">Credenciais</A> → Criar credenciais → <b>ID do cliente OAuth</b> → Aplicativo da Web. Em “URIs de redirecionamento autorizados”, cole:
          <span className="mt-1.5 flex items-center gap-2"><code className="min-w-0 truncate rounded bg-muted px-2 py-1 text-xs">{redirect}</code>
            <Button type="button" size="sm" variant="outline" onClick={() => { void navigator.clipboard.writeText(redirect).then(() => setCopied(true)) }}>{copied ? <Check /> : <Copy />}{copied ? "Copiado" : "Copiar"}</Button></span></>,
        <>Cole o ID do cliente e a chave secreta abaixo. Se a agência gerencia os clientes por uma <b>conta de administrador (MCC)</b>, informe o ID dela. Se o <A href="https://ads.google.com/aw/apicenter">Centro de API</A> mostrar um token de desenvolvedor, cole também.</>,
        <>Clique em Conectar e entre com o Google que tem acesso às contas de anúncios dos clientes.</>,
      ]} />
      <form onSubmit={connect} className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="ga-client">ID do cliente OAuth</Label>
          <Input id="ga-client" value={form.client_id} onChange={(event) => set("client_id", event.target.value)} required placeholder="123-abc.apps.googleusercontent.com" autoComplete="off" /></div>
        <div className="space-y-1.5"><Label htmlFor="ga-secret">Chave secreta do cliente</Label>
          <Input id="ga-secret" value={form.client_secret} onChange={(event) => set("client_secret", event.target.value)} placeholder={status?.configured ? "Já salva (preencha só para trocar)" : "GOCSPX-…"} required={!status?.configured} autoComplete="off" /></div>
        <div className="space-y-1.5"><Label htmlFor="ga-mcc">ID da conta de administrador (opcional)</Label>
          <Input id="ga-mcc" value={form.login_customer_id} onChange={(event) => set("login_customer_id", event.target.value)} placeholder="123-456-7890" inputMode="numeric" /></div>
        <div className="space-y-1.5"><Label htmlFor="ga-dev">Token de desenvolvedor (se tiver)</Label>
          <Input id="ga-dev" value={form.developer_token} onChange={(event) => set("developer_token", event.target.value)} placeholder={status?.has_developer_token ? "Já salvo" : ""} autoComplete="off" /></div>
        <div className="flex items-end"><Button type="submit" disabled={busy || !form.client_id.trim() || !origin}>{busy ? <LoaderCircle className="animate-spin" /> : <Plug />}Conectar Google Ads</Button></div>
      </form>
      <Problem text={error} />
    </div>
  }
}

// ------------------------------------------------------------------ Meta AI (Muse)

function MuseCard() {
  const [status, setStatus] = useState<AiStatus | null>(null)
  const [key, setKey] = useState("")
  const [model, setModel] = useState("muse-spark-1.1")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => { marketingCall<AiStatus>("/ai").then((body) => { setStatus(body); setModel(body.model) }).catch((problem) => setError(errorText(problem, "Não foi possível carregar."))) }, [])

  async function connect(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true); setError("")
    try { setStatus(await marketingCall<AiStatus>("/ai/connect", { method: "POST", body: JSON.stringify({ api_key: key.trim(), model: model.trim() || "muse-spark-1.1" }) })); setKey("") }
    catch (problem) { setError(errorText(problem, "Não foi possível conectar.")) } finally { setBusy(false) }
  }
  async function disconnect() {
    setBusy(true); setError("")
    try { setStatus(await marketingCall<AiStatus>("/ai/connect", { method: "DELETE" })) } catch (problem) { setError(errorText(problem, "Não foi possível desconectar.")) } finally { setBusy(false) }
  }

  return <Card icon={Bot} title="Meta AI · Muse (opcional)" subtitle="Use o modelo da Meta para escrever legendas, calendários, planos e relatórios. Sem ela, a IA da Kiara escreve tudo." connected={status?.connected}>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : status.connected ? <div className="space-y-3">
      <p className="text-sm">Os textos do Marketing estão sendo escritos pela Muse (<code className="text-xs">{status.model}</code>){status.connected_at ? ` desde ${formatDateTime(status.connected_at)}` : ""}. Se ela falhar ou ficar sem crédito, a Kiara assume sozinha, sem parar as automações.</p>
      <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Voltar para a IA da Kiara</Button>
    </div> : <div className="space-y-3">
      <Steps items={[
        <>Crie a conta da agência em <A href="https://dev.meta.ai">dev.meta.ai</A> (o uso é pago pela agência direto à Meta).</>,
        <>Gere uma <b>chave de API</b> e cole abaixo. O modelo padrão é o muse-spark-1.1; troque só se a Meta indicar outro.</>,
      ]} />
      <form onSubmit={connect} className="grid gap-3 sm:grid-cols-[1fr_200px_auto] sm:items-end">
        <div className="space-y-1.5"><Label htmlFor="muse-key">Chave da Meta AI</Label><Input id="muse-key" value={key} onChange={(event) => setKey(event.target.value)} required minLength={10} autoComplete="off" /></div>
        <div className="space-y-1.5"><Label htmlFor="muse-model">Modelo</Label><Input id="muse-model" value={model} onChange={(event) => setModel(event.target.value)} /></div>
        <Button type="submit" disabled={busy || key.trim().length < 10}>{busy ? <LoaderCircle className="animate-spin" /> : <Plug />}Conectar</Button>
      </form>
    </div>}
    <Problem text={error} />
  </Card>
}
