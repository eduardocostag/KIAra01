"use client"

import Link from "next/link"
import { useCallback, useEffect, useState } from "react"
import { Ban, Check, CheckCheck, ChevronDown, Eye, LoaderCircle, MessageCircleReply, Play, Send, TriangleAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import type { MetaTemplate } from "@/lib/whatsapp-web-client"
import { cn } from "@/lib/utils"

/** KIARA WhatsApp → Campanhas: an approved Meta template to a group of contacts (by funnel stage), with a report. */
export type Broadcast = {
  id: string; name: string; status: "sending" | "paused" | "done" | "cancelled"; reason: string; created_at: string | null
  template: { name: string; body: string; category: string }; stages: string[]
  total: number; sent: number; delivered: number; read: number; replied: number; failed: number; pending: number; cost: number
  recipients?: { name: string; phone_end: string; status: string; error: string; replied: boolean }[]
}
type Preview = { count: number; over_limit: boolean; limit: number; sample: string[]; cost: number; cooldown_days: number }

const STAGES = [["new", "Novos"], ["contacted", "Em contato"], ["qualified", "Qualificados"], ["opportunity", "Oportunidades"], ["won", "Clientes"], ["lost", "Perdidos"]] as const
const STATUS: Record<Broadcast["status"], { label: string; className: string }> = {
  sending: { label: "Enviando", className: "border-sky-400/30 bg-sky-400/10 text-sky-300" },
  paused: { label: "Pausada", className: "border-amber-400/30 bg-amber-400/10 text-amber-300" },
  done: { label: "Enviada", className: "border-emerald-400/30 bg-emerald-400/10 text-emerald-300" },
  cancelled: { label: "Cancelada", className: "border-border bg-muted/40 text-muted-foreground" },
}
const PERSON: Record<string, string> = {
  pending: "Na fila", sending: "Enviando", sent: "Enviada", delivered: "Entregue", read: "Lida", failed: "Falhou", skipped: "Não enviada",
}
const money = (value: number) => value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" })
const fill = (body: string, name: string) => body.replace(/\{\{\s*1\s*\}\}/g, name)

async function request<T>(path: string, init?: { method?: string; body?: unknown; timeout?: number }): Promise<T> {
  const response = await fetch(path, {
    method: init?.method ?? "GET", cache: "no-store", headers: { "Content-Type": "application/json" },
    body: init?.body === undefined ? undefined : JSON.stringify(init.body), signal: AbortSignal.timeout(init?.timeout ?? 20_000),
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof payload?.error?.message === "string" ? payload.error.message : "Não foi possível falar com a Kiara.")
  return payload as T
}

function Number_({ icon: Icon, label, value, total }: { icon: typeof Send; label: string; value: number; total: number }) {
  return <div className="rounded-xl border px-3 py-2">
    <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Icon className="size-3.5" aria-hidden="true" />{label}</p>
    <p className="mt-0.5 text-lg font-semibold tabular-nums">{value}{total > 0 && value > 0 ? <span className="ml-1 text-xs font-normal text-muted-foreground">{Math.round(100 * value / total)}%</span> : null}</p>
  </div>
}

export function BroadcastCard({ item, busy, onAction, onOpen, open }: {
  item: Broadcast; busy: boolean; open: boolean; onAction: (action: "cancel" | "resume") => void; onOpen: () => void
}) {
  const status = STATUS[item.status]
  const base = item.sent || item.total
  return <article className="rounded-2xl border bg-card/60 p-4">
    <div className="flex flex-wrap items-start gap-3">
      <div className="min-w-0 flex-1">
        <p className="font-medium">{item.name}</p>
        <p className="text-xs text-muted-foreground">
          {item.created_at ? new Date(item.created_at).toLocaleDateString("pt-BR", { day: "2-digit", month: "short" }) : ""} · {item.stages.join(", ")} · {item.total} pessoas{item.cost > 0 ? ` · ${money(item.cost)} na Meta` : ""}
        </p>
      </div>
      <span className={cn("rounded-full border px-2.5 py-0.5 text-xs", status.className)}>
        {item.status === "sending" ? <LoaderCircle className="mr-1 inline size-3 animate-spin" aria-hidden="true" /> : null}{status.label}
        {item.status === "sending" && item.pending ? ` · faltam ${item.pending}` : ""}
      </span>
    </div>
    {item.reason ? <p className="mt-3 flex gap-2 rounded-lg border border-amber-400/25 bg-amber-400/5 p-2.5 text-xs text-amber-200"><TriangleAlert className="size-4 shrink-0" aria-hidden="true" />{item.reason}</p> : null}
    <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
      <Number_ icon={Send} label="Enviadas" value={item.sent} total={item.total} />
      <Number_ icon={CheckCheck} label="Entregues" value={item.delivered} total={base} />
      <Number_ icon={Eye} label="Lidas" value={item.read} total={base} />
      <Number_ icon={MessageCircleReply} label="Responderam" value={item.replied} total={base} />
    </div>
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <Button size="sm" variant="ghost" onClick={onOpen}><ChevronDown className={cn("transition-transform", open && "rotate-180")} />Quem recebeu</Button>
      {item.failed ? <span className="text-xs text-muted-foreground">{item.failed} não chegaram</span> : null}
      <span className="flex-1" />
      {item.status === "paused" ? <Button size="sm" variant="outline" disabled={busy} onClick={() => onAction("resume")}><Play />Continuar</Button> : null}
      {item.status === "sending" || item.status === "paused" ? <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAction("cancel")}><Ban />Cancelar</Button> : null}
    </div>
    {open ? item.recipients ? <ul className="mt-3 max-h-80 divide-y overflow-y-auto rounded-xl border text-sm">
      {item.recipients.map((person, index) => <li key={`${person.phone_end}-${index}`} className="flex items-center gap-2 px-3 py-2">
        <span className="min-w-0 flex-1 truncate">{person.name} <span className="text-xs text-muted-foreground">··{person.phone_end}</span></span>
        {person.replied ? <span className="text-xs text-emerald-300">Respondeu</span> : null}
        <span className={cn("text-xs", person.status === "failed" ? "text-destructive" : "text-muted-foreground")} title={person.error || undefined}>{PERSON[person.status] ?? person.status}</span>
      </li>)}
    </ul> : <LoaderCircle className="mt-3 size-4 animate-spin text-muted-foreground" /> : null}
  </article>
}

export function WhatsAppBroadcasts() {
  const [items, setItems] = useState<Broadcast[] | null>(null)
  const [templates, setTemplates] = useState<MetaTemplate[] | null>(null)
  const [error, setError] = useState("")
  const [name, setName] = useState("")
  const [template, setTemplate] = useState("")
  const [stages, setStages] = useState<string[]>(["new", "contacted", "qualified", "opportunity"])
  const [preview, setPreview] = useState<Preview | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState("")
  const [open, setOpen] = useState<string | null>(null)

  const load = useCallback(() => request<{ items: Broadcast[] }>("/api/whatsapp-web/broadcasts")
    .then((value) => setItems((current) => value.items.map((item) => ({ ...item, recipients: current?.find((old) => old.id === item.id)?.recipients })))),
  [])

  useEffect(() => {
    let alive = true
    request<{ items: Broadcast[] }>("/api/whatsapp-web/broadcasts").then((value) => { if (alive) setItems(value.items) }, (reason: Error) => { if (alive) setError(reason.message) })
    request<{ items: MetaTemplate[] }>("/api/whatsapp-official/templates", { method: "POST", timeout: 30_000 })
      .then((value) => { if (alive) { setTemplates(value.items); setTemplate((current) => current || (value.items[0] ? `${value.items[0].name}|${value.items[0].language}` : "")) } },
        () => { if (alive) setTemplates([]) })
    return () => { alive = false }
  }, [])

  const sending = items?.some((item) => item.status === "sending")
  useEffect(() => {
    if (!sending) return
    const timer = setInterval(() => { void load().catch(() => undefined) }, 6000)
    return () => clearInterval(timer)
  }, [sending, load])

  const chosen = templates?.find((item) => `${item.name}|${item.language}` === template)
  const category = ["utility", "authentication"].includes(chosen?.category ?? "") ? chosen?.category : "marketing"

  useEffect(() => {
    let alive = true
    const timer = setTimeout(() => {
      if (!stages.length) { setPreview(null); return }
      request<Preview>("/api/whatsapp-web/broadcasts/preview", { method: "POST", body: { stages, category } })
        .then((value) => { if (alive) setPreview(value) }, () => { if (alive) setPreview(null) })
    }, 250)
    return () => { alive = false; clearTimeout(timer) }
  }, [stages, category])

  async function send() {
    if (!chosen || !preview?.count) return
    setBusy("send"); setError("")
    try {
      const created = await request<Broadcast>("/api/whatsapp-web/broadcasts", {
        method: "POST", timeout: 60_000,
        body: { name: name.trim() || "Campanha", template: { name: chosen.name, language: chosen.language }, audience: { stages } },
      })
      setItems((current) => [created, ...(current ?? []).filter((item) => item.id !== created.id)])
      setName(""); setConfirming(false)
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível enviar.") }
    finally { setBusy("") }
  }

  async function act(id: string, action: "cancel" | "resume") {
    setBusy(id); setError("")
    try {
      const updated = await request<Broadcast>(`/api/whatsapp-web/broadcasts/${id}/${action}`, { method: "POST" })
      setItems((current) => (current ?? []).map((item) => item.id === id ? updated : item))
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível alterar.") }
    finally { setBusy("") }
  }

  async function toggle(id: string) {
    if (open === id) { setOpen(null); return }
    setOpen(id)
    try {
      const detail = await request<Broadcast>(`/api/whatsapp-web/broadcasts/${id}`)
      setItems((current) => (current ?? []).map((item) => item.id === id ? detail : item))
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível carregar.") }
  }

  return <div className="space-y-5">
    <section className="space-y-4 rounded-2xl border bg-card/60 p-4">
      <div>
        <h2 className="font-semibold">Nova campanha</h2>
        <p className="text-sm text-muted-foreground">Uma mensagem aprovada pela Meta para quem já conversou com você. Quem responder cai na conversa, onde a Kiara atende.</p>
      </div>
      {templates === null ? <LoaderCircle className="size-4 animate-spin text-muted-foreground" /> : !templates.length ? <p className="rounded-lg border p-3 text-sm text-muted-foreground">
        Você ainda não tem um modelo de mensagem aprovado pela Meta (ou o WhatsApp oficial não está conectado). Crie um em <Link className="underline" href="/app/whatsapp/custos">Custos da Meta</Link>; a aprovação costuma levar minutos.
      </p> : <>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5"><Label htmlFor="bc-name">Nome</Label><Input id="bc-name" value={name} maxLength={80} onChange={(event) => setName(event.target.value)} /></div>
          <div className="space-y-1.5"><Label htmlFor="bc-template">Mensagem</Label>
            <select id="bc-template" value={template} onChange={(event) => setTemplate(event.target.value)} className="h-9 w-full rounded-md border bg-transparent px-3 text-sm">
              {templates.map((item) => <option key={`${item.name}|${item.language}`} value={`${item.name}|${item.language}`}>{item.name}</option>)}
            </select>
          </div>
        </div>
        {chosen ? <p className="whitespace-pre-wrap rounded-xl bg-emerald-950/40 p-3 text-sm">{fill(chosen.body, preview?.sample[0] ?? "Ana")}</p> : null}
        <div className="space-y-1.5">
          <Label>Para quem</Label>
          <div className="flex flex-wrap gap-2">
            {STAGES.map(([key, label]) => <button key={key} type="button" aria-pressed={stages.includes(key)}
              onClick={() => { setConfirming(false); setStages((current) => current.includes(key) ? current.filter((item) => item !== key) : [...current, key]) }}
              className={cn("rounded-full border px-3 py-1 text-sm", stages.includes(key) ? "border-primary bg-primary/15" : "text-muted-foreground hover:bg-muted/40")}>
              {stages.includes(key) ? <Check className="mr-1 inline size-3.5" aria-hidden="true" /> : null}{label}
            </button>)}
          </div>
          <p className="text-xs text-muted-foreground">
            {preview ? <>{preview.count} {preview.count === 1 ? "pessoa" : "pessoas"}{preview.over_limit ? ` (máximo ${preview.limit} por campanha)` : ""} · cerca de {money(preview.cost)} cobrados pela Meta</> : "Escolha pelo menos uma etapa."}
            {" "}Não entra quem pediu para não receber nem quem recebeu outra campanha nos últimos {preview?.cooldown_days ?? 7} dias.
          </p>
        </div>
        {confirming ? <div className="flex flex-wrap items-center gap-2 rounded-xl border border-primary/40 p-3">
          <p className="flex-1 text-sm">Enviar para {preview?.count ?? 0} pessoas agora?</p>
          <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>Voltar</Button>
          <Button size="sm" disabled={busy === "send"} onClick={() => void send()}>{busy === "send" ? <LoaderCircle className="animate-spin" /> : <Send />}Confirmar envio</Button>
        </div> : <Button disabled={!chosen || !preview?.count} onClick={() => setConfirming(true)}><Send />Enviar para {preview?.count ?? 0} pessoas</Button>}
      </>}
    </section>

    {error ? <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}

    {items === null ? <div className="h-32 animate-pulse rounded-2xl border bg-muted/20" /> : items.length ? <div className="space-y-3">
      {items.map((item) => <BroadcastCard key={item.id} item={item} busy={busy === item.id} open={open === item.id}
        onAction={(action) => void act(item.id, action)} onOpen={() => void toggle(item.id)} />)}
    </div> : <p className="text-center text-sm text-muted-foreground">Nenhuma campanha enviada ainda.</p>}
  </div>
}
