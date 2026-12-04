"use client"

import { useEffect, useRef, useState } from "react"
import { BellRing, Clock, Headset, LoaderCircle, RotateCcw, Send, TriangleAlert, UsersRound } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { simulate, type Effect, type SimState } from "@/lib/attendance/api"
import type { Definition } from "@/lib/attendance/catalog"
import { cn } from "@/lib/utils"

type Line =
  | { kind: "in"; text: string }
  | { kind: "out"; text: string; options?: string[] }
  | { kind: "event"; icon: "transfer" | "crm" | "notify" | "warning" | "timeout"; text: string }

const stageLabels: Record<string, string> = { new: "Novo", contacted: "Em contato", qualified: "Qualificado", opportunity: "Oportunidade", won: "Ganho", lost: "Perdido" }

/** A test conversation with the flow being edited: the admin plays the customer; nothing is stored or sent. */
export function FlowSimulator({ definition, onLive }: { definition: Definition; onLive: (nodeId: string) => void }) {
  const [lines, setLines] = useState<Line[]>([])
  const [state, setState] = useState<SimState | null>(null)
  const [text, setText] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const endRef = useRef<HTMLDivElement>(null)
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }) }, [lines, busy])

  const history = (): { direction: "inbound" | "outbound"; body: string }[] =>
    lines.flatMap((line) => line.kind === "event" ? [] : [{ direction: line.kind === "in" ? "inbound" as const : "outbound" as const, body: line.text }])

  function show(effects: Effect[]): Line[] {
    return effects.map((effect): Line => {
      if (effect.type === "send") return effect.menu ? { kind: "out", text: effect.menu.body, options: effect.menu.options } : { kind: "out", text: effect.text }
      if (effect.type === "transfer") return { kind: "event", icon: "transfer", text: `Transferido para ${effect.queue || "a equipe"}. A equipe recebe: ${effect.summary || "a conversa"}` }
      if (effect.type === "crm") return { kind: "event", icon: "crm", text: `CRM: ${effect.stage ? `etapa ${stageLabels[effect.stage] ?? effect.stage}` : ""}${effect.stage && effect.note ? " · " : ""}${effect.note}` }
      if (effect.type === "notify") return { kind: "event", icon: "notify", text: `Aviso para a equipe: ${effect.text}` }
      return { kind: "event", icon: "warning", text: effect.text }
    })
  }

  async function send(message: string, timeout = false) {
    if (busy || (!timeout && !message.trim())) return
    setBusy(true); setError("")
    const before = history()
    if (!timeout) setLines((current) => [...current, { kind: "in", text: message.trim() }])
    else setLines((current) => [...current, { kind: "event", icon: "timeout", text: "O cliente não respondeu a tempo." }])
    setText("")
    try {
      const result = await simulate({ definition, state, text: timeout ? "" : message.trim(), timeout, history: before, name: "Cliente teste" })
      setState(result.state)
      setLines((current) => [...current, ...show(result.effects)])
      onLive(result.state.status === "waiting" ? String(result.state.node ?? "") : "")
      if (!result.effects.length && !timeout) setLines((current) => [...current, { kind: "event", icon: "warning", text: result.state.status === "handoff" ? "A conversa está com a equipe: o fluxo não responde mais. Recomece para testar de novo." : "Nenhum fluxo respondeu a essa mensagem (confira as palavras-chave do Início)." }])
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível testar agora.")
    }
    setBusy(false)
  }

  function reset() { setLines([]); setState(null); setError(""); onLive("") }

  const waiting = state?.status === "waiting"
  const canTimeout = waiting && Boolean(state?.timeout_at)
  const lastOptions = [...lines].reverse().find((line): line is Extract<Line, { kind: "out" }> => line.kind === "out")?.options
  const icons = { transfer: Headset, crm: UsersRound, notify: BellRing, warning: TriangleAlert, timeout: Clock }

  return <div className="flex h-full min-h-0 flex-col">
    <div className="flex items-center justify-between gap-2 border-b px-4 py-3">
      <div><p className="text-sm font-semibold">Testar como cliente</p><p className="text-xs text-muted-foreground">Usa a versão que está na tela. Nada é enviado nem salvo.</p></div>
      <Button size="sm" variant="ghost" onClick={reset} disabled={busy}><RotateCcw />Recomeçar</Button>
    </div>
    <div className="min-h-0 flex-1 space-y-2 overflow-y-auto bg-[color-mix(in_oklab,var(--background)_92%,#0b3d2e)] p-4" aria-live="polite">
      {!lines.length ? <p className="mx-auto mt-6 max-w-64 text-center text-sm text-muted-foreground">Escreva a primeira mensagem do cliente, por exemplo &quot;oi&quot;.</p> : null}
      {lines.map((line, index) => {
        if (line.kind === "event") { const Icon = icons[line.icon]; return <p key={index} className="mx-auto flex max-w-[92%] items-start gap-2 rounded-lg border border-amber-400/25 bg-amber-400/5 px-3 py-2 text-xs text-amber-100"><Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />{line.text}</p> }
        return <div key={index} className={cn("flex", line.kind === "in" ? "justify-end" : "justify-start")}>
          <div className={cn("max-w-[85%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-sm", line.kind === "in" ? "rounded-br-sm bg-emerald-700 text-white" : "rounded-bl-sm bg-card")}>
            {line.text}
            {line.kind === "out" && line.options ? <ol className="mt-2 space-y-1 border-t border-border/60 pt-2 text-xs text-muted-foreground">{line.options.map((option, at) => <li key={option}>{at + 1}. {option}</li>)}</ol> : null}
          </div>
        </div>
      })}
      {busy ? <p className="flex items-center gap-2 text-xs text-muted-foreground"><LoaderCircle className="size-3.5 animate-spin" />Respondendo…</p> : null}
      <div ref={endRef} />
    </div>
    {error ? <p role="alert" className="border-t bg-destructive/10 px-4 py-2 text-xs text-destructive">{error}</p> : null}
    {lastOptions && waiting ? <div className="flex flex-wrap gap-2 border-t px-4 py-2" aria-label="Tocar numa opção">
      {lastOptions.map((option) => <button key={option} type="button" disabled={busy} onClick={() => void send(option)} className="rounded-full border border-emerald-400/40 px-3 py-1 text-xs text-emerald-200 hover:bg-emerald-400/10">{option}</button>)}
    </div> : null}
    <form className="flex items-center gap-2 border-t p-3" onSubmit={(event) => { event.preventDefault(); void send(text) }}>
      <Input value={text} onChange={(event) => setText(event.target.value)} placeholder="Mensagem do cliente…" maxLength={2000} aria-label="Mensagem do cliente" disabled={busy} />
      <Button type="submit" size="icon" aria-label="Enviar" disabled={busy || !text.trim()}><Send /></Button>
    </form>
    {canTimeout ? <div className="border-t px-3 pb-3"><Button type="button" variant="outline" size="sm" className="w-full" disabled={busy} onClick={() => void send("", true)}><Clock />Simular: cliente não respondeu</Button></div> : null}
  </div>
}
