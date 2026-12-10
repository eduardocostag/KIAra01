"use client"

import Link from "next/link"
import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import { LoaderCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { InboxConversationDTO } from "@/lib/api/inbox-contract"

type Status = { meta_connected: boolean; channels: { id: string; kind: string; name: string }[] }

const failure = async (response: Response, fallback: string) => {
  const body = await response.json().catch(() => null) as { error?: { message?: string } } | null
  return body?.error?.message || fallback
}

/** Instagram/Facebook tab with nothing linked yet: one click turns the Direct and the Messenger on. */
export function MetaChannelsBanner({ canSend }: { canSend: boolean }) {
  const router = useRouter()
  const [status, setStatus] = useState<Status | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    const controller = new AbortController()
    fetch("/api/inbox/meta-channels", { signal: controller.signal }).then((response) => response.ok ? response.json() : null)
      .then((body) => { if (body && !controller.signal.aborted) setStatus(body as Status) }).catch(() => {})
    return () => controller.abort()
  }, [])

  if (!status || status.channels.length) return null

  async function activate() {
    setBusy(true); setError("")
    try {
      const response = await fetch("/api/inbox/meta-channels", { method: "POST", signal: AbortSignal.timeout(60_000) })
      if (!response.ok) { setError(await failure(response, "Não foi possível ligar agora.")); return }
      setStatus(await response.json() as Status)
      router.refresh()
    } catch { setError("Não foi possível ligar agora.") } finally { setBusy(false) }
  }

  return <div className="mx-1 space-y-2 rounded-lg bg-sidebar-foreground/5 p-3 text-xs">
    <p className="text-sidebar-foreground/75">Receba o Direct e o Messenger aqui, junto com o WhatsApp.</p>
    {status.meta_connected
      ? <Button type="button" size="sm" className="w-full" disabled={busy || !canSend} onClick={() => void activate()}>{busy ? <LoaderCircle className="animate-spin" /> : null}Ligar Instagram e Facebook</Button>
      : <Button asChild size="sm" variant="outline" className="w-full"><Link href="/app/marketing/integracoes">Conectar com a Meta</Link></Button>}
    {error ? <p role="alert" className="text-destructive">{error}</p> : null}
  </div>
}

/** The same person on other channels (chips) and, when Kiara could not tell, joining by hand. */
export function SamePerson({ active, conversations, onOpen }: { active: InboxConversationDTO; conversations: readonly InboxConversationDTO[]; onOpen: (id: string) => void }) {
  const router = useRouter()
  const [target, setTarget] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  if (!active.consumerId) return null
  const same = conversations.filter((item) => item.id !== active.id && item.consumerId === active.consumerId)
  const others = new Map<string, InboxConversationDTO>()
  for (const item of conversations) if (item.consumerId && item.consumerId !== active.consumerId && !others.has(item.consumerId)) others.set(item.consumerId, item)

  async function join() {
    setBusy(true); setError("")
    try {
      const response = await fetch(`/api/inbox/${encodeURIComponent(active.id)}/join`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ consumer_id: target }), signal: AbortSignal.timeout(20_000) })
      if (!response.ok) { setError(await failure(response, "Não foi possível juntar.")); return }
      setTarget(""); router.refresh()
    } catch { setError("Não foi possível juntar.") } finally { setBusy(false) }
  }

  return <div className="space-y-2">
    {same.length ? <div><p className="font-medium">Também fala por</p><div className="mt-1 flex flex-wrap gap-1.5">{same.map((item) =>
      <Button key={item.id} type="button" size="sm" variant="outline" onClick={() => onOpen(item.id)}>{item.channel.startsWith("whatsapp") ? "WhatsApp" : item.channel === "instagram" ? "Instagram" : item.channel === "facebook" ? "Facebook" : item.channel}</Button>)}</div></div> : null}
    {others.size ? <details><summary className="cursor-pointer text-muted-foreground">É a mesma pessoa de outra conversa?</summary>
      <div className="mt-2 flex gap-2">
        <select aria-label="Juntar com" value={target} onChange={(event) => setTarget(event.target.value)} className="h-9 min-w-0 flex-1 rounded-md border bg-background px-2 text-sm">
          <option value="">Escolha o contato</option>
          {[...others.values()].map((item) => <option key={item.consumerId} value={item.consumerId}>{item.name} · {item.handle}</option>)}
        </select>
        <Button type="button" size="sm" disabled={!target || busy} onClick={() => void join()}>Juntar</Button>
      </div>
      {error ? <p role="alert" className="mt-1 text-destructive">{error}</p> : null}
    </details> : null}
  </div>
}
