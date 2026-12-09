"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { BadgeCheck, Check, CircleAlert, Copy, CreditCard, ExternalLink, LoaderCircle, RefreshCw, ShieldCheck, Unplug } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"

type OfficialStatus = {
  connected: boolean; platform_ready: boolean; app_id: string; config_id: string; graph_version: string
  display_phone_number?: string; verified_name?: string; quality_rating?: string; registered?: boolean; manager_url?: string
  missing_settings?: string[]; webhook_url?: string; verify_token?: string
}
type ManualForm = { access_token: string; waba_id: string; phone_number_id: string; app_secret: string }
const EMPTY_FORM: ManualForm = { access_token: "", waba_id: "", phone_number_id: "", app_secret: "" }
type SessionInfo = { waba_id: string; phone_number_id: string }
type FacebookSdk = {
  init(options: { appId: string; autoLogAppEvents: boolean; xfbml: boolean; version: string }): void
  login(callback: (response: { authResponse?: { code?: string } | null }) => void, options: Record<string, unknown>): void
}
declare global { interface Window { FB?: FacebookSdk; fbAsyncInit?: () => void } }

async function officialRequest<T>(action: "status" | "connect" | "connect-manual" | "disconnect", body?: unknown): Promise<T> {
  const response = await fetch(`/api/whatsapp-official/${action}`, {
    method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(action.startsWith("connect") ? 60_000 : 20_000),
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof payload?.error?.message === "string" ? payload.error.message : "Não foi possível falar com a Kiara.")
  return payload as T
}

/** Loads Meta's JavaScript SDK once, only when the client decides to connect. */
function loadFacebookSdk(appId: string, version: string): Promise<FacebookSdk> {
  if (window.FB) return Promise.resolve(window.FB)
  return new Promise((resolve, reject) => {
    window.fbAsyncInit = () => {
      window.FB!.init({ appId, autoLogAppEvents: true, xfbml: false, version })
      resolve(window.FB!)
    }
    const script = document.createElement("script")
    script.src = "https://connect.facebook.net/en_US/sdk.js"
    script.async = true
    script.crossOrigin = "anonymous"
    script.onerror = () => reject(new Error("Não foi possível abrir a Meta. Desative bloqueadores de anúncio para este site e tente de novo."))
    document.body.appendChild(script)
  })
}

const qualityLabels: Record<string, { label: string; tone: string }> = {
  GREEN: { label: "Qualidade alta", tone: "text-emerald-400" }, YELLOW: { label: "Qualidade média", tone: "text-amber-400" },
  RED: { label: "Qualidade baixa", tone: "text-destructive" },
}

type GuideStep = { title: string; text: string; href: (appId: string) => string; action: string; needsApp?: boolean }
/** Each step opens the exact Meta page; with the App ID the links go straight into the client's own app. */
const GUIDE: GuideStep[] = [
  { title: "Crie o app na Meta", action: "Criar app na Meta", href: () => "https://developers.facebook.com/apps/create/",
    text: "Escolha o caso de uso \"Conectar-se com clientes pelo WhatsApp\" e ligue ao portfólio da sua empresa. Ao terminar, cole abaixo o ID do app (aparece no topo da página do app)." },
  { title: "Adicione o seu número", action: "Abrir configuração da API", needsApp: true,
    href: (appId) => appId ? `https://developers.facebook.com/apps/${appId}/whatsapp-business/wa-dev-console/` : "https://developers.facebook.com/apps/create/",
    text: "Em Configuração da API, clique em Adicionar número de telefone e confirme pelo código SMS. Use um número dedicado ao atendimento: ele sai do aplicativo do WhatsApp no celular. Copie o Identificador do número e o Identificador da conta do WhatsApp Business." },
  { title: "Cadastre a forma de pagamento", action: "Abrir pagamentos na Meta", href: () => "https://business.facebook.com/billing_hub/payment_settings/",
    text: "Adicione o cartão da sua empresa para o WhatsApp. A Meta cobra direto de você, só pelo que for usado; as primeiras 1.000 respostas do mês são grátis. Sem cartão, a Meta entrega só as mensagens gratuitas." },
  { title: "Gere o token permanente", action: "Abrir usuários do sistema", href: () => "https://business.facebook.com/settings/system-users",
    text: "Crie um usuário do sistema Admin, clique em Atribuir ativos e dê controle total do app e da conta do WhatsApp. Depois clique em Gerar token: validade Nunca, permissões whatsapp_business_management e whatsapp_business_messaging." },
  { title: "Copie a chave secreta do app", action: "Abrir configurações do app", needsApp: true,
    href: (appId) => appId ? `https://developers.facebook.com/apps/${appId}/settings/basic/` : "https://developers.facebook.com/apps/create/",
    text: "Em Configurações do app → Básico, clique em Mostrar na Chave secreta do aplicativo. Ela confirma que as mensagens que chegam são mesmo da Meta." },
]
const WIZARD_KEY = "kiara-wa-official-wizard:v1"

function CopyField({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false)
  return <div className="min-w-0 space-y-1">
    <p className="text-xs text-muted-foreground">{label}</p>
    <div className="flex items-center gap-2">
      <code className="min-w-0 flex-1 break-all rounded-md border bg-muted/40 px-2 py-1.5 text-xs">{value}</code>
      <Button type="button" variant="outline" size="icon" className="size-8 shrink-0" aria-label={`Copiar ${label}`}
        onClick={() => { void navigator.clipboard.writeText(value).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) }) }}>
        {copied ? <Check /> : <Copy />}</Button>
    </div>
  </div>
}

/** The client's own Meta app, step by step: each step opens the right Meta page; at the end 4 values are pasted
 *  and Kiara checks them with Meta, subscribes the webhook and activates the number by itself. */
function ManualConnect({ onConnected, disabled }: { onConnected: () => Promise<void>; disabled: boolean }) {
  const [form, setForm] = useState<ManualForm>(EMPTY_FORM)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState("")
  const [progress, setProgress] = useState<{ done: number[]; appId: string }>(() => {
    if (typeof window === "undefined") return { done: [], appId: "" }
    try {
      const saved = JSON.parse(window.localStorage.getItem(WIZARD_KEY) ?? "null")
      return { done: Array.isArray(saved?.done) ? saved.done.filter((item: unknown) => typeof item === "number") : [], appId: typeof saved?.appId === "string" ? saved.appId : "" }
    } catch { return { done: [], appId: "" } }
  })
  const appId = /^\d{5,30}$/.test(progress.appId) ? progress.appId : ""
  function remember(next: { done: number[]; appId: string }) {
    setProgress(next)
    try { window.localStorage.setItem(WIZARD_KEY, JSON.stringify(next)) } catch { /* private mode */ }
  }
  function toggle(index: number) {
    remember({ ...progress, done: progress.done.includes(index) ? progress.done.filter((item) => item !== index) : [...progress.done, index] })
  }
  const fields: { key: keyof ManualForm; label: string; hint: string; secret?: boolean; numeric?: boolean }[] = [
    { key: "phone_number_id", label: "Identificador do número de telefone", hint: "Só números (passo 2)", numeric: true },
    { key: "waba_id", label: "Identificador da conta do WhatsApp Business", hint: "Só números (passo 2)", numeric: true },
    { key: "access_token", label: "Token permanente", hint: "Começa com EAA… (passo 4)", secret: true },
    { key: "app_secret", label: "Chave secreta do aplicativo", hint: "32 letras e números (passo 5)", secret: true },
  ]
  const ready = /^\d{5,30}$/.test(form.phone_number_id.trim()) && /^\d{5,30}$/.test(form.waba_id.trim())
    && form.access_token.trim().length >= 40 && /^[0-9a-fA-F]{32}$/.test(form.app_secret.trim())
  const current = GUIDE.findIndex((_, index) => !progress.done.includes(index))

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!ready) return
    setSending(true); setError("")
    try {
      await officialRequest("connect-manual", Object.fromEntries(Object.entries(form).map(([key, value]) => [key, value.trim()])))
      setForm(EMPTY_FORM)
      try { window.localStorage.removeItem(WIZARD_KEY) } catch { /* private mode */ }
      await onConnected()
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível conectar.") }
    finally { setSending(false) }
  }

  return <div className="space-y-4">
    <div className="flex items-center justify-between gap-3 text-sm">
      <p className="font-medium">Passo a passo na Meta <span className="font-normal text-muted-foreground">· cerca de 15 minutos</span></p>
      <span className="shrink-0 text-xs text-muted-foreground">{progress.done.length} de {GUIDE.length}</span>
    </div>
    <div className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true"><div className="h-full rounded-full bg-primary transition-all" style={{ width: `${(progress.done.length / GUIDE.length) * 100}%` }} /></div>
    <ol className="space-y-2">
      {GUIDE.map((step, index) => {
        const done = progress.done.includes(index)
        const open = index === current
        return <li key={step.title} className={cn("rounded-xl border p-3 text-sm transition-colors", open && "border-primary/40 bg-primary/5", done && "opacity-70")}>
          <div className="flex items-start gap-3">
            <button type="button" onClick={() => toggle(index)} aria-pressed={done} aria-label={done ? `Desmarcar ${step.title}` : `Marcar ${step.title} como feito`}
              className={cn("mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full border text-xs font-semibold", done ? "border-emerald-500 bg-emerald-500 text-white" : "border-primary/40 text-primary")}>
              {done ? <Check className="size-3.5" /> : index + 1}</button>
            <div className="min-w-0 flex-1">
              <p className="font-medium">{step.title}</p>
              {open || !done ? <p className="mt-0.5 text-muted-foreground">{step.text}</p> : null}
              {!done ? <div className="mt-2 flex flex-wrap items-center gap-2">
                <Button asChild size="sm" variant={open ? "default" : "outline"}><a href={step.href(appId)} target="_blank" rel="noopener noreferrer">{step.action}<ExternalLink /></a></Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => toggle(index)}>Já fiz</Button>
                {step.needsApp && !appId ? <span className="text-xs text-muted-foreground">Cole o ID do app no passo 1 para abrir direto no seu app.</span> : null}
              </div> : null}
              {index === 0 ? <div className="mt-3 max-w-xs space-y-1">
                <Label htmlFor="wa-app-id" className="text-xs">ID do app (opcional)</Label>
                <Input id="wa-app-id" value={progress.appId} inputMode="numeric" placeholder="Ex.: 1234567890" autoComplete="off"
                  onChange={(event) => remember({ ...progress, appId: event.target.value.replace(/\D/g, "").slice(0, 30) })} />
              </div> : null}
            </div>
          </div>
        </li>
      })}
    </ol>
    <form onSubmit={(event) => void submit(event)} className="space-y-3 rounded-xl border p-4">
      <p className="text-sm font-medium">Cole os 4 dados e pronto</p>
      <p className="text-xs text-muted-foreground">A Kiara confere tudo com a Meta, liga o recebimento das mensagens e ativa o número sozinha.</p>
      {fields.map((field) => <div key={field.key} className="space-y-1">
        <Label htmlFor={`wa-${field.key}`}>{field.label}</Label>
        <Input id={`wa-${field.key}`} value={form[field.key]} placeholder={field.hint} autoComplete="off" spellCheck={false}
          type={field.secret ? "password" : "text"} inputMode={field.numeric ? "numeric" : undefined}
          onChange={(event) => setForm((current) => ({ ...current, [field.key]: event.target.value }))} />
      </div>)}
      <p className="text-xs text-muted-foreground">Os dados ficam criptografados e servem só para a Kiara ler e responder as conversas do seu número.</p>
      <Button type="submit" className="w-full" disabled={!ready || sending || disabled}>
        {sending ? <LoaderCircle className="animate-spin" /> : <ShieldCheck />}{sending ? "Conferindo com a Meta…" : "Conectar meu WhatsApp oficial"}</Button>
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
    </form>
  </div>
}

/** Official WhatsApp (Meta Cloud API): the client's own Meta app (default) or, when Kiara's app exists, Meta's signup window. */
export function WhatsAppOfficialPanel({ onConnected }: { onConnected?: () => void } = {}) {
  const [status, setStatus] = useState<OfficialStatus | null>(null)
  const [busy, setBusy] = useState<"" | "checking" | "connecting" | "disconnecting">("checking")
  const [error, setError] = useState("")
  const [confirmDisconnect, setConfirmDisconnect] = useState(false)
  const session = useRef<SessionInfo | null>(null)

  const refresh = useCallback(async () => {
    setBusy("checking"); setError("")
    try { setStatus(await officialRequest<OfficialStatus>("status")) }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível verificar.") }
    finally { setBusy("") }
  }, [])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial probe of an external system
    void refresh()
    // Meta's window reports the account and number the client picked through postMessage.
    function onMessage(event: MessageEvent) {
      if (!event.origin.endsWith("facebook.com")) return
      try {
        const data = typeof event.data === "string" ? JSON.parse(event.data) : event.data
        if (data?.type !== "WA_EMBEDDED_SIGNUP") return
        if (String(data.event).startsWith("FINISH") && data.data?.waba_id) {
          session.current = { waba_id: String(data.data.waba_id), phone_number_id: String(data.data.phone_number_id ?? "") }
        } else if (data.event === "CANCEL") {
          setError("Cadastro na Meta interrompido. Você pode continuar de onde parou clicando no botão de novo.")
        } else if (data.event === "ERROR") {
          setError(`A Meta informou um erro: ${String(data.data?.error_message ?? "tente novamente")}`)
        }
      } catch { /* other facebook.com messages are not JSON */ }
    }
    window.addEventListener("message", onMessage)
    return () => window.removeEventListener("message", onMessage)
  }, [refresh])

  async function connect() {
    if (!status?.platform_ready) return
    setBusy("connecting"); setError(""); session.current = null
    try {
      const FB = await loadFacebookSdk(status.app_id, status.graph_version)
      const code = await new Promise<string>((resolve, reject) => {
        FB.login((response) => {
          const value = response.authResponse?.code
          if (value) resolve(value)
          else reject(new Error("O cadastro na Meta não foi concluído."))
        }, { config_id: status.config_id, response_type: "code", override_default_response_type: true, extras: { setup: {} } })
      })
      // The account details arrive by postMessage around the same moment; the code lives only ~30 s.
      // (Filled by the message listener while we wait, hence the explicit re-read.)
      const picked = () => session.current as SessionInfo | null
      for (let wait = 0; !picked() && wait < 20; wait += 1) await new Promise((resolve) => setTimeout(resolve, 150))
      const account = picked()
      if (!account?.phone_number_id) throw new Error("Escolha ou cadastre um número de telefone na janela da Meta para usar a API oficial.")
      await officialRequest("connect", { code, waba_id: account.waba_id, phone_number_id: account.phone_number_id })
      await refresh()
      onConnected?.()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível conectar.")
    } finally { setBusy("") }
  }

  async function disconnect() {
    setBusy("disconnecting"); setError(""); setConfirmDisconnect(false)
    try { await officialRequest("disconnect"); await refresh() }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível desconectar.") }
    finally { setBusy("") }
  }

  const quality = qualityLabels[status?.quality_rating ?? ""]
  return <div className="space-y-4">
    {status?.connected ? <div className="space-y-4">
      <div className="flex items-start gap-3 rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-4" role="status">
        <BadgeCheck className="mt-0.5 size-5 shrink-0 text-emerald-400" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="font-medium">WhatsApp oficial conectado</p>
          <p className="text-sm text-muted-foreground">{status.verified_name || "Sua empresa"} · {status.display_phone_number || "número cadastrado"}</p>
          {quality ? <p className={cn("mt-1 text-xs", quality.tone)}>{quality.label} na Meta</p> : null}
        </div>
      </div>
      {status.registered === false ? <p className="flex items-start gap-2 text-sm text-amber-400"><CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />O número ainda não foi ativado para envio. Confira o número no WhatsApp Manager e reconecte.</p> : null}
      <div className="rounded-xl border p-4 text-sm">
        <p className="flex items-center gap-2 font-medium"><CreditCard className="size-4 text-primary" aria-hidden="true" />Forma de pagamento</p>
        <p className="mt-1 text-muted-foreground">As primeiras 1.000 respostas do mês são grátis. Para passar disso e para os modelos de reengajamento, mantenha um cartão na Meta: ela cobra direto de você.</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button asChild variant="outline" size="sm"><a href="https://business.facebook.com/billing_hub/payment_settings/" target="_blank" rel="noopener noreferrer">Pagamentos na Meta<ExternalLink /></a></Button>
          <Button asChild variant="outline" size="sm"><a href={status.manager_url} target="_blank" rel="noopener noreferrer">WhatsApp Manager<ExternalLink /></a></Button>
          <Button asChild variant="ghost" size="sm"><a href="/app/whatsapp/custos">Ver custos e economia</a></Button>
        </div>
      </div>
      {status.webhook_url && status.verify_token ? <details className="rounded-xl border p-4 text-sm">
        <summary className="cursor-pointer font-medium">Se as mensagens não chegarem na Kiara</summary>
        <p className="mt-2 text-muted-foreground">No seu app da Meta, abra WhatsApp → Configuração, clique em Editar no Webhook, cole os dois valores abaixo e ative o campo messages.</p>
        <div className="mt-3 space-y-3"><CopyField label="URL de retorno" value={status.webhook_url} /><CopyField label="Token de verificação" value={status.verify_token} /></div>
      </details> : null}
      {confirmDisconnect
        ? <div className="flex flex-wrap items-center gap-2 rounded-xl border border-destructive/30 p-3 text-sm"><span className="flex-1">Desconectar a API oficial da Kiara? Sua conta na Meta continua existindo.</span><Button type="button" size="sm" variant="destructive" onClick={() => void disconnect()}>Desconectar</Button><Button type="button" size="sm" variant="ghost" onClick={() => setConfirmDisconnect(false)}>Cancelar</Button></div>
        : <Button type="button" variant="ghost" size="sm" className="text-muted-foreground" onClick={() => setConfirmDisconnect(true)} disabled={Boolean(busy)}>{busy === "disconnecting" ? <LoaderCircle className="animate-spin" /> : <Unplug />}Desconectar</Button>}
    </div> : <div className="space-y-4">
      <ul className="space-y-2 text-sm text-muted-foreground">
        <li className="flex gap-2"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-emerald-400" aria-hidden="true" />API oficial da Meta, na sua própria conta: sem risco de bloqueio por automação.</li>
        <li className="flex gap-2"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-emerald-400" aria-hidden="true" />A Kiara recebe cada mensagem na hora, entende, responde, faz follow-up e organiza seus leads no CRM.</li>
        <li className="flex gap-2"><CreditCard className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />A Meta cobra direto de você, por mensagem. A Kiara trabalha para gastar o mínimo: responde dentro da janela grátis, junta mensagens e evita modelos pagos.</li>
        <li className="flex gap-2"><CircleAlert className="mt-0.5 size-4 shrink-0 text-amber-400" aria-hidden="true" />O número usado na API oficial sai do aplicativo do WhatsApp no celular. Use um número dedicado ao atendimento.</li>
      </ul>
      {status ? <ManualConnect onConnected={async () => { await refresh(); onConnected?.() }} disabled={Boolean(busy)} /> : null}
      {status?.platform_ready ? <details className="rounded-xl border p-4 text-sm">
        <summary className="cursor-pointer font-medium">Ou conecte pela janela da Meta</summary>
        <div className="mt-3 space-y-2"><Button type="button" size="lg" className="w-full bg-[#1877F2] text-white hover:bg-[#1877F2]/90" onClick={() => void connect()} disabled={Boolean(busy) || !status}>
          {busy === "connecting" ? <LoaderCircle className="animate-spin" /> : <svg viewBox="0 0 24 24" className="size-5 fill-current" aria-hidden="true"><path d="M24 12.07C24 5.4 18.63 0 12 0S0 5.4 0 12.07C0 18.1 4.39 23.1 10.13 24v-8.44H7.08v-3.49h3.04V9.41c0-3.02 1.8-4.7 4.54-4.7 1.31 0 2.68.24 2.68.24v2.97h-1.5c-1.5 0-1.96.93-1.96 1.89v2.26h3.33l-.53 3.49h-2.8V24C19.62 23.1 24 18.1 24 12.07" /></svg>}
          {busy === "connecting" ? "Conectando com a Meta…" : "Conectar com a Meta"}</Button>
          <p className="text-xs text-muted-foreground">A janela da Meta abre por cima desta página. Se ela não aparecer, permita pop-ups para este site.</p></div>
      </details> : null}
    </div>}
    {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
    {busy === "checking" && !status ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" aria-hidden="true" />Verificando…</p> : null}
    {status && !busy ? <Button type="button" variant="ghost" size="icon" className="size-8 text-muted-foreground" aria-label="Atualizar" onClick={() => void refresh()}><RefreshCw /></Button> : null}
  </div>
}
