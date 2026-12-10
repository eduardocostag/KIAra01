"use client"

import Link from "next/link"
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"
import { useRouter } from "next/navigation"
import { AlarmClock, ArrowLeft, ArrowUp, Bot, Cable, CalendarClock, CheckCheck, FileText, FlaskConical, Hand, Image as ImageIcon, Info, LifeBuoy, LoaderCircle, MapPin, Megaphone, MessageCircle, MessageSquareDashed, Mic, PiggyBank, RefreshCw, Search, ShoppingBag, Sparkles, Sticker, Video, Workflow, type LucideIcon } from "lucide-react"
import { ImmersiveShell } from "@/components/app-shell/immersive-shell"
import { ConversationConstellation } from "@/components/app-shell/conversation-constellation"
import { WhatsAppConnectionPanel, WhatsAppWebConnectionPanel, syncWhatsAppConversations } from "@/components/app-shell/whatsapp-gateway-workspace"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { WhatsAppOfficialPanel } from "@/components/app-shell/whatsapp-official"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { channelLabels, deliveryLabels, sendOutcome, temperatureLabels, type InboxConversationDTO } from "@/lib/api/inbox-contract"
import { dayLabel, differentDay, listTime, mediaOf, type MediaKind } from "@/lib/inbox-format"
import { cn } from "@/lib/utils"
import { requestsLabel } from "@/lib/service-setup"
import { useEnabledActions } from "@/lib/use-enabled-actions"
import { ChannelMark } from "@/components/app-shell/channel-mark"
import { MetaChannelsBanner, SamePerson } from "@/components/app-shell/meta-channels"
import { CHANNEL_TABS, channelGroup, replyWindow, windowText, type ChannelTab } from "@/lib/inbox-channels"
import { matchesView, snoozeOptions, triageState, type TriageView } from "@/lib/inbox-triage"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"

// Soft tint over the conversation that follows the contact's commercial temperature.
const moodColor: Record<string, string> = { hot: "rgb(244 63 94 / .10)", warm: "rgb(251 191 36 / .08)", cold: "rgb(56 189 248 / .07)" }

const footerLink = "flex min-h-10 w-full items-center gap-2 rounded-lg px-2 text-left text-sm text-sidebar-foreground/65 hover:bg-sidebar-foreground/5 hover:text-sidebar-foreground"

function initials(name: string) {
  const parts = name.replace(/^@/, "").split(/\s+/).filter(Boolean)
  return ((parts[0]?.[0] ?? "?") + (parts[1]?.[0] ?? "")).toUpperCase()
}

const mediaIcons: Record<MediaKind, LucideIcon> = { sticker: Sticker, image: ImageIcon, video: Video, audio: Mic, document: FileText, location: MapPin, other: MessageSquareDashed }

/** Last message preview in the list: media gets an icon and a name instead of "[figurinha]". */
function Excerpt({ text, mine }: { text: string; mine: boolean }) {
  const media = mediaOf(text)
  const Icon = media ? mediaIcons[media.kind] : null
  return <span className="flex min-w-0 items-center gap-1 truncate text-xs text-sidebar-foreground/55">
    {mine ? <span className="shrink-0 text-sidebar-foreground/45">Você:</span> : null}
    {Icon ? <Icon className="size-3.5 shrink-0" aria-hidden="true" /> : null}
    <span className="truncate">{media?.label ?? text}</span>
  </span>
}

/** Media without a caption (synced history keeps the type, not the file): a tidy card, stickers stand alone. */
function MediaBubble({ kind, label }: { kind: MediaKind; label: string }) {
  const Icon = mediaIcons[kind]
  if (kind === "sticker") return <span className="grid size-24 place-items-center rounded-3xl bg-gradient-to-br from-primary/25 via-fuchsia-500/10 to-transparent text-primary" role="img" aria-label="Figurinha"><Icon className="size-10" aria-hidden="true" /></span>
  return <span className="flex items-center gap-2.5 py-0.5">
    <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-background/50 text-primary"><Icon className="size-4.5" aria-hidden="true" /></span>
    <span className="text-sm text-muted-foreground">{label}</span>
  </span>
}

function WhatsAppFooter({ onConnection, isAdmin = false, connected }: { onConnection: () => void; isAdmin?: boolean; connected?: boolean }) {
  // Bookings, orders and tickets only for the clients whose niche or setup uses them.
  const enabled = useEnabledActions()
  const RequestsIcon = enabled?.[0] === "order" ? ShoppingBag : enabled?.[0] === "ticket" ? LifeBuoy : CalendarClock
  return <>
    <button type="button" onClick={onConnection} className={cn("mb-2 flex min-h-10 w-full items-center gap-2 rounded-xl border px-3 text-left text-sm font-medium",
      connected === false ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25" : "border-sidebar-border text-sidebar-foreground/80 hover:bg-sidebar-foreground/5")}>
      <span className={cn("size-2 rounded-full", connected ? "bg-emerald-400 shadow-[0_0_8px_#34d399]" : connected === false ? "bg-amber-400" : "bg-sidebar-foreground/40")} aria-hidden="true" />
      {connected ? "WhatsApp conectado" : connected === false ? "Conectar WhatsApp" : "Conexão"}
    </button>
    <Link href="/app/atendimento" className={footerLink}><Workflow className="size-4" aria-hidden="true" />Respostas automáticas</Link>
    {enabled?.length ? <Link href="/app/whatsapp/registros" className={footerLink}><RequestsIcon className="size-4" aria-hidden="true" />{requestsLabel(enabled)}</Link> : null}
    <Link href="/app/whatsapp/automacao" className={footerLink}><Bot className="size-4" aria-hidden="true" />Follow-ups</Link>
    <Link href="/app/whatsapp/campanhas" className={footerLink}><Megaphone className="size-4" aria-hidden="true" />Campanhas</Link>
    {isAdmin ? <Link href="/app/whatsapp/simulador" className={footerLink}><FlaskConical className="size-4" aria-hidden="true" />Simulador</Link> : null}
  </>
}

/** The official API (Meta) is the way in: automatic answers through a QR Code number risk a ban.
 *  The QR Code stays only for system administrators (internal tests, reading only). */
function ConnectionDialog({ open, onOpenChange, onConnected, isAdmin = false }: { open: boolean; onOpenChange: (open: boolean) => void; onConnected?: () => void; isAdmin?: boolean }) {
  return <Dialog open={open} onOpenChange={onOpenChange}>
    <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
      <DialogHeader><DialogTitle>Conectar WhatsApp oficial</DialogTitle><DialogDescription>A Kiara atende pela API oficial da Meta: sem risco de bloqueio do número.</DialogDescription></DialogHeader>
      {open ? isAdmin ? <Tabs defaultValue="official" className="gap-4">
        <TabsList className="w-full">
          <TabsTrigger value="official">API oficial da Meta</TabsTrigger>
          <TabsTrigger value="qr">QR Code (admin)</TabsTrigger>
        </TabsList>
        <TabsContent value="official" className="space-y-4"><WhatsAppOfficialPanel onConnected={onConnected} /></TabsContent>
        <TabsContent value="qr" className="space-y-5">
          <p className="rounded-lg border border-amber-400/25 bg-amber-400/5 p-3 text-xs text-amber-200">Só para testes internos. Pelo QR Code a Kiara apenas lê as conversas: fluxos e respostas automáticas funcionam somente na API oficial.</p>
          <WhatsAppConnectionPanel onConnected={onConnected} />
          <details className="border-t pt-4"><summary className="cursor-pointer text-sm text-muted-foreground">Extensão do Chrome</summary><div className="mt-3"><WhatsAppWebConnectionPanel /></div></details>
        </TabsContent>
      </Tabs> : <WhatsAppOfficialPanel onConnected={onConnected} /> : null}
      <Link href="/app/whatsapp/custos" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"><PiggyBank className="size-4" aria-hidden="true" />Quanto a Meta cobra e quanto você economiza</Link>
    </DialogContent>
  </Dialog>
}

/** Conversation-first WhatsApp workspace: list on the left, thread in the center, composer at the bottom. */
export function WhatsAppInbox({ conversations, canSend = false, initialId = "", loadError = "", isAdmin = false, official = false, health = null }: { conversations: readonly InboxConversationDTO[]; canSend?: boolean; initialId?: string; loadError?: string; isAdmin?: boolean; official?: boolean; health?: { state: string; title: string; text: string } | null }) {
  const router = useRouter()
  const [selected, setSelected] = useState(initialId || [...conversations].sort((a, b) => (Date.parse(b.lastAt) || 0) - (Date.parse(a.lastAt) || 0))[0]?.id || "")
  const [query, setQuery] = useState("")
  const [view, setView] = useState<TriageView>("all")
  const [tab, setTab] = useState<ChannelTab>("all")
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [uncertain, setUncertain] = useState<Record<string, boolean>>({})
  const [connectionOpen, setConnectionOpen] = useState(false)
  const [detailsOpen, setDetailsOpen] = useState(false)
  const [skyOpen, setSkyOpen] = useState(false)
  const pending = useRef<{ id: string; text: string; key: string } | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const needle = query.trim().toLowerCase()
  // Newest conversation first, by the time of its last message (not the time it was synced).
  const ordered = [...conversations].sort((a, b) => (Date.parse(b.lastAt) || 0) - (Date.parse(a.lastAt) || 0))
  const states = new Map(ordered.map((item) => [item.id, triageState(item)]))
  const perChannel = { whatsapp: 0, instagram: 0, facebook: 0, other: 0 }
  for (const item of ordered) perChannel[channelGroup(item.channel)] += 1
  const inTab = tab === "all" ? ordered : ordered.filter((item) => channelGroup(item.channel) === tab)
  const counts = { waiting: 0, snoozed: 0, resolved: 0 }
  for (const item of inTab) { const state = states.get(item.id); if (state && state !== "open") counts[state] += 1 }
  // The search also looks inside the messages; with a search, every conversation counts (resolved or snoozed too).
  const visible = inTab.filter((item) => needle
    ? `${item.name} ${item.handle} ${item.messages.map((message) => message.text).join(" ")}`.toLowerCase().includes(needle)
    : matchesView(states.get(item.id) ?? "open", view))
  const active = conversations.find((item) => item.id === selected) ?? visible[0]
  const activeId = active?.id
  const activeUnread = active?.unread ?? 0
  const draft = active ? drafts[active.id] ?? "" : ""
  const reply = active ? replyWindow(active, official) : { applies: false as const }
  const closed = reply.applies && !reply.open

  useEffect(() => { const timer = setInterval(() => { if (document.visibilityState === "visible") router.refresh() }, 12000); return () => clearInterval(timer) }, [router])

  // Pulls the recent conversations of the WhatsApp session on the Kiara server into this inbox (read-only).
  const [sync, setSync] = useState<{ running: boolean; message: string }>({ running: false, message: "" })
  const syncing = useRef(false)
  const syncNow = useCallback(async (signal?: AbortSignal) => {
    if (syncing.current) return
    syncing.current = true
    setSync((current) => ({ ...current, running: true }))
    try {
      const result = await syncWhatsAppConversations(signal)
      if (signal?.aborted) return
      setSync({ running: false, message: result.connected ? "" : "O WhatsApp não está conectado no servidor da Kiara. Clique em Conectar WhatsApp." })
      if (result.messages > 0) router.refresh()
    } catch (reason) {
      if (!signal?.aborted) setSync({ running: false, message: reason instanceof Error ? reason.message : "Não foi possível buscar as conversas." })
    } finally { syncing.current = false }
  }, [router])
  useEffect(() => {
    if (official) return  // official number: Meta delivers every message to Kiara by webhook, nothing to pull
    const controller = new AbortController()
    // Initial pull from the WhatsApp server session (an external system).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void syncNow(controller.signal)
    // Irregular 75-135 s spacing, only while the tab is visible: no fixed-interval robot pattern on the account.
    let timer: ReturnType<typeof setTimeout>
    const schedule = () => { timer = setTimeout(() => { if (document.visibilityState === "visible") void syncNow(controller.signal); schedule() }, 75_000 + Math.random() * 60_000) }
    schedule()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [syncNow, official])
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }) }, [activeId, active?.messages.length])
  useEffect(() => {
    if (!activeId || !activeUnread || document.visibilityState !== "visible") return
    const controller = new AbortController()
    void fetch(`/api/inbox/${encodeURIComponent(activeId)}/read`, { method: "POST", signal: controller.signal }).then((response) => { if (response.ok && !controller.signal.aborted) router.refresh() }).catch(() => {})
    return () => controller.abort()
  }, [activeId, activeUnread, router])

  async function triage(action: "resolve" | "snooze" | "reopen", until?: Date) {
    if (!active || busy) return
    setBusy(true); setError(""); setNotice("")
    try {
      const response = await fetch(`/api/inbox/${encodeURIComponent(active.id)}/triage`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, until: until?.toISOString() }), signal: AbortSignal.timeout(20_000) })
      const body = await response.json().catch(() => null)
      if (!response.ok) throw new Error(body?.error?.message || "Não foi possível concluir a ação.")
      setNotice(action === "resolve" ? "Conversa resolvida. Ela volta se o cliente escrever de novo." : action === "snooze" ? `Conversa adiada até ${until?.toLocaleString("pt-BR", { weekday: "short", hour: "2-digit", minute: "2-digit" })}. Volta antes se o cliente escrever.` : "Conversa reaberta.")
      router.refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível concluir a ação.")
    } finally { setBusy(false) }
  }

  async function action(kind: "messages" | "automation") {
    if (!active || busy || !canSend || (kind === "messages" && uncertain[active.id])) return
    const text = draft.trim()
    if (kind === "messages" && !text) return
    setBusy(true); setError(""); setNotice("")
    // The same idempotency key is reused while the same text is retried, so a retry cannot duplicate a send.
    if (kind === "messages" && (pending.current?.id !== active.id || pending.current?.text !== text)) pending.current = { id: active.id, text, key: crypto.randomUUID() }
    try {
      const response = await fetch(`/api/inbox/${encodeURIComponent(active.id)}/${kind}`, { method: kind === "messages" ? "POST" : "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(kind === "messages" ? { text, idempotency_key: pending.current!.key } : { enabled: !active.automationEnabled }), signal: AbortSignal.timeout(kind === "messages" ? 50_000 : 20_000) })
      const body = await response.json().catch(() => null)
      if (!response.ok) throw new Error(body?.error?.message || "Não foi possível concluir a ação.")
      if (kind === "messages") {
        const outcome = sendOutcome(body)
        if (!outcome.accepted) {
          if (outcome.uncertain) setUncertain((current) => ({ ...current, [active.id]: true }))
          setError(outcome.message)
          router.refresh()
          return
        }
        setDrafts((current) => ({ ...current, [active.id]: "" }))
        pending.current = null
        setNotice(outcome.message)
      } else setNotice(active.automationEnabled ? "Você assumiu a conversa. A IA está pausada." : "IA retomada nesta conversa, dentro dos limites da operação.")
      router.refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Conexão interrompida. Confira o histórico antes de repetir.")
      if (kind === "messages" && (reason instanceof TypeError || (reason instanceof DOMException && ["TimeoutError", "AbortError"].includes(reason.name)))) setUncertain((current) => ({ ...current, [active.id]: true }))
    } finally { setBusy(false) }
  }

  const sidebar = (close: () => void): ReactNode => <div className="space-y-3">
    <div className="relative px-1">
      <Search className="absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-sidebar-foreground/50" aria-hidden="true" />
      <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Buscar nas conversas" aria-label="Buscar nas conversas" className="h-9 w-full rounded-lg bg-sidebar-foreground/5 pl-8 pr-2 text-sm outline-none placeholder:text-sidebar-foreground/45 focus-visible:ring-2 focus-visible:ring-sidebar-ring" />
    </div>
    <div className="grid grid-cols-4 gap-0.5 rounded-lg bg-sidebar-foreground/5 p-0.5 text-xs" role="tablist" aria-label="Canais">
      {([{ id: "all", label: "Todas" }, ...CHANNEL_TABS] as const).map((item) => <button key={item.id} type="button" role="tab" aria-selected={tab === item.id} onClick={() => setTab(item.id)}
        title={item.id === "all" ? "Todas as conversas" : `${item.label}: ${perChannel[item.id]}`}
        className={cn("flex min-w-0 items-center justify-center gap-1 rounded-md px-1 py-1.5", tab === item.id ? "bg-sidebar-foreground/15 font-medium" : "text-sidebar-foreground/60 hover:text-sidebar-foreground")}>
        {item.id === "all" ? "Todas" : <><ChannelMark channel={item.id} className="size-3.5" /><span className="truncate">{perChannel[item.id]}</span><span className="sr-only">{item.label}</span></>}
      </button>)}
    </div>
    {tab === "instagram" || tab === "facebook" ? <MetaChannelsBanner canSend={canSend} /> : null}
    {needle ? null : <div className="flex flex-wrap gap-1 px-1" role="group" aria-label="Organizar conversas">
      {([["all", "Em aberto", 0], ["waiting", "Sem resposta", counts.waiting], ["snoozed", "Adiadas", counts.snoozed], ["resolved", "Resolvidas", counts.resolved]] as const).map(([key, label, count]) =>
        key !== "all" && key !== "waiting" && !count ? null : <button key={key} type="button" aria-pressed={view === key} onClick={() => setView(key)}
          className={cn("rounded-full px-2.5 py-1 text-xs", view === key ? "bg-sidebar-foreground/15 font-medium" : "text-sidebar-foreground/60 hover:bg-sidebar-foreground/5")}>
          {label}{count ? <span className={cn("ml-1", key === "waiting" && "text-emerald-400")}>{count}</span> : null}
        </button>)}
    </div>}
    {visible.length ? <ul className="space-y-0.5" aria-label="Conversas">{visible.map((item) => <li key={item.id}>
      <button type="button" aria-current={item.id === active?.id ? "true" : undefined} onClick={() => { setSelected(item.id); setError(""); setNotice(""); close() }}
        className={cn("flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-left hover:bg-sidebar-foreground/5", item.id === active?.id && "bg-sidebar-foreground/10")}>
        <span className="relative grid size-8 shrink-0 place-items-center rounded-full bg-sidebar-foreground/10 text-[11px] font-semibold">{initials(item.name)}<ChannelMark channel={item.channel} className="absolute -bottom-0.5 -right-0.5 size-3.5 rounded-full ring-2 ring-sidebar" /></span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2"><span className="truncate text-sm font-medium">{item.name}</span><span className={cn("ml-auto shrink-0 text-[11px]", item.unread > 0 ? "font-medium text-emerald-400" : "text-sidebar-foreground/50")}>{listTime(item.lastAt) || item.time}</span></span>
          <span className="flex items-center gap-2"><Excerpt text={item.excerpt} mine={item.messages.at(-1)?.from === "operator"} />{item.unread > 0 ? <span className="ml-auto grid min-w-5 shrink-0 place-items-center rounded-full bg-emerald-500 px-1.5 text-[10px] font-semibold text-white">{item.unread}</span> : null}</span>
        </span>
      </button>
    </li>)}</ul> : <p className="px-2 text-xs text-sidebar-foreground/50">{!conversations.length ? "As conversas do WhatsApp, Instagram e Facebook aparecem aqui." : tab !== "all" && !inTab.length ? `Nenhuma conversa do ${CHANNEL_TABS.find((item) => item.id === tab)?.label} ainda.` : needle ? "Nenhuma conversa com essa busca." : view === "waiting" ? "Nenhum cliente esperando resposta." : "Nenhuma conversa aqui."}</p>}
  </div>

  return <ImmersiveShell
    label="Caixa de entrada"
    sidebar={sidebar}
    footer={<WhatsAppFooter isAdmin={isAdmin} connected={official || canSend} onConnection={() => setConnectionOpen(true)} />}
    topBar={active ? <>
      <span className="relative grid size-8 shrink-0 place-items-center rounded-full bg-muted text-[11px] font-semibold">{initials(active.name)}<ChannelMark channel={active.channel} className="absolute -bottom-0.5 -right-0.5 size-3.5 rounded-full ring-2 ring-background" /></span>
      <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{active.name}</p><p className="truncate text-xs text-muted-foreground">{channelLabels[active.channel] ?? active.channel} · {active.handle}</p></div>
      <Button type="button" size="sm" variant="outline" disabled={busy || !canSend} onClick={() => void action("automation")}>{active.automationEnabled ? <Hand /> : <Bot />}<span className="hidden sm:inline">{active.automationEnabled ? "Assumir conversa" : "Retomar IA"}</span></Button>
      {states.get(active.id) === "resolved" || states.get(active.id) === "snoozed"
        ? <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => void triage("reopen")}>Reabrir</Button>
        : <>
          <Button type="button" size="icon" variant="ghost" disabled={busy} aria-label="Resolver conversa" title="Resolver" onClick={() => void triage("resolve")}><CheckCheck /></Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild><Button type="button" size="icon" variant="ghost" disabled={busy} aria-label="Adiar conversa" title="Adiar"><AlarmClock /></Button></DropdownMenuTrigger>
            <DropdownMenuContent align="end">{snoozeOptions().map((option) => <DropdownMenuItem key={option.label} onSelect={() => void triage("snooze", option.until)}>{option.label}</DropdownMenuItem>)}</DropdownMenuContent>
          </DropdownMenu>
        </>}
      <Button type="button" variant="ghost" size="icon" aria-label="Constelação de conversas" title="Constelação de conversas" onClick={() => setSkyOpen(true)}><Sparkles /></Button>
      <Button type="button" variant="ghost" size="icon" aria-label="Detalhes do contato" onClick={() => setDetailsOpen(true)}><Info /></Button>
    </> : <><span className="font-medium">Caixa de entrada</span><Button type="button" variant="ghost" size="icon" className="ml-auto" aria-label="Atualizar" onClick={() => router.refresh()}><RefreshCw /></Button></>}
  >
    {loadError ? <p role="alert" className="m-4 rounded-lg border border-destructive/30 p-3 text-sm text-destructive">{loadError}</p> : null}
    {health ? <div role="alert" className="m-4 flex flex-wrap items-center gap-3 rounded-lg border border-destructive/30 p-3 text-sm"><div className="min-w-0 flex-1"><p className="font-medium text-destructive">{health.title}</p><p className="text-muted-foreground">{health.text}</p></div>{health.state === "quality" ? null : <Button type="button" size="sm" onClick={() => setConnectionOpen(true)}><Cable />Conectar de novo</Button>}</div> : null}
    {active ? <>
      <div className="min-h-0 flex-1 overflow-y-auto transition-[background] duration-700" role="log" aria-label={`Mensagens com ${active.name}`} aria-live="polite" style={{ background: `radial-gradient(120% 60% at 50% 0%, ${moodColor[active.temperature] ?? "transparent"}, transparent 70%)` }}>
        <div className="mx-auto w-full max-w-3xl px-4 py-6">
          {active.messages.length ? active.messages.map((message, index) => {
            const previous = active.messages[index - 1]
            const next = active.messages[index + 1]
            const newDay = !previous || differentDay(previous.at, message.at)
            // Consecutive messages from the same side on the same day form one group, like WhatsApp.
            const grouped = !newDay && previous?.from === message.from
            const lastOfGroup = !next || next.from !== message.from || differentDay(message.at, next.at)
            const mine = message.from === "operator"
            const media = mediaOf(message.text)
            // "Sent to the channel" is the normal case; only say something when there is something to know.
            const delivery = mine && message.status && message.status !== "sent" ? deliveryLabels[message.status] ?? message.status : ""
            return <div key={message.id}>
              {newDay ? <div className="sticky top-2 z-10 flex justify-center py-3"><span className="rounded-full border bg-background/80 px-3 py-1 text-[11px] font-medium text-muted-foreground shadow-sm backdrop-blur">{dayLabel(message.at)}</span></div> : null}
              <div className={cn("flex", mine ? "justify-end" : "justify-start", grouped ? "mt-0.5" : "mt-3", index >= active.messages.length - 3 && "fx-rise")}>
                {media?.kind === "sticker"
                  ? <div className={cn("flex flex-col gap-1", mine ? "items-end" : "items-start")}><MediaBubble kind="sticker" label={media.label} /><span className="text-[11px] text-muted-foreground">{message.time}{delivery ? ` · ${delivery}` : ""}</span></div>
                  : <div className={cn("relative max-w-[80%] rounded-2xl px-3 pb-1.5 pt-2 shadow-sm", mine ? "bg-primary/20" : "bg-muted", lastOfGroup && (mine ? "rounded-br-md" : "rounded-bl-md"))}>
                    {media ? <MediaBubble kind={media.kind} label={media.label} /> : <p className="whitespace-pre-wrap break-words text-[15px] leading-6">{message.text}</p>}
                    <p className={cn("mt-0.5 text-right text-[11px] leading-4", delivery && message.status !== "confirmed" ? "text-amber-400" : "text-muted-foreground")}>{message.time}{delivery ? ` · ${delivery}` : ""}</p>
                  </div>}
              </div>
            </div>
          }) : <p className="py-16 text-center text-sm text-muted-foreground">Aguardando as mensagens desta conversa.</p>}
          <div ref={endRef} />
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl px-4 pb-4">
        {reply.applies ? <p role={closed ? "alert" : undefined} className={cn("mb-2 text-center text-xs", closed ? "text-amber-400" : "text-muted-foreground")}>{windowText(reply, active.channel)}</p> : null}
        <p className="mb-2 flex items-center justify-center gap-1.5 text-xs text-muted-foreground">{active.automationEnabled ? <><Bot className="size-3.5" aria-hidden="true" />A IA está respondendo esta conversa</> : <><Hand className="size-3.5" aria-hidden="true" />Atendimento humano · IA pausada</>}</p>
        <div className="rounded-3xl border bg-card px-3 pb-2 pt-3 shadow-sm focus-within:border-primary/40">
          <label htmlFor="wa-reply" className="sr-only">Resposta para {active.name}</label>
          <textarea id="wa-reply" rows={1} maxLength={4000} value={draft} disabled={!canSend || busy || uncertain[active.id] || closed}
            placeholder={!canSend ? "Seu perfil permite apenas leitura" : closed ? "Aguardando o cliente escrever de novo" : "Escreva uma resposta"}
            onChange={(event) => setDrafts((current) => ({ ...current, [active.id]: event.target.value }))}
            onInput={(event) => { const element = event.currentTarget; element.style.height = "auto"; element.style.height = `${Math.min(element.scrollHeight, 180)}px` }}
            onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void action("messages") } }}
            className="max-h-44 min-h-7 w-full resize-none bg-transparent px-1 text-[15px] leading-6 outline-none placeholder:text-muted-foreground disabled:opacity-60" />
          <div className="mt-1 flex items-center">
            <span className="px-1 text-[11px] text-muted-foreground">Ao responder, você assume a conversa.</span>
            <Button type="button" size="icon" className="ml-auto size-9 rounded-full" aria-label="Enviar resposta" disabled={busy || !canSend || uncertain[active.id] || closed || !draft.trim()} onClick={() => void action("messages")}>{busy ? <LoaderCircle className="animate-spin" /> : <ArrowUp />}</Button>
          </div>
        </div>
        {error ? <p role="alert" className="mt-2 text-center text-sm text-destructive">{error}</p> : notice ? <p role="status" className="mt-2 text-center text-xs text-muted-foreground">{notice}</p> : null}
      </div>

      <Sheet open={detailsOpen} onOpenChange={setDetailsOpen}>
        <SheetContent side="right" className="w-[90vw] max-w-sm overflow-y-auto p-5">
          <SheetHeader className="p-0"><SheetTitle>{active.name}</SheetTitle><SheetDescription>{channelLabels[active.channel] ?? active.channel} · {active.handle}</SheetDescription></SheetHeader>
          <div className="space-y-5 text-sm">
            <div><p className="text-xs text-muted-foreground">Nível comercial</p><p className="mt-1 text-lg font-semibold">{temperatureLabels[active.temperature] ?? "Não classificado"} <span className="text-sm font-normal text-muted-foreground">{active.score}/100</span></p><p className="text-xs text-muted-foreground">{active.confidence}</p></div>
            <div><p className="font-medium">Próxima ação</p><p className="mt-1 text-muted-foreground">{active.nextAction}</p></div>
            <div><p className="font-medium">Sinais observados</p>{active.facts.length ? <ul className="mt-1 list-inside list-disc space-y-1 text-muted-foreground">{active.facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul> : <p className="mt-1 text-muted-foreground">Ainda não há sinais suficientes.</p>}</div>
            <SamePerson active={active} conversations={conversations} onOpen={(id) => { setSelected(id); setDetailsOpen(false) }} />
            {active.consumerId ? <Button asChild variant="outline" className="w-full"><Link href={`/app/leads/${encodeURIComponent(active.consumerId)}`}>Abrir ficha do lead</Link></Button> : null}
          </div>
        </SheetContent>
      </Sheet>
    </> : <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
      <span className="mb-4 grid size-12 place-items-center rounded-full border bg-card text-emerald-400"><MessageCircle className="size-5" aria-hidden="true" /></span>
      <h1 className="text-2xl font-medium tracking-tight">{sync.running ? "Buscando suas conversas…" : "Nenhuma conversa ainda"}</h1>
      <p className="mt-2 max-w-sm text-sm text-muted-foreground" role="status">{official ? "Seu WhatsApp oficial está conectado. Assim que um cliente escrever, a conversa aparece aqui e a Kiara já atende." : sync.running ? "A Kiara está trazendo as conversas recentes do seu WhatsApp." : sync.message || "Conecte o WhatsApp oficial da Meta. A Kiara recebe cada mensagem na hora, entende, responde e organiza seus contatos."}</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">{official ? null : <Button type="button" onClick={() => setConnectionOpen(true)}><Cable />Conectar WhatsApp oficial</Button>}{isAdmin && !official ? <Button type="button" variant="outline" onClick={() => void syncNow()} disabled={sync.running}>{sync.running ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}Buscar conversas (QR)</Button> : null}</div>
    </div>}
    <ConnectionDialog open={connectionOpen} onOpenChange={setConnectionOpen} isAdmin={isAdmin} onConnected={() => router.refresh()} />
    <Dialog open={skyOpen} onOpenChange={setSkyOpen}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader><DialogTitle>Constelação de conversas</DialogTitle><DialogDescription>Cada estrela é uma conversa. Clique para abrir.</DialogDescription></DialogHeader>
        {skyOpen ? <ConversationConstellation activeId={active?.id} onPick={(id) => { setSelected(id); setSkyOpen(false) }}
          stars={conversations.map((item) => ({ id: item.id, name: item.name, unread: item.unread, temperature: item.temperature, score: item.score }))} /> : null}
      </DialogContent>
    </Dialog>
  </ImmersiveShell>
}

/** Same sidebar shell for secondary WhatsApp pages (automation settings). */
export function WhatsAppSectionShell({ title, children, isAdmin = false }: { title: ReactNode; children: ReactNode; isAdmin?: boolean }) {
  const [connectionOpen, setConnectionOpen] = useState(false)
  return <ImmersiveShell
    label="WhatsApp"
    sidebar={(close) => <Link href="/app/whatsapp" onClick={close} className={footerLink}><ArrowLeft className="size-4" aria-hidden="true" />Conversas</Link>}
    footer={<WhatsAppFooter isAdmin={isAdmin} onConnection={() => setConnectionOpen(true)} />}
    topBar={<span className="truncate font-medium">{title}</span>}
  >
    <div className="min-h-0 flex-1 overflow-y-auto"><div className="mx-auto w-full max-w-4xl p-4 sm:p-6">{children}</div></div>
    <ConnectionDialog open={connectionOpen} onOpenChange={setConnectionOpen} isAdmin={isAdmin} />
  </ImmersiveShell>
}
