"use client"

import { useEffect, useRef, useState } from "react"
import { usePathname } from "next/navigation"
import { ArrowUp, Check, LoaderCircle, RotateCcw, X } from "lucide-react"
import { KiaraOrb } from "@/components/brand/kiara-orb"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { cn } from "@/lib/utils"

type Step = { label: string; ok: boolean; error?: string }
type Pending = { tool: string; args: Record<string, unknown>; label: string }
type Turn = { role: "user" | "assistant"; content: string; steps?: Step[]; pending?: Pending[]; settled?: boolean }

const STORE = "kiara-command-v1"

function load(): Turn[] {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORE) || "[]")
    // Answers saved before the format fix may hold raw markup: a conversation with one is started over.
    if (!Array.isArray(saved) || saved.some((turn) => typeof turn?.content === "string" && /<\/?invoke|<parameter|JSON format/i.test(turn.content))) return []
    return saved.slice(-30)
  } catch { return [] }
}

/** Links in Kiara's answer become clickable; everything else stays plain text. */
function Linked({ text }: { text: string }) {
  const parts = text.split(/(https?:\/\/[^\s)]+)/g)
  return <>{parts.map((part, index) => /^https?:\/\//.test(part)
    ? <a key={index} href={part} target="_blank" rel="noopener noreferrer" className="break-all text-primary underline underline-offset-2">{part}</a>
    : <span key={index}>{part}</span>)}</>
}

async function call<T>(action: "ask" | "confirm", body: unknown): Promise<T> {
  const response = await fetch(`/api/agent/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(data?.error?.message || "A Kiara não conseguiu agora. Tente de novo.")
  return data as T
}

/** Peça para a Kiara: one sentence, and she does it herself across the system. On every screen (Ctrl+K). */
export function KiaraCommand() {
  const pathname = usePathname()
  const [open, setOpen] = useState(false)
  const [turns, setTurnsState] = useState<Turn[]>([])
  const setTurns = (change: Turn[] | ((current: Turn[]) => Turn[])) => setTurnsState((current) => {
    const next = typeof change === "function" ? change(current) : change
    try { sessionStorage.setItem(STORE, JSON.stringify(next.slice(-30))) } catch { /* private mode: history stays in memory */ }
    return next
  })
  const [text, setText] = useState("")
  const [busy, setBusy] = useState(false)
  const [suggestions, setSuggestions] = useState<string[] | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { setTurnsState(load()) }, [])
  // What fits this client (modules, niche, what they sell), asked once when the panel first opens.
  useEffect(() => {
    if (!open || suggestions) return
    fetch("/api/agent/suggestions").then((response) => response.ok ? response.json() : null)
      .then((data) => setSuggestions(Array.isArray(data?.suggestions) ? data.suggestions.filter((item: unknown) => typeof item === "string") : []))
      .catch(() => setSuggestions([]))
  }, [open, suggestions])
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }) }, [turns, busy, open])
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); setOpen((value) => !value) }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  async function send(message: string) {
    const clean = message.trim()
    if (!clean || busy) return
    const history = turns.slice(-10).map(({ role, content }) => ({ role, content }))
    setTurns((current) => [...current, { role: "user", content: clean }])
    setText(""); setBusy(true)
    try {
      const answer = await call<{ reply: string; steps: Step[]; pending: Pending[] }>("ask", { message: clean, history })
      setTurns((current) => [...current, { role: "assistant", content: answer.reply, steps: answer.steps, pending: answer.pending }])
    } catch (error) {
      setTurns((current) => [...current, { role: "assistant", content: error instanceof Error ? error.message : "Não consegui agora." }])
    } finally { setBusy(false); setTimeout(() => input.current?.focus(), 50) }
  }

  async function decide(index: number, accept: boolean) {
    const turn = turns[index]
    if (!turn?.pending?.length) return
    setTurns((current) => current.map((item, at) => at === index ? { ...item, settled: true } : item))
    if (!accept) { setTurns((current) => [...current, { role: "assistant", content: "Tudo bem, não fiz." }]); return }
    setBusy(true)
    try {
      const done = await call<{ reply: string; steps: Step[] }>("confirm", { calls: turn.pending.map(({ tool, args }) => ({ tool, args })) })
      setTurns((current) => [...current, { role: "assistant", content: done.reply, steps: done.steps }])
    } catch (error) {
      setTurns((current) => [...current, { role: "assistant", content: error instanceof Error ? error.message : "Não consegui agora." }])
    } finally { setBusy(false) }
  }

  const raised = pathname.startsWith("/app/whatsapp") || pathname.startsWith("/app/chat") || pathname.startsWith("/app/atendimento")

  return <>
    <button type="button" onClick={() => setOpen(true)} aria-label="Peça para a Kiara (Ctrl+K)" title="Peça para a Kiara (Ctrl+K)"
      style={{ viewTransitionName: "kiara-command" }}
      className={cn("fixed right-4 z-40 grid size-14 place-items-center rounded-full border border-primary/30 bg-background/80 shadow-lg shadow-primary/20 backdrop-blur-xl transition hover:scale-105 md:right-6",
        raised ? "bottom-24" : "bottom-4 md:bottom-6")}>
      <KiaraOrb size="sm" />
    </button>
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent side="right" className="flex flex-col gap-0 p-0 data-[side=right]:w-full data-[side=right]:sm:max-w-md">
        <SheetHeader className="border-b px-5 py-4 text-left">
          <SheetTitle className="flex items-center gap-3"><KiaraOrb size="sm" active={busy} mood={busy ? "acting" : "idle"} />Peça para a Kiara</SheetTitle>
          <SheetDescription>Diga o que precisa. Ela faz e mostra o que fez.</SheetDescription>
          {turns.length ? <Button type="button" variant="outline" size="sm" className="mt-2 w-fit" disabled={busy}
            onClick={() => { setTurns([]); setText(""); setTimeout(() => input.current?.focus(), 50) }}><RotateCcw />Nova conversa</Button> : null}
        </SheetHeader>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {!turns.length ? <div className="space-y-2 pt-2">
            {suggestions === null ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" />Carregando sugestões…</p> : null}
            {(suggestions ?? []).map((example) => <button key={example} type="button" onClick={() => void send(example)}
              className="block w-full rounded-xl border px-4 py-3 text-left text-sm text-muted-foreground transition hover:border-primary/40 hover:text-foreground">{example}</button>)}
          </div> : null}
          {turns.map((turn, index) => turn.role === "user"
            ? <p key={index} className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-sm text-primary-foreground">{turn.content}</p>
            : <div key={index} className="max-w-[92%] space-y-2">
              {turn.steps?.length ? <ul className="space-y-1">{turn.steps.map((step, at) => <li key={at} className="flex items-start gap-2 text-xs text-muted-foreground">
                {step.ok ? <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-400" aria-hidden="true" /> : <X className="mt-0.5 size-3.5 shrink-0 text-destructive" aria-hidden="true" />}
                <span>{step.label}{step.error ? `: ${step.error}` : ""}</span></li>)}</ul> : null}
              <p className="whitespace-pre-wrap rounded-2xl rounded-bl-md bg-muted px-4 py-2.5 text-sm"><Linked text={turn.content} /></p>
              {turn.pending?.length && !turn.settled ? <div className="rounded-xl border border-primary/30 p-3">
                <p className="mb-2 text-xs font-medium">Para confirmar:</p>
                <ul className="mb-3 space-y-1 text-xs text-muted-foreground">{turn.pending.map((item, at) => <li key={at}>• {item.label.replace(/^(\S+)/, (verb) => ({ Enviei: "Enviar", Pausei: "Pausar", Retomei: "Retomar", Aprovei: "Aprovar", Publiquei: "Publicar", Salvei: "Salvar", Decidi: "Decidir", Mudei: "Mudar" } as Record<string, string>)[verb] ?? verb)}
                  {typeof item.args.text === "string" ? `: "${item.args.text.slice(0, 160)}"` : ""}</li>)}</ul>
                <div className="flex gap-2">
                  <Button size="sm" onClick={() => void decide(index, true)} disabled={busy}><Check />Confirmar</Button>
                  <Button size="sm" variant="ghost" onClick={() => void decide(index, false)} disabled={busy}>Cancelar</Button>
                </div>
              </div> : null}
            </div>)}
          {busy ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" />Trabalhando nisso…</p> : null}
          <div ref={end} />
        </div>
        <form className="flex items-end gap-2 border-t p-3" onSubmit={(event) => { event.preventDefault(); void send(text) }}>
          <textarea ref={input} value={text} onChange={(event) => setText(event.target.value.slice(0, 2000))} rows={1} placeholder="O que eu faço?"
            onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(text) } }}
            className="max-h-40 min-h-11 flex-1 resize-none rounded-xl border bg-background px-3 py-2.5 text-sm outline-none focus:border-primary/50" aria-label="Pedido para a Kiara" />
          <Button type="submit" size="icon" className="size-11 rounded-xl" disabled={busy || !text.trim()} aria-label="Enviar"><ArrowUp /></Button>
        </form>
      </SheetContent>
    </Sheet>
  </>
}
