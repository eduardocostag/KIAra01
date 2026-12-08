"use client"

import { useEffect, useMemo, useState } from "react"
import Link from "next/link"
import { ArrowRight, AtSign, Check, Clock3, Copy, Flame, Loader2, MapPin, MessageCircle, Phone, RotateCcw, SkipForward, Sparkles, Star } from "lucide-react"
import { Button } from "@/components/ui/button"
import { growth, whatsappLink } from "@/lib/api/growth"
import { addressCity, leadDisplayName, requestPipeline, type PipelineEntry } from "@/lib/api/pipeline"
import { salesRequest, type SalesProfile } from "@/lib/api/sales"
import { createClient } from "@/lib/supabase/browser"
import { cn } from "@/lib/utils"

type Kind = "first_contact" | "follow_up" | "reactivation"
type Item = { entry: PipelineEntry; kind: Kind; reason: string; order: number }
const KIND_LABEL: Record<Kind, string> = { first_contact: "Primeiro contato", follow_up: "Acompanhamento", reactivation: "Negociação parada" }
const ADJUSTMENTS = ["Mais curta", "Mais formal", "Mais descontraída", "Mencione um benefício concreto"]
const DAY = 86_400_000

/** Today's work, in order: follow-ups that are due, stalled negotiations, then new leads (best first). */
/** Direct message screen of a public Instagram profile (the person pastes and sends). */
export function instagramDirect(username?: string | null): string | null {
  const handle = String(username || "").replace(/^@/, "").trim()
  return /^[A-Za-z0-9_.]{1,30}$/.test(handle) ? `https://ig.me/m/${handle}` : null
}

export function buildQueue(entries: PipelineEntry[], now: number): Item[] {
  const items: Item[] = []
  for (const entry of entries) {
    const sent = (entry.activities ?? []).filter((activity) => activity.status === "sent")
    const replied = (entry.activities ?? []).some((activity) => activity.status === "replied")
    const due = entry.next_action_at ? new Date(entry.next_action_at).getTime() : 0
    const idle = Math.floor((now - new Date(entry.updated_at).getTime()) / DAY)
    if (entry.stage === "new" && !sent.length) items.push({ entry, kind: "first_contact", reason: "Ainda não recebeu nenhuma mensagem", order: 2_000 - (entry.consumer.fit?.score ?? 0) })
    else if (entry.stage === "contacted" && !replied && sent.length && sent.length < 4 && due && due <= now + DAY / 2)
      items.push({ entry, kind: "follow_up", reason: `Sem resposta desde a ${sent.length}ª mensagem`, order: due / DAY - 1_000_000 })
    else if ((entry.stage === "qualified" || entry.stage === "opportunity") && idle >= 7)
      items.push({ entry, kind: "reactivation", reason: `Sem novidade há ${idle} dias`, order: -idle })
  }
  return items.sort((a, b) => a.order - b.order)
}

export function TodayQueue({ entries }: { entries: PipelineEntry[] }) {
  const [now] = useState(() => Date.now())
  const queue = useMemo(() => buildQueue(entries, now), [entries, now])
  const [done, setDone] = useState<Set<string>>(new Set())
  const [index, setIndex] = useState(0)
  const [profile, setProfile] = useState<SalesProfile | null>(null)
  const [message, setMessage] = useState("")
  // What Kiara wrote: when the person changes it before sending, the change teaches Kiara their style.
  const [aiDraft, setAiDraft] = useState("")
  const [writing, setWriting] = useState(false)
  const [opened, setOpened] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const pending = queue.filter((item) => !done.has(item.entry.id))
  // Phones the salesperson found are not on WhatsApp (saved on the lead; kept here so the card changes at once).
  const [withoutWhatsapp, setWithoutWhatsapp] = useState<Set<string>>(new Set())
  const [markingNoWhatsapp, setMarkingNoWhatsapp] = useState(false)
  const whatsappFor = (entry: PipelineEntry, text: string) =>
    entry.consumer.no_whatsapp || withoutWhatsapp.has(entry.id) ? null : whatsappLink(text, entry.consumer.whatsapp_url, entry.consumer.phone)
  const current = pending[Math.min(index, Math.max(0, pending.length - 1))]

  const [accountName, setAccountName] = useState("")
  const [senderDraft, setSenderDraft] = useState("")
  const [savingSender, setSavingSender] = useState(false)
  const sender = (profile?.sender_name || profile?.business_name || accountName).trim()

  useEffect(() => { salesRequest<SalesProfile>("/api/sales/profile").then(setProfile).catch(() => undefined) }, [])
  useEffect(() => {
    // The messages are signed by the salesperson: without a name in the sales profile, the account's own name is used.
    void createClient().auth.getUser().then(({ data }) => {
      const meta = data.user?.user_metadata ?? {}
      setAccountName(String(meta.first_name || meta.full_name || meta.name || "").trim())
    }).catch(() => undefined)
  }, [])
  useEffect(() => {
    if (!current) return
    const consumer = current.entry.consumer
    const template = profile?.templates[current.kind === "first_contact" ? (consumer.website_status === "not_listed" ? "no_website" : "first_contact") : current.kind === "follow_up" ? "follow_up" : "reactivation"]
      || profile?.templates.first_contact || "Olá, {nome}! Tudo bem? Aqui é {remetente}. Posso te mostrar uma ideia rápida para {nicho}?"
    const values: Record<string, string> = { remetente: sender, nome: leadDisplayName(consumer),
      nicho: consumer.research_query || "o seu negócio", cidade: addressCity(consumer.address) || "sua região", oferta: profile?.offer || "" }
    // Never a message with a blank or "[seu nome]" signature: until a name exists the field below asks for it.
    const text = sender || !template.includes("{remetente}") ? template.replace(/\{(remetente|nome|nicho|cidade|oferta)\}/g, (_, key: string) => values[key]) : ""
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setMessage(text); setAiDraft(""); setOpened(false); setError("")
  }, [current, profile, sender])

  async function saveSender() {
    const name = senderDraft.trim()
    if (!name || !profile) return
    setSavingSender(true); setError("")
    try {
      const keys = ["business_name", "offer", "tone", "follow_up_hours", "contact_start", "contact_end", "templates", "average_deal_cents", "segment", "owner_whatsapp", "daily_summary", "daily_summary_hour", "answer_anytime"] as const
      const body: Record<string, unknown> = { sender_name: name }
      for (const key of keys) if ((profile as Record<string, unknown>)[key] !== undefined) body[key] = (profile as Record<string, unknown>)[key]
      setProfile(await salesRequest<SalesProfile>("/api/sales/profile", { method: "PUT", body: JSON.stringify(body) }))
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível salvar o nome.") }
    finally { setSavingSender(false) }
  }

  async function write(note = "") {
    if (!current) return
    setWriting(true); setError("")
    try {
      const reply = await growth<{ message: string }>("sales/draft", { method: "POST", body: JSON.stringify({ pipeline_entry_id: current.entry.id, kind: current.kind, note }) })
      setMessage(reply.message); setAiDraft(reply.message)
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível escrever agora.") }
    finally { setWriting(false) }
  }

  async function record(status: "opened" | "sent") {
    if (!current) return
    const channel = whatsappFor(current.entry, message) ? "whatsapp"
      : instagramDirect(current.entry.consumer.instagram_username) ? "instagram" : "phone"
    await salesRequest("/api/sales/activities", { method: "POST", body: JSON.stringify({ pipeline_entry_id: current.entry.id, channel, status, body: message, follow_up_hours: status === "sent" ? profile?.follow_up_hours ?? 48 : null, ...(status === "sent" && aiDraft ? { drafted: aiDraft } : {}) }) })
  }

  async function markNoWhatsapp() {
    if (!current) return
    setMarkingNoWhatsapp(true); setError("")
    try {
      await requestPipeline(`/api/pipeline/${encodeURIComponent(current.entry.id)}`, {
        method: "PATCH", body: JSON.stringify({ no_whatsapp: true }),
        headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
      })
      setWithoutWhatsapp((value) => new Set(value).add(current.entry.id)); setOpened(false)
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível salvar agora.") }
    finally { setMarkingNoWhatsapp(false) }
  }

  async function markSent() {
    if (!current) return
    setSaving(true); setError("")
    try { await record("sent"); setDone((value) => new Set(value).add(current.entry.id)) }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível registrar.") }
    finally { setSaving(false) }
  }

  if (!queue.length) return <div className="kiara-soft-panel rounded-2xl border p-10 text-center">
    <Check className="mx-auto mb-3 size-8 text-emerald-400" aria-hidden="true" />
    <p className="text-lg font-medium">Nada pendente por hoje</p>
    <p className="mt-1 text-sm text-muted-foreground">Os acompanhamentos aparecem aqui no dia certo. Que tal buscar novos leads?</p>
    <Button asChild className="mt-5"><Link href="/app/hunter">Buscar leads<ArrowRight /></Link></Button>
  </div>
  if (!current) return <div className="kiara-soft-panel rounded-2xl border p-10 text-center">
    <Sparkles className="mx-auto mb-3 size-8 text-primary" aria-hidden="true" />
    <p className="text-lg font-medium">Fila concluída! {done.size} {done.size === 1 ? "mensagem enviada" : "mensagens enviadas"} hoje.</p>
    <p className="mt-1 text-sm text-muted-foreground">A Kiara lembra você dos acompanhamentos nos próximos dias.</p>
  </div>

  const consumer = current.entry.consumer
  const link = whatsappFor(current.entry, message)
  const direct = instagramDirect(consumer.instagram_username)
  const call = !link && !direct && consumer.phone ? `tel:${consumer.phone.replace(/[^\d+]/g, "")}` : null
  // Only a plain phone can turn out not to be on WhatsApp; a link the business published is its own WhatsApp.
  const guessedWhatsapp = Boolean(link && !consumer.whatsapp_url)

  return <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[280px_minmax(0,1fr)] lg:gap-6">
    <aside aria-label="Fila de hoje" className="kiara-soft-panel -mx-1 h-fit rounded-2xl border p-2 lg:sticky lg:top-4 lg:mx-0 lg:p-3">
      <p className="px-2 pb-2 text-sm font-medium">{pending.length} pendente{pending.length === 1 ? "" : "s"} · {done.size} feito{done.size === 1 ? "" : "s"}</p>
      <ol className="flex snap-x gap-1.5 overflow-x-auto pb-1 [scrollbar-width:none] lg:block lg:max-h-[calc(100dvh-14rem)] lg:space-y-1 lg:overflow-y-auto lg:overscroll-contain lg:pb-6 lg:pr-1 lg:[scrollbar-width:thin] lg:[mask-image:linear-gradient(to_bottom,#000_calc(100%-2.5rem),transparent)]">{pending.map((item, position) => <li key={item.entry.id} className="w-[11.5rem] shrink-0 snap-start lg:w-auto">
        <button type="button" onClick={() => setIndex(position)} aria-current={item === current ? "true" : undefined}
          className={cn("w-full rounded-lg border border-transparent px-2.5 py-2 text-left text-sm transition-colors hover:bg-muted/50", item === current && "border-primary/40 bg-primary/15 shadow-[0_0_18px_-6px_rgb(124_77_255/.7)]")}>
          <span className="block truncate font-medium">{leadDisplayName(item.entry.consumer)}</span>
          <span className="flex items-center gap-1 text-xs text-muted-foreground">{item.kind === "first_contact" ? <Sparkles className="size-3" /> : item.kind === "follow_up" ? <Clock3 className="size-3" /> : <Flame className="size-3" />}{KIND_LABEL[item.kind]}</span>
        </button>
      </li>)}</ol>
    </aside>

    <section aria-labelledby="queue-lead" className="kiara-soft-panel space-y-5 rounded-2xl border p-5 sm:p-6 fx-rise" key={current.entry.id}>
      <header className="space-y-2">
        <p className="text-xs font-semibold uppercase tracking-[.16em] text-primary">{KIND_LABEL[current.kind]} · {current.reason}</p>
        <h2 id="queue-lead" className="text-2xl font-medium tracking-tight"><Link href={`/app/leads/${encodeURIComponent(consumer.id)}`} className="hover:underline">{leadDisplayName(consumer)}</Link></h2>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
          {consumer.address ? <span className="inline-flex items-center gap-1"><MapPin className="size-3.5" aria-hidden="true" />{consumer.address}</span> : null}
          {consumer.phone ? <a href={`tel:${consumer.phone.replace(/[^\d+]/g, "")}`} className="inline-flex min-h-8 items-center gap-1 hover:text-foreground"><Phone className="size-3.5" aria-hidden="true" />{consumer.phone}</a> : null}
          {consumer.rating ? <span className="inline-flex items-center gap-1"><Star className="size-3.5 fill-amber-400 text-amber-400" aria-hidden="true" />{consumer.rating.toFixed(1).replace(".", ",")}</span> : null}
        </div>
      </header>

      {!sender && profile ? <form className="space-y-2 rounded-xl border border-primary/30 bg-primary/10 p-3" onSubmit={(event) => { event.preventDefault(); void saveSender() }}>
        <label htmlFor="queue-sender" className="text-sm font-medium">Como você se apresenta nas mensagens?</label>
        <div className="flex gap-2">
          <input id="queue-sender" value={senderDraft} onChange={(event) => setSenderDraft(event.target.value)} maxLength={160} placeholder="Ex.: Ana, da Studio Pixel"
            className="min-h-10 min-w-0 flex-1 rounded-lg border bg-background px-3 text-[15px] outline-none focus:border-primary/50" />
          <Button type="submit" disabled={savingSender || !senderDraft.trim()}>{savingSender ? <Loader2 className="animate-spin" /> : <Check />}Salvar</Button>
        </div>
        <p className="text-xs text-muted-foreground">Fica salvo para as próximas mensagens. Você pode mudar em Minha empresa.</p>
      </form> : null}

      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="queue-message" className="text-sm font-medium">Mensagem</label>
          <Button type="button" size="sm" className="ml-auto" onClick={() => void write()} disabled={writing}>{writing ? <Loader2 className="animate-spin" /> : <Sparkles />}{writing ? "Escrevendo…" : "Escrever com a Kiara"}</Button>
        </div>
        <textarea id="queue-message" value={message} onChange={(event) => setMessage(event.target.value)} rows={6} className="w-full resize-y rounded-xl border bg-background p-3 text-[15px] leading-6 outline-none focus:border-primary/50" />
        <div className="flex flex-wrap gap-1.5">{ADJUSTMENTS.map((note) => <button key={note} type="button" disabled={writing} onClick={() => void write(note)} className="rounded-full border px-2.5 py-1 text-xs text-muted-foreground hover:border-primary/40 hover:text-foreground disabled:opacity-50"><RotateCcw className="mr-1 inline size-3" aria-hidden="true" />{note}</button>)}</div>
        <p className="text-xs text-muted-foreground">{message.length} caracteres{link ? " · a mensagem sai do seu WhatsApp, sem risco para o número." : ""}</p>
      </div>

      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      <div className="kiara-mobile-sticky flex items-center gap-2 border-t pt-4">
        {!message.trim() ? <Button type="button" size="lg" disabled className="flex-1 sm:flex-none"><MessageCircle />Abrir no WhatsApp</Button>
          : link ? <Button asChild size="lg" className="flex-1 bg-emerald-500 text-white shadow-[0_10px_30px_-10px_rgb(16_185_129/.8)] hover:bg-emerald-600 sm:flex-none"><a href={link} target="_blank" rel="noopener noreferrer" onClick={() => { setOpened(true); void record("opened").catch(() => undefined) }}><MessageCircle />Abrir no WhatsApp</a></Button>
          : direct ? <Button asChild size="lg" className="flex-1 bg-fuchsia-600 text-white hover:bg-fuchsia-700 sm:flex-none"><a href={direct} target="_blank" rel="noopener noreferrer" onClick={() => {
              // Instagram does not accept a ready text in the link: the message goes to the clipboard, the person pastes it.
              void navigator.clipboard.writeText(message).catch(() => undefined)
              setOpened(true); void record("opened").catch(() => undefined)
            }}><AtSign />Copiar e abrir no Instagram</a></Button>
          : call ? <Button asChild size="lg" className="flex-1 sm:flex-none"><a href={call} onClick={() => { setOpened(true); void record("opened").catch(() => undefined) }}><Phone />Ligar</a></Button>
          : <Button type="button" size="lg" variant="outline" className="flex-1 sm:flex-none" onClick={() => void navigator.clipboard.writeText(message).then(() => setOpened(true))}><Copy />Copiar mensagem</Button>}
        <Button type="button" size="lg" variant={opened ? "default" : "outline"} disabled={saving || !message.trim()} onClick={() => void markSent()}>{saving ? <Loader2 className="animate-spin" /> : <Check />}{call ? "Liguei" : "Enviei"}</Button>
        <Button type="button" variant="ghost" aria-label="Pular" className="px-2 text-muted-foreground sm:ml-auto" onClick={() => setIndex((value) => (value + 1) % Math.max(1, pending.length))}><SkipForward /><span className="hidden sm:inline">Pular</span></Button>
      </div>
      {guessedWhatsapp && opened ? <button type="button" disabled={markingNoWhatsapp} onClick={() => void markNoWhatsapp()} className="text-xs text-muted-foreground underline underline-offset-2 hover:text-foreground disabled:opacity-50">
          {markingNoWhatsapp ? "Salvando…" : "O WhatsApp disse que este número não existe? Marcar sem WhatsApp"}</button> : null}
      {!link && direct ? <p className="text-xs text-muted-foreground">Sem WhatsApp: a mensagem é copiada e o direct do Instagram abre. É só colar e enviar.</p>
        : call ? <p className="text-xs text-muted-foreground">Este número não tem WhatsApp: ligue e use a mensagem como roteiro.</p>
        : !link ? <p className="text-xs text-muted-foreground">Este lead não tem WhatsApp: copie a mensagem e use outro canal.</p> : null}
    </section>
  </div>
}
