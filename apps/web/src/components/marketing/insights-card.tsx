"use client"

import Link from "next/link"
import { useCallback, useEffect, useState } from "react"
import { Lightbulb, LoaderCircle, Megaphone, RefreshCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { Insights } from "@/lib/marketing"

const number = new Intl.NumberFormat("pt-BR")

/** What Kiara measured on the brand's posts and learned from them; the next calendar already uses it. */
export function InsightsCard({ clientId }: { clientId: string }) {
  const [data, setData] = useState<Insights | null>(null)
  const [busy, setBusy] = useState(false)

  const fetchInsights = useCallback(async (sync: boolean) => {
    setBusy(true)
    try {
      const response = await fetch(`/api/marketing/clients/${clientId}/insights${sync ? "/sync" : ""}`, { method: sync ? "POST" : "GET", cache: "no-store" })
      if (response.ok) setData(await response.json())
    } finally { setBusy(false) }
  }, [clientId])

  // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
  useEffect(() => { void fetchInsights(false) }, [fetchInsights])

  if (!data || !data.connected) return null
  const top = data.posts.slice().sort((a, b) => b.interactions - a.interactions).slice(0, 3)

  return <section data-tour="insights" className="rounded-2xl border bg-card/60 p-4">
    <div className="flex items-center gap-2">
      <h2 className="flex flex-1 items-center gap-2 text-sm font-semibold"><Lightbulb className="size-4 text-primary" aria-hidden="true" />O que funcionou</h2>
      <Button size="sm" variant="ghost" onClick={() => void fetchInsights(true)} disabled={busy} aria-label="Medir agora">
        {busy ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}</Button>
    </div>
    <p className="mt-1 text-xs text-muted-foreground">
      {number.format(data.reach_60d)} pessoas alcançadas em 60 dias
      {data.followers != null ? ` · ${number.format(data.followers)} seguidores` : ""}
      {data.followers_gained_30d ? ` (${data.followers_gained_30d > 0 ? "+" : ""}${number.format(data.followers_gained_30d)} no mês)` : ""}
    </p>
    {data.lessons.length
      ? <ul className="mt-3 space-y-1 text-sm">{data.lessons.map((line) => <li key={line}>• {line}</li>)}</ul>
      : <p className="mt-3 text-sm text-muted-foreground">Com mais alguns posts publicados, a Kiara mostra aqui o que dá mais resultado e usa isso no próximo calendário.</p>}
    {top.length ? <ol className="mt-3 grid gap-2 sm:grid-cols-3">{top.map((post) => <li key={post.id} className="rounded-xl border px-3 py-2">
      <p className="truncate text-sm font-medium">{post.title}</p>
      <p className="text-xs text-muted-foreground">{number.format(post.reach)} alcance · {number.format(post.interactions)} interações</p>
    </li>)}</ol> : null}
    {data.lessons.length ? <Button size="sm" variant="outline" className="mt-3" asChild>
      <Link href="/app/marketing/anuncios"><Megaphone />Transformar em anúncio no WhatsApp</Link></Button> : null}
  </section>
}
