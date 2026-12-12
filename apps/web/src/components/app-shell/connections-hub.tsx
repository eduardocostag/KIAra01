"use client"

import Link from "next/link"
import { useEffect, useState } from "react"
import { CalendarCheck2, Camera, Clapperboard, LoaderCircle, Megaphone, MessageCircle, MousePointerClick, type LucideIcon } from "lucide-react"
import { useKiaraAds } from "@/components/marketing/chrome-ads-setup"
import { Button } from "@/components/ui/button"
import { connectGoogleCalendar, useCalendarStatus } from "@/components/app-shell/google-agenda"
import { cn } from "@/lib/utils"

type Row = { id: string; icon: LucideIcon; name: string; hint: string; connected: boolean | null; href?: string; onConnect?: () => Promise<void> }

async function connectedAt(path: string, key = "connected"): Promise<boolean> {
  const response = await fetch(path, { cache: "no-store" })
  if (!response.ok) return false
  const body = await response.json().catch(() => null)
  return Boolean(body?.[key])
}

/** Conexões: every integration in one list, each with its status and one button. The heavy lifting stays in each module. */
export function ConnectionsHub({ hasWhatsApp, hasMarketing }: { hasWhatsApp: boolean; hasMarketing: boolean }) {
  const [calendar] = useCalendarStatus()
  const kiaraAds = useKiaraAds()
  const [state, setState] = useState<Record<string, boolean | null>>({ whatsapp: null, meta: null, tiktok: null, ads: null })
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")

  useEffect(() => {
    let alive = true
    const load = (id: string, path: string) => connectedAt(path).catch(() => false).then((value) => { if (alive) setState((current) => ({ ...current, [id]: value })) })
    if (hasWhatsApp) void load("whatsapp", "/api/whatsapp-official/status")
    if (hasMarketing) { void load("meta", "/api/marketing/social"); void load("tiktok", "/api/marketing/tiktok"); void load("ads", "/api/marketing/ads/google") }
    return () => { alive = false }
  }, [hasWhatsApp, hasMarketing])

  const rows: Row[] = [
    ...(hasWhatsApp ? [{ id: "whatsapp", icon: MessageCircle, name: "WhatsApp oficial", hint: "A Kiara atende e responde pelo número da empresa.", connected: state.whatsapp, href: "/app/whatsapp/config" }] : []),
    ...(hasWhatsApp && calendar && (calendar.available || calendar.connected) ? [{ id: "calendar", icon: CalendarCheck2, name: "Google Agenda", hint: "Horários livres na conversa e agendamento sozinha.",
      connected: calendar.connected, href: calendar.connected ? "/app/settings?aba=atendimento" : undefined, onConnect: connectGoogleCalendar }] : []),
    ...(hasMarketing ? [
      { id: "meta", icon: Camera, name: "Instagram e Facebook", hint: "Postar, medir e anunciar no WhatsApp.", connected: state.meta, href: "/app/marketing/integracoes" },
      { id: "tiktok", icon: Clapperboard, name: "TikTok", hint: "A Kiara posta seus vídeos no horário.", connected: state.tiktok, href: "/app/marketing/integracoes" },
      { id: "chrome-ads", icon: MousePointerClick, name: "Anúncios pelo Chrome", hint: "Os especialistas da Kiara montam Google Ads e Meta ao vivo, ao lado.",
        connected: kiaraAds.ready ? kiaraAds.installed : null, href: "/app/marketing/anuncios/chrome" },
      { id: "ads", icon: Megaphone, name: "Google Ads", hint: "Campanhas e resultados no relatório.", connected: state.ads, href: "/app/marketing/integracoes" },
    ] : []),
  ]

  async function connect(row: Row) {
    if (!row.onConnect) return
    setBusy(row.id); setError("")
    try { await row.onConnect() } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível abrir a conexão."); setBusy("") }
  }

  if (!rows.length) return <p className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">Nenhuma conexão disponível no seu plano.</p>
  return <div className="space-y-3">
    <div>
      <h2 className="text-lg font-semibold">Conexões</h2>
      <p className="text-sm text-muted-foreground">Um clique em cada uma: a janela oficial abre e você só escolhe a conta.</p>
    </div>
    <ul className="divide-y rounded-2xl border bg-card">
      {rows.map((row) => {
        const Icon = row.icon
        return <li key={row.id} className="flex items-center gap-3 p-4">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary"><Icon className="size-5" aria-hidden="true" /></span>
          <div className="min-w-0 flex-1">
            <p className="flex flex-wrap items-center gap-2 font-medium">{row.name}
              {row.connected === null ? <LoaderCircle className="size-3.5 animate-spin text-muted-foreground" aria-label="Verificando" />
                : <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-normal", row.connected ? "bg-emerald-400/15 text-emerald-300" : "bg-muted text-muted-foreground")}>{row.connected ? "Conectado" : "Não conectado"}</span>}
            </p>
            <p className="text-xs text-muted-foreground">{row.hint}</p>
          </div>
          {!row.connected && row.onConnect ? <Button size="sm" disabled={busy === row.id} onClick={() => void connect(row)}>{busy === row.id ? <LoaderCircle className="animate-spin" /> : null}Conectar</Button>
            : row.href ? <Button asChild size="sm" variant={row.connected ? "outline" : "default"}><Link href={row.href}>{row.connected ? "Ver" : "Conectar"}</Link></Button> : null}
        </li>
      })}
    </ul>
    {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
  </div>
}
