"use client"

import Link from "next/link"
import { useEffect, useState } from "react"
import { Camera, Check, Clapperboard, Copy, ExternalLink, LoaderCircle, Megaphone, Plug, Trash2, TriangleAlert } from "lucide-react"
import { PageHeader } from "@/components/app-shell/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"
import { formatDateTime, type AdsStatus, type MarketingData, type MetaCapability, type SocialStatus, type TikTokPrivacy, type TikTokStatus } from "@/lib/marketing"
import { marketingCall } from "@/components/marketing/reports-workspace"
import { metaLoginCode } from "@/lib/facebook-sdk"

const errorText = (problem: unknown, fallback: string) => problem instanceof Error ? problem.message : fallback

/** KIARA Marketing → Integrações: the agency connects its own Meta, TikTok and Google Ads once. */
export function IntegrationsWorkspace({ notice, admin = false }: { notice?: string; admin?: boolean }) {
  return <div className="mx-auto w-full max-w-4xl space-y-6">
    <PageHeader eyebrow="KIARA Marketing" title="Integrações" description="Opcional. Sem elas, você posta do celular." />
    {notice ? <p className="rounded-xl bg-emerald-400/10 p-3 text-sm text-emerald-100">{notice}</p> : null}
    <MetaCard />
    <TikTokCard />
    <GoogleAdsCard admin={admin} />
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

const META_PERMISSIONS = "pages_show_list, pages_read_engagement, pages_manage_posts, instagram_basic, instagram_content_publish, instagram_manage_insights, business_management, ads_management, ads_read, pages_manage_ads e leads_retrieval"

const META_STEPS: { title: string; body: React.ReactNode }[] = [
  { title: "Confira a Página e o Instagram", body: <>Abra o <A href="https://business.facebook.com/settings">Gerenciador de Negócios</A> e veja em Contas → Páginas se a Página da empresa está lá. O Instagram precisa ser <b>conta Profissional</b> ligada a essa Página. Para anunciar no WhatsApp, ligue também o WhatsApp da empresa à Página (Configurações da Página → WhatsApp).</> },
  { title: "Crie o app da empresa", body: <>Em <A href="https://developers.facebook.com/apps/create/">Meta for Developers</A>, clique em Criar app, escolha o tipo <b>Empresa</b> e ligue ao seu negócio. O app é da sua empresa.</> },
  { title: "Crie o usuário do sistema", body: <>No Gerenciador, vá em Usuários → <b>Usuários do sistema</b>, crie um usuário <b>Administrador</b> e em “Atribuir ativos” dê controle total da Página, do Instagram, da conta de anúncios e do app.</> },
  { title: "Gere o token", body: <>Ainda no usuário do sistema, clique em <b>Gerar novo token</b>, escolha o app, validade <b>Nunca expira</b> e marque todas estas permissões: <span className="text-muted-foreground">{META_PERMISSIONS}</span>.</> },
]

const CAPABILITY_TEXT: Record<MetaCapability, string> = {
  publish: "Postar no feed, Reels e Stories", insights: "Medir alcance e aprender com os posts",
  ads: "Anúncios que levam ao WhatsApp", leads: "Receber leads dos formulários da Meta",
  messages: "Direct e Messenger na Caixa de entrada",
}

/** Meta, one step at a time: the owner never faces the whole how-to at once; after connecting, a checklist says what works. */
function MetaCard() {
  const [status, setStatus] = useState<SocialStatus | null>(null)
  const [step, setStep] = useState<number | null>(null)
  const [token, setToken] = useState("")
  const [secret, setSecret] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [linked, setLinked] = useState("")

  useEffect(() => { marketingCall<SocialStatus>("/social").then(setStatus).catch((problem) => setError(errorText(problem, "Não foi possível carregar."))) }, [])

  /** One Page only: it is the company's, so Kiara links it to the brand right away and starts measuring. */
  async function linkSingle(result: SocialStatus) {
    if (result.accounts.length !== 1) return
    const account = result.accounts[0]
    const data = await marketingCall<MarketingData>("")
    const brand = data.clients[0]
    if (!brand || brand.fb_page_id || brand.ig_user_id) return
    await marketingCall(`/clients/${brand.id}/channels`, { method: "PUT", body: JSON.stringify({ fb_page_id: account.page_id, ig_user_id: account.ig_user_id, require_approval: brand.require_approval }) })
    setLinked(account.ig_username ? `@${account.ig_username}` : account.page_name)
  }

  async function connect(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true); setError("")
    try {
      const result = await marketingCall<SocialStatus>("/social/connect", { method: "POST", body: JSON.stringify({ access_token: token.trim(), app_secret: secret.trim().toLowerCase() }) })
      setStatus(result); setToken(""); setSecret(""); setStep(null)
      await linkSingle(result).catch(() => undefined)
    } catch (problem) { setError(errorText(problem, "Não foi possível conectar.")) } finally { setBusy(false) }
  }
  /** One click: Meta's window, then Kiara links the company's Page and Instagram by herself. */
  async function oneClick() {
    if (!status?.oauth) return
    setBusy(true); setError("")
    try {
      const code = await metaLoginCode(status.oauth.app_id, status.oauth.config_id, status.oauth.graph_version)
      const result = await marketingCall<SocialStatus>("/social/connect-oauth", { method: "POST", body: JSON.stringify({ code }) })
      setStatus(result); setStep(null)
      await linkSingle(result).catch(() => undefined)
    } catch (problem) { setError(errorText(problem, "Não foi possível conectar.")) } finally { setBusy(false) }
  }
  async function disconnect() {
    setBusy(true); setError("")
    try { setStatus(await marketingCall<SocialStatus>("/social/connect", { method: "DELETE" })); setLinked("") } catch (problem) { setError(errorText(problem, "Não foi possível desconectar.")) } finally { setBusy(false) }
  }

  const wizard = step !== null ? <div className="space-y-4 rounded-2xl border p-4">
    <div className="flex items-center gap-1.5" aria-hidden="true">{[...META_STEPS, null].map((_, index) => <span key={index} className={cn("h-1 flex-1 rounded-full", index <= step ? "bg-primary" : "bg-muted")} />)}</div>
    <p className="text-xs text-muted-foreground">Passo {step + 1} de {META_STEPS.length + 1}</p>
    {step < META_STEPS.length ? <>
      <h3 className="font-medium">{META_STEPS[step].title}</h3>
      <p className="text-sm">{META_STEPS[step].body}</p>
      {step === META_STEPS.length - 1 ? <Button size="sm" variant="outline" onClick={() => void navigator.clipboard?.writeText(META_PERMISSIONS.replace(" e ", ", "))}><Copy />Copiar lista de permissões</Button> : null}
      <div className="flex gap-2">
        <Button variant="ghost" onClick={() => setStep(step === 0 ? null : step - 1)}>{step === 0 ? "Cancelar" : "Voltar"}</Button>
        <Button onClick={() => setStep(step + 1)}><Check />Já fiz, próximo</Button>
      </div>
    </> : <form onSubmit={connect} className="space-y-3">
      <h3 className="font-medium">Cole o token</h3>
      <div className="space-y-1.5"><Label htmlFor="meta-token">Token do usuário do sistema</Label>
        <Input id="meta-token" value={token} onChange={(event) => setToken(event.target.value)} required minLength={20} autoComplete="off" placeholder="EAAG…" /></div>
      <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Chave Secreta do app (opcional)</summary>
        <div className="mt-2 space-y-1.5"><p className="text-xs text-muted-foreground">Em Configurações → Básico do app. Deixa as chamadas mais seguras.</p>
          <Input id="meta-secret" aria-label="Chave Secreta do app" value={secret} onChange={(event) => setSecret(event.target.value)} autoComplete="off" pattern="[a-fA-F0-9]{0,64}" /></div></details>
      <Problem text={error} />
      <div className="flex gap-2">
        <Button type="button" variant="ghost" onClick={() => setStep(step - 1)}>Voltar</Button>
        <Button type="submit" disabled={busy || token.trim().length < 20}>{busy ? <LoaderCircle className="animate-spin" /> : <Plug />}Conectar</Button>
      </div>
    </form>}
  </div> : null

  return <Card icon={Camera} title="Instagram e Facebook (Meta)" subtitle="Postar, medir resultados e anunciar no WhatsApp." connected={status?.connected}>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : status.connected ? <div className="space-y-3">
      {linked ? <p className="rounded-xl bg-emerald-400/10 p-3 text-sm text-emerald-100">Pronto: {linked} ligado à sua marca. A Kiara já começou a medir os posts.</p> : null}
      <Problem text={status.problem} />
      {status.capabilities ? <ul className="space-y-1.5">{(Object.keys(CAPABILITY_TEXT) as MetaCapability[]).map((key) => {
        const item = status.capabilities![key]
        if (!item) return null  // saved before this capability existed
        return <li key={key} className="flex items-start gap-2 text-sm">
          {item.ok ? <Check className="mt-0.5 size-4 shrink-0 text-emerald-400" aria-hidden="true" /> : <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-400" aria-hidden="true" />}
          <span>{CAPABILITY_TEXT[key]}{item.ok ? "" : <span className="block text-xs text-muted-foreground">Falta a permissão {item.missing.join(", ")}.</span>}</span>
        </li>
      })}</ul> : null}
      <p className="text-xs text-muted-foreground">{status.accounts.length} Página(s): {status.accounts.map((account) => account.ig_username ? `${account.page_name} (@${account.ig_username})` : `${account.page_name} (sem Instagram profissional)`).join(", ")}</p>
      {wizard}
      {step === null ? <div className="flex flex-wrap gap-2">
        {status.capabilities && Object.values(status.capabilities).some((item) => !item.ok) ? <Button onClick={() => setStep(META_STEPS.length - 1)}>Atualizar o token</Button> : null}
        {!linked ? <Button variant="outline" asChild><Link href="/app/marketing">Escolher as contas da empresa</Link></Button> : null}
        <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Desconectar</Button>
      </div> : null}
    </div> : status.oauth ? <div className="space-y-3">
      {wizard ?? <>
        <Button size="lg" className="bg-[#1877F2] text-white hover:bg-[#1877F2]/90" onClick={() => void oneClick()} disabled={busy}>
          {busy ? <LoaderCircle className="animate-spin" /> : <Plug />}{busy ? "Conectando com a Meta…" : "Conectar com a Meta"}</Button>
        <p className="text-xs text-muted-foreground">Na janela da Meta, entre e escolha a Página e o Instagram da empresa. Se a janela não aparecer, permita pop-ups para este site.</p>
        <Problem text={error} />
        <button type="button" className="text-xs text-muted-foreground underline-offset-2 hover:underline" onClick={() => setStep(0)}>Prefere usar um app seu na Meta?</button>
      </>}
    </div> : wizard ?? <Button onClick={() => setStep(0)}><Plug />Conectar passo a passo</Button>}
    {status?.connected && step === null ? <Problem text={error} /> : null}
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

function GoogleAdsCard({ admin }: { admin: boolean }) {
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
  /** Kiara's own Google app: straight to Google's consent page, nothing to paste. */
  async function oneClick() {
    setBusy(true); setError("")
    try {
      const body = await marketingCall<{ auth_url: string }>("/ads/google/setup", { method: "POST", body: JSON.stringify({ redirect_uri: redirect }) })
      window.location.assign(body.auth_url)
    } catch (problem) { setError(errorText(problem, "Não foi possível conectar.")); setBusy(false) }
  }
  if (status && !status.connected && !status.one_click && !admin) return null  // the paste-your-keys setup is for admins only

  return <Card icon={Megaphone} title="Google Ads" subtitle="Campanhas e resultados no relatório." connected={status?.connected}>
    {!status ? <LoaderCircle className="animate-spin text-muted-foreground" /> : <>
      {status.connected ? <div className="space-y-3">
        <p className="text-sm">Conectado{status.connected_at ? ` em ${formatDateTime(status.connected_at)}` : ""}{status.login_customer_id ? ` · conta de administrador ${status.login_customer_id.replace(/(\d{3})(\d{3})(\d{4})/, "$1-$2-$3")}` : ""}.</p>
        <Problem text={status.problem} />
        <div><p className="mb-1.5 text-sm font-medium">{status.accounts.length} conta(s) de anúncios</p>
          <ul className="grid gap-1.5 sm:grid-cols-2">{status.accounts.map((account) => <li key={account.customer_id} className="rounded-xl border px-3 py-2 text-sm">
            <span className="block truncate font-medium">{account.name}</span><span className="text-xs text-muted-foreground">{account.customer_id.replace(/(\d{3})(\d{3})(\d{4})/, "$1-$2-$3")}{account.currency ? ` · ${account.currency}` : ""}</span></li>)}</ul></div>
        <div className="flex flex-wrap gap-2"><Button variant="outline" asChild><Link href="/app/marketing">Ligar a conta da empresa</Link></Button>
          <Button variant="ghost" className="text-destructive" onClick={() => void disconnect()} disabled={busy}><Trash2 />Desconectar</Button></div>
        <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Trocar as credenciais ou reconectar</summary><div className="pt-3">{googleForm()}</div></details>
      </div> : status.one_click ? <div className="space-y-3">
        <Button size="lg" onClick={() => void oneClick()} disabled={busy || !origin}>{busy ? <LoaderCircle className="animate-spin" /> : <Plug />}Conectar Google Ads</Button>
        <p className="text-xs text-muted-foreground">Entre com o Google que tem acesso à conta de anúncios da empresa. Os anúncios são pagos direto ao Google.</p>
        <Problem text={error} />
        {admin ? <details className="text-sm"><summary className="cursor-pointer text-xs text-muted-foreground">Usar credenciais próprias</summary><div className="pt-3">{googleForm()}</div></details> : null}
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

