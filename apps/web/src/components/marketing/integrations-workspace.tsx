"use client"

import Link from "next/link"
import { useEffect, useState } from "react"
import { Bot, Camera, Check, Clapperboard, Copy, ExternalLink, LoaderCircle, Megaphone, Plug, Trash2, TriangleAlert } from "lucide-react"
import { PageHeader } from "@/components/app-shell/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"
import { formatDateTime, type AdsStatus, type AiStatus, type SocialStatus, type TikTokPrivacy, type TikTokStatus } from "@/lib/marketing"
import { marketingCall } from "@/components/marketing/reports-workspace"

const errorText = (problem: unknown, fallback: string) => problem instanceof Error ? problem.message : fallback

/** KIARA Marketing → Integrações: the agency connects its own Meta, Google Ads and (optional) Meta AI once. */
export function IntegrationsWorkspace({ notice }: { notice?: string }) {
  return <div className="mx-auto w-full max-w-4xl space-y-6">
    <PageHeader eyebrow="KIARA Marketing" title="Integrações" description="Opcional. Sem elas, a Kiara avisa e você posta do celular." />
    {notice ? <p className="rounded-xl bg-emerald-400/10 p-3 text-sm text-emerald-100">{notice}</p> : null}
    <MetaCard />
    <TikTokCard />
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

/** Not connected yet: only a button; the how-to opens when the person decides to connect. */
function Setup({ children }: { children: React.ReactNode }) {
  return <details>
    <summary className="inline-flex cursor-pointer list-none items-center gap-2 rounded-full border px-4 py-2 text-sm font-medium hover:bg-muted/50 [&::-webkit-details-marker]:hidden"><Plug className="size-4" aria-hidden="true" />Conectar</summary>
    <div className="mt-4 space-y-4">{children}</div>
  </details>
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

  return <Card icon={Camera} title="Instagram e Facebook (Meta)" subtitle="A Kiara posta sozinha no feed, Reels e Stories." connected={status?.connected}>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : status.connected ? <div className="space-y-3">
      <p className="text-sm">Conectado como <span className="font-medium">{status.name || "usuário do sistema"}</span>{status.connected_at ? ` em ${formatDateTime(status.connected_at)}` : ""}.</p>
      <Problem text={status.problem} />
      <div><p className="mb-1.5 text-sm font-medium">{status.accounts.length} Página(s) visível(is)</p>
        <ul className="grid gap-1.5 sm:grid-cols-2">{status.accounts.map((account) => <li key={account.page_id} className="rounded-xl border px-3 py-2 text-sm">
          <span className="block truncate font-medium">{account.page_name}</span>
          <span className="block truncate text-xs text-muted-foreground">{account.ig_user_id ? `Instagram @${account.ig_username || account.ig_user_id}` : "Sem Instagram profissional ligado"}</span></li>)}</ul></div>
      <div className="flex flex-wrap gap-2"><Button variant="outline" asChild><Link href="/app/marketing/automacao">Escolher as contas da empresa</Link></Button>
        <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Desconectar</Button></div>
    </div> : <Setup>
      <Steps items={[
        <>No <A href="https://business.facebook.com/settings">Gerenciador de Negócios</A> da empresa, em Contas → Páginas e Contas do Instagram, confira se a Página e o Instagram da empresa estão lá. O Instagram precisa ser conta Profissional ligada à Página.</>,
        <>Em <A href="https://developers.facebook.com/apps">Meta for Developers</A>, crie um app do tipo <b>Empresa</b> ligado ao seu negócio (é da sua empresa; a Kiara não tem app próprio).</>,
        <>De volta ao Gerenciador, em Usuários → <b>Usuários do sistema</b>, crie um usuário Administrador e use “Atribuir ativos” para dar controle total das Páginas, dos Instagrams e do app.</>,
        <>Clique em <b>Gerar novo token</b>, escolha o app, validade <b>Nunca expira</b> e marque: pages_show_list, pages_read_engagement, pages_manage_posts, instagram_basic, instagram_content_publish, instagram_manage_insights e business_management. Para anúncios no WhatsApp, marque também ads_management, ads_read, pages_manage_ads e leads_retrieval.</>,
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
    </Setup>}
    {status?.connected ? <Problem text={error} /> : null}
  </Card>
}

// ------------------------------------------------------------------ TikTok

const TIKTOK_PRIVACY: { value: TikTokPrivacy; label: string }[] = [
  { value: "PUBLIC_TO_EVERYONE", label: "Todo mundo" },
  { value: "FOLLOWER_OF_CREATOR", label: "Seguidores" },
  { value: "MUTUAL_FOLLOW_FRIENDS", label: "Amigos" },
  { value: "SELF_ONLY", label: "Só eu" },
]

/** The company's own TikTok through TikTok's login (official API). Who sees the videos is always the owner's choice. */
function TikTokCard() {
  const [status, setStatus] = useState<TikTokStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => { marketingCall<TikTokStatus>("/tiktok").then(setStatus).catch((problem) => setError(errorText(problem, "Não foi possível carregar."))) }, [])

  async function connect() {
    setBusy(true); setError("")
    try { window.location.assign((await marketingCall<{ auth_url: string }>("/tiktok/authorize", { method: "POST" })).auth_url) }
    catch (problem) { setError(errorText(problem, "Não foi possível conectar.")); setBusy(false) }
  }
  async function save(privacy: TikTokPrivacy, ownBrand: boolean) {
    setBusy(true); setError("")
    try { setStatus(await marketingCall<TikTokStatus>("/tiktok/settings", { method: "PUT", body: JSON.stringify({ privacy, own_brand: ownBrand }) })) }
    catch (problem) { setError(errorText(problem, "Não foi possível salvar.")) } finally { setBusy(false) }
  }
  async function disconnect() {
    setBusy(true); setError("")
    try { setStatus(await marketingCall<TikTokStatus>("/tiktok", { method: "DELETE" }).then(() => marketingCall<TikTokStatus>("/tiktok"))) }
    catch (problem) { setError(errorText(problem, "Não foi possível desconectar.")) } finally { setBusy(false) }
  }

  return <Card icon={Clapperboard} title="TikTok" subtitle="A Kiara posta seus vídeos sozinha no horário." connected={status?.connected}>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : status.connected ? <div className="space-y-4">
      <p className="text-sm">Conectado como <span className="font-medium">{status.name || "sua conta"}</span>{status.connected_at ? ` em ${formatDateTime(status.connected_at)}` : ""}.</p>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Quem pode ver os vídeos</legend>
        <div className="flex flex-wrap gap-1.5" role="radiogroup">{TIKTOK_PRIVACY.map((option) => <button key={option.value} type="button" role="radio" aria-checked={status.privacy === option.value}
          disabled={busy} onClick={() => void save(option.value, Boolean(status.own_brand))}
          className={cn("rounded-full border px-3 py-1.5 text-sm", status.privacy === option.value ? "border-primary bg-primary/15 text-foreground" : "text-muted-foreground hover:bg-muted/50")}>{option.label}</button>)}</div>
        {!status.privacy ? <p className="text-xs text-amber-300">Escolha uma opção para a Kiara poder postar.</p> : null}
      </fieldset>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={Boolean(status.own_brand)} disabled={busy || !status.privacy}
        onChange={(event) => status.privacy && void save(status.privacy, event.target.checked)} />
        <span>Os vídeos divulgam a minha própria marca <span className="block text-xs text-muted-foreground">O TikTok mostra “Conteúdo promocional” nesses posts.</span></span></label>
      <p className="text-xs text-muted-foreground">Ao publicar, você concorda com a <A href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en">Confirmação de Uso de Música</A> do TikTok.</p>
      <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Desconectar</Button>
    </div> : status.available ? <div className="space-y-2">
      <Button onClick={() => void connect()} disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : <Plug />}Conectar TikTok</Button>
      <p className="text-xs text-muted-foreground">Você entra com o seu login do TikTok e autoriza. A Kiara nunca vê a sua senha.</p>
    </div> : <p className="text-sm text-muted-foreground">Em breve.</p>}
    <Problem text={error} />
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

  return <Card icon={Megaphone} title="Google Ads" subtitle="Campanhas e resultados no relatório." connected={status?.connected}>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : <>
      {status.connected ? <div className="space-y-3">
        <p className="text-sm">Conectado{status.connected_at ? ` em ${formatDateTime(status.connected_at)}` : ""}{status.login_customer_id ? ` · conta de administrador ${status.login_customer_id.replace(/(\d{3})(\d{3})(\d{4})/, "$1-$2-$3")}` : ""}.</p>
        <Problem text={status.problem} />
        <div><p className="mb-1.5 text-sm font-medium">{status.accounts.length} conta(s) de anúncios</p>
          <ul className="grid gap-1.5 sm:grid-cols-2">{status.accounts.map((account) => <li key={account.customer_id} className="rounded-xl border px-3 py-2 text-sm">
            <span className="block truncate font-medium">{account.name}</span><span className="text-xs text-muted-foreground">{account.customer_id.replace(/(\d{3})(\d{3})(\d{4})/, "$1-$2-$3")}{account.currency ? ` · ${account.currency}` : ""}</span></li>)}</ul></div>
        <div className="flex flex-wrap gap-2"><Button variant="outline" asChild><Link href="/app/marketing/automacao">Ligar a conta da empresa</Link></Button>
          <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Desconectar</Button></div>
        <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Trocar as credenciais ou reconectar</summary><div className="pt-3">{googleForm()}</div></details>
      </div> : <Setup>{googleForm()}</Setup>}
    </>}
  </Card>

  function googleForm() {
    return <div className="space-y-4">
      <p className="text-xs text-muted-foreground">Os anúncios são pagos direto ao Google. A Kiara só lê os números.</p>
      <Steps items={[
        <>No <A href="https://console.cloud.google.com/projectcreate">Google Cloud</A>, crie um projeto da empresa e ative a <A href="https://console.cloud.google.com/apis/library/googleads.googleapis.com">Google Ads API</A>.</>,
        <>Em APIs e serviços → <b>Tela de permissão OAuth</b>, escolha Externo, preencha o nome da empresa e clique em <b>Publicar app</b> (em modo teste o acesso expira em 7 dias).</>,
        <>Em <A href="https://console.cloud.google.com/apis/credentials">Credenciais</A> → Criar credenciais → <b>ID do cliente OAuth</b> → Aplicativo da Web. Em “URIs de redirecionamento autorizados”, cole:
          <span className="mt-1.5 flex items-center gap-2"><code className="min-w-0 truncate rounded bg-muted px-2 py-1 text-xs">{redirect}</code>
            <Button type="button" size="sm" variant="outline" onClick={() => { void navigator.clipboard.writeText(redirect).then(() => setCopied(true)) }}>{copied ? <Check /> : <Copy />}{copied ? "Copiado" : "Copiar"}</Button></span></>,
        <>Cole o ID do cliente e a chave secreta abaixo. Se a sua conta fica dentro de uma <b>conta de administrador (MCC)</b>, informe o ID dela. Se o <A href="https://ads.google.com/aw/apicenter">Centro de API</A> mostrar um token de desenvolvedor, cole também.</>,
        <>Clique em Conectar e entre com o Google que tem acesso à conta de anúncios da empresa.</>,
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
  const [model, setModel] = useState("muse-spark-1.1")  // the Meta default; admins see it in the status only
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

  return <Card icon={Bot} title="Meta AI (opcional)" subtitle="Textos escritos pela IA da Meta. Sem ela, a Kiara escreve." connected={status?.connected}>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : status.connected ? <div className="space-y-3">
      <p className="text-sm">Conectada{status.connected_at ? ` desde ${formatDateTime(status.connected_at)}` : ""}. Se ela falhar, a Kiara assume.</p>
      <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Voltar para a IA da Kiara</Button>
    </div> : <Setup>
      <Steps items={[
        <>Crie a conta da empresa em <A href="https://dev.meta.ai">dev.meta.ai</A> (pago direto à Meta).</>,
        <>Gere uma <b>chave de API</b> e cole abaixo.</>,
      ]} />
      <form onSubmit={connect} className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
        <div className="space-y-1.5"><Label htmlFor="muse-key">Chave da Meta AI</Label><Input id="muse-key" value={key} onChange={(event) => setKey(event.target.value)} required minLength={10} autoComplete="off" /></div>
        <Button type="submit" disabled={busy || key.trim().length < 10}>{busy ? <LoaderCircle className="animate-spin" /> : <Plug />}Conectar</Button>
      </form>
    </Setup>}
    <Problem text={error} />
  </Card>
}
