"use client"

import { useCallback, useEffect, useState } from "react"
import { Check, Clock, Copy, ExternalLink, Layers, LoaderCircle, Megaphone, MessageCircleReply, PiggyBank, RefreshCw, Send, Sparkles } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { whatsappWebRequest, type MetaTemplate, type WhatsAppConfig } from "@/lib/whatsapp-web-client"
import { cn } from "@/lib/utils"

type Costs = {
  month: string; paid: number; free_service: number; free_entry_point: number; merged: number; window_followups: number; templates: number
  cost: number; saved: number; without_kiara: number; saved_percent: number; free_service_limit: number; free_service_left: number
  open_windows: number; closing_windows: number; rates: Record<string, number>
}
type Status = { connected: boolean; display_phone_number?: string; verified_name?: string }

async function official<T>(action: "status" | "costs" | "templates" | "template-suggested", body?: unknown): Promise<T> {
  const response = await fetch(`/api/whatsapp-official/${action}`, {
    method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(30_000),
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof payload?.error?.message === "string" ? payload.error.message : "Não foi possível falar com a Kiara.")
  return payload as T
}

// Per-message prices are fractions of a cent apart (R$ 0,035): 3 decimals below R$ 1, 2 for totals.
const money = (value: number) => value.toLocaleString("pt-BR", { style: "currency", currency: "BRL", minimumFractionDigits: 2, maximumFractionDigits: value > 0 && value < 1 ? 3 : 2 })
const categoryLabels: Record<string, string> = { marketing: "Marketing", utility: "Utilidade", authentication: "Autenticação" }

function Stat({ icon: Icon, label, value, hint }: { icon: typeof PiggyBank; label: string; value: string; hint: string }) {
  return <div className="rounded-xl border p-4">
    <p className="flex items-center gap-2 text-xs text-muted-foreground"><Icon className="size-3.5" aria-hidden="true" />{label}</p>
    <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
    <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>
  </div>
}

/** What the official WhatsApp cost this month, what Kiara avoided, and the settings that keep it low. */
export function WhatsAppCostsPanel() {
  const [status, setStatus] = useState<Status | null>(null)
  const [costs, setCosts] = useState<Costs | null>(null)
  const [config, setConfig] = useState<WhatsAppConfig | null>(null)
  const [templates, setTemplates] = useState<MetaTemplate[] | null>(null)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [busy, setBusy] = useState("")
  const [linkText, setLinkText] = useState("Olá! Vim pelo site e quero saber mais.")
  const [copied, setCopied] = useState(false)

  const load = useCallback(async () => {
    setError("")
    try {
      const current = await official<Status>("status")
      setStatus(current)
      if (!current.connected) return
      const [month, saved] = await Promise.all([official<Costs>("costs"), whatsappWebRequest<WhatsAppConfig>("config")])
      setCosts(month); setConfig(saved)
      official<{ items: MetaTemplate[] }>("templates").then((value) => setTemplates(value.items)).catch(() => setTemplates([]))
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível carregar.") }
  }, [])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load from the API
    void load()
  }, [load])

  async function save(values: Partial<WhatsAppConfig>, message: string) {
    if (!config) return
    setBusy("save"); setError(""); setNotice("")
    try {
      setConfig(await whatsappWebRequest<WhatsAppConfig>("config", { method: "PUT", body: JSON.stringify({ ...config, ...values }) }))
      setNotice(message)
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível salvar.") }
    finally { setBusy("") }
  }

  async function suggest(kind: "retomada" | "lembrete") {
    setBusy(kind); setError(""); setNotice("")
    try {
      const result = await official<{ name: string }>("template-suggested", { kind })
      setNotice(`Modelo "${result.name}" enviado para a aprovação da Meta. Costuma levar alguns minutos; depois ele aparece na lista abaixo.`)
    } catch (reason) { setError(reason instanceof Error ? reason.message : "A Meta não aceitou o modelo.") }
    finally { setBusy("") }
  }

  if (!status) return error ? <p role="alert" className="text-sm text-destructive">{error}</p>
    : <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" aria-hidden="true" />Carregando…</p>
  if (!status.connected) return <div className="rounded-xl border p-6 text-center">
    <PiggyBank className="mx-auto size-8 text-primary" aria-hidden="true" />
    <p className="mt-3 font-medium">Conecte o WhatsApp oficial para ver os custos</p>
    <p className="mt-1 text-sm text-muted-foreground">Depois de conectar, a Kiara mostra aqui quanto a Meta cobrou, quanto ficou grátis e quanto você economizou.</p>
  </div>

  const phone = (status.display_phone_number ?? "").replace(/\D/g, "")
  const link = phone ? `https://wa.me/${phone}?text=${encodeURIComponent(linkText.trim())}` : ""
  const used = costs ? costs.free_service_limit - costs.free_service_left : 0
  const usedShare = costs ? Math.min(100, (used / costs.free_service_limit) * 100) : 0
  const chosen = config?.reengage_template ?? null
  const marketing = costs?.rates.marketing ?? 0.32
  const service = costs?.rates.service ?? 0.035

  return <div className="space-y-6">
    {costs ? <section className="space-y-3" aria-labelledby="costs-month">
      <div className="flex items-center justify-between gap-2">
        <h2 id="costs-month" className="text-lg font-semibold">Este mês</h2>
        <Button type="button" size="icon" variant="ghost" className="size-8" aria-label="Atualizar" onClick={() => void load()}><RefreshCw /></Button>
      </div>
      <div className="rounded-2xl border border-emerald-500/25 bg-emerald-500/5 p-5">
        <p className="text-sm text-muted-foreground">A Kiara economizou</p>
        <p className="mt-1 text-4xl font-semibold tabular-nums text-emerald-400">{costs.saved_percent}%</p>
        <p className="mt-1 text-sm text-muted-foreground">Você pagou cerca de <strong className="text-foreground">{money(costs.cost)}</strong> à Meta. Sem as economias, seriam cerca de {money(costs.without_kiara)}.</p>
      </div>
      <div className="rounded-xl border p-4">
        <div className="flex items-baseline justify-between gap-2 text-sm">
          <p className="font-medium">Respostas grátis do mês</p>
          <p className="tabular-nums text-muted-foreground">{used.toLocaleString("pt-BR")} de {costs.free_service_limit.toLocaleString("pt-BR")}</p>
        </div>
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-muted" role="meter" aria-valuemin={0} aria-valuemax={costs.free_service_limit} aria-valuenow={used} aria-label="Respostas grátis usadas">
          <div className={cn("h-full rounded-full", usedShare > 90 ? "bg-amber-400" : "bg-primary")} style={{ width: `${usedShare}%` }} />
        </div>
        <p className="mt-2 text-xs text-muted-foreground">A Meta dá 1.000 respostas grátis por mês a cada número. Depois disso, cada resposta custa cerca de {money(service)}.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Stat icon={MessageCircleReply} label="Respostas na janela grátis" value={costs.free_service.toLocaleString("pt-BR")} hint="Sem custo, dentro das 1.000 do mês" />
        <Stat icon={Layers} label="Mensagens agrupadas" value={costs.merged.toLocaleString("pt-BR")} hint="Bolhas que viraram uma só mensagem" />
        <Stat icon={Clock} label="Follow-ups antes de fechar a janela" value={costs.window_followups.toLocaleString("pt-BR")} hint={`Cada um evitou um modelo pago (~${money(marketing)})`} />
        <Stat icon={Megaphone} label="Conversas vindas de anúncio" value={costs.free_entry_point.toLocaleString("pt-BR")} hint="Mensagens grátis pela janela de anúncio" />
        <Stat icon={Send} label="Modelos enviados" value={costs.templates.toLocaleString("pt-BR")} hint="Reengajamento fora da janela (cobrado)" />
        <Stat icon={PiggyBank} label="Mensagens cobradas" value={costs.paid.toLocaleString("pt-BR")} hint={`${costs.open_windows} conversas com janela aberta agora`} />
      </div>
      <p className="text-xs text-muted-foreground">Valores de referência da tabela da Meta para o Brasil (marketing ~{money(marketing)}, demais ~{money(service)} por mensagem). A fatura oficial é sempre a da Meta.</p>
    </section> : null}

    <section className="space-y-3 rounded-2xl border p-5" aria-labelledby="costs-rules">
      <h2 id="costs-rules" className="flex items-center gap-2 font-semibold"><Sparkles className="size-4 text-primary" aria-hidden="true" />Como a Kiara economiza para você</h2>
      <ul className="space-y-2 text-sm text-muted-foreground">
        <li><strong className="text-foreground">Responde dentro da janela de 24 h.</strong> Enquanto o cliente escreveu há menos de 24 horas, a resposta é uma mensagem comum, a mais barata (e grátis até 1.000 por mês).</li>
        <li><strong className="text-foreground">Junta as mensagens.</strong> Saudação, pergunta e opções vão numa mensagem só: a Meta cobra por mensagem.</li>
        <li><strong className="text-foreground">Faz o follow-up antes de a janela fechar.</strong> Em vez de esperar e pagar um modelo de marketing (cerca de 9 vezes mais caro), a Kiara retoma a conversa algumas horas antes das 24 h.</li>
        <li><strong className="text-foreground">Usa modelo pago só uma vez.</strong> Fora da janela, no máximo um modelo de reengajamento por silêncio, e só se você escolher um abaixo.</li>
      </ul>
      {config ? <label className="flex items-start gap-3 rounded-xl border p-3 text-sm">
        <input type="checkbox" className="mt-1 size-4 accent-[var(--primary)]" checked={config.window_followups ?? true} disabled={busy === "save"}
          onChange={(event) => void save({ window_followups: event.target.checked }, event.target.checked ? "Follow-up na janela grátis ligado." : "Follow-up na janela grátis desligado.")} />
        <span><span className="font-medium">Follow-up antes de a janela grátis fechar</span><span className="block text-muted-foreground">Vale quando o follow-up está ligado em Automação.</span></span>
      </label> : null}
    </section>

    <section className="space-y-3 rounded-2xl border p-5" aria-labelledby="costs-template">
      <h2 id="costs-template" className="font-semibold">Modelo para retomar conversas</h2>
      <p className="text-sm text-muted-foreground">Passadas 24 horas sem resposta do cliente, a Meta só aceita mensagens com um modelo aprovado. Escolha um para a Kiara usar no máximo uma vez por conversa parada. Modelos de <strong>utilidade</strong> custam bem menos que os de <strong>marketing</strong>, mas a Meta só aprova como utilidade o que for continuação de um atendimento.</p>
      {templates === null ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" aria-hidden="true" />Buscando seus modelos na Meta…</p>
        : templates.length ? <div className="space-y-2" role="radiogroup" aria-label="Modelo de reengajamento">
          <button type="button" role="radio" aria-checked={!chosen} onClick={() => void save({ reengage_template: null }, "Sem modelo: a Kiara não escreve depois que a janela fecha.")}
            className={cn("w-full rounded-xl border p-3 text-left text-sm", !chosen && "border-primary bg-primary/5")}>
            <span className="font-medium">Nenhum</span><span className="block text-muted-foreground">Depois de 24 h a Kiara espera o cliente voltar. Custo zero.</span>
          </button>
          {templates.map((item) => {
            const active = chosen?.name === item.name && chosen.language === item.language
            return <button key={`${item.name}-${item.language}`} type="button" role="radio" aria-checked={active}
              onClick={() => void save({ reengage_template: item }, `A Kiara vai usar o modelo "${item.name}" para retomar conversas.`)}
              className={cn("w-full rounded-xl border p-3 text-left text-sm", active && "border-primary bg-primary/5")}>
              <span className="flex flex-wrap items-center gap-2"><span className="font-medium">{item.name}</span>
                <span className="rounded-full border px-2 text-xs text-muted-foreground">{categoryLabels[item.category] ?? item.category} · ~{money(item.category === "marketing" ? marketing : service)}</span></span>
              <span className="mt-1 block text-muted-foreground">{item.body.replace("{{1}}", "Ana")}</span>
            </button>
          })}
        </div> : <p className="text-sm text-muted-foreground">Nenhum modelo aprovado com texto simples ainda.</p>}
      <div className="flex flex-wrap gap-2 border-t pt-3">
        <Button type="button" size="sm" variant="outline" disabled={Boolean(busy)} onClick={() => void suggest("lembrete")}>{busy === "lembrete" ? <LoaderCircle className="animate-spin" /> : null}Criar modelo de utilidade</Button>
        <Button type="button" size="sm" variant="outline" disabled={Boolean(busy)} onClick={() => void suggest("retomada")}>{busy === "retomada" ? <LoaderCircle className="animate-spin" /> : null}Criar modelo de marketing</Button>
        <Button asChild size="sm" variant="ghost"><a href="https://business.facebook.com/wa/manage/message-templates/" target="_blank" rel="noopener noreferrer">Modelos na Meta<ExternalLink /></a></Button>
      </div>
    </section>

    <section className="space-y-3 rounded-2xl border p-5" aria-labelledby="costs-link">
      <h2 id="costs-link" className="font-semibold">Faça o cliente começar a conversa</h2>
      <p className="text-sm text-muted-foreground">Quando é o cliente quem escreve primeiro, a janela grátis abre sem você pagar nenhum modelo. Use este link no site, no Instagram, no cartão de visita e nos anúncios.</p>
      <div className="space-y-1">
        <Label htmlFor="wa-link-text">Mensagem que já vem escrita</Label>
        <Input id="wa-link-text" value={linkText} maxLength={200} onChange={(event) => setLinkText(event.target.value)} />
      </div>
      {link ? <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 truncate rounded-md border bg-muted/40 px-2 py-1.5 text-xs">{link}</code>
        <Button type="button" size="sm" variant="outline" onClick={() => { void navigator.clipboard.writeText(link).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) }) }}>{copied ? <Check /> : <Copy />}{copied ? "Copiado" : "Copiar"}</Button>
      </div> : null}
      <p className="text-xs text-muted-foreground">Anúncios do Facebook e do Instagram com o botão &quot;Enviar mensagem no WhatsApp&quot; são ainda melhores: a Meta não cobra nenhuma mensagem dessa conversa por um período extra, nem os modelos.</p>
    </section>

    {notice ? <p role="status" className="text-sm text-emerald-400">{notice}</p> : null}
    {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
  </div>
}
