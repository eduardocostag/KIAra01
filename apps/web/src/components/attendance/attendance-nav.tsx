"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { useSyncExternalStore } from "react"
import { Activity, ArrowLeft, Clock3, MessageCircle, MessagesSquare } from "lucide-react"
import { cn } from "@/lib/utils"

function subscribe(listener: () => void) {
  window.addEventListener("hashchange", listener)
  return () => window.removeEventListener("hashchange", listener)
}

/** Sidebar of the automatic service pages, part of KIARA WhatsApp (KIARA Automation was split on 2026-12-07). */
export function AttendanceNav({ onNavigate }: { hasWhatsApp?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname()
  const hash = useSyncExternalStore(subscribe, () => window.location.hash, () => "")
  const home = pathname === "/app/atendimento"
  const items = [
    { href: "/app/atendimento", label: "Fluxos", icon: MessagesSquare, active: (home && (!hash || hash === "#fluxos")) || pathname.startsWith("/app/atendimento/") },
    { href: "/app/atendimento#atendimentos", label: "Em andamento", icon: Activity, active: home && hash === "#atendimentos" },
    { href: "/app/atendimento#filas", label: "Filas e horários", icon: Clock3, active: home && hash === "#filas" },
  ]
  const link = "flex min-h-11 items-center gap-3 rounded-xl px-3 text-[13px] font-medium transition-colors"
  return <nav aria-label="Atendimento automático" className="space-y-1">
    <div className="mb-4 flex items-center gap-2 rounded-xl border border-emerald-400/15 bg-emerald-400/5 px-3 py-3 text-sm font-semibold text-emerald-300"><MessageCircle className="size-4" aria-hidden="true" />Atendimento automático</div>
    {items.map(({ href, label, icon: Icon, active }) => <Link key={href} href={href} onClick={onNavigate} aria-current={active ? "page" : undefined}
      className={cn(link, active ? "bg-sidebar-accent text-sidebar-accent-foreground" : "text-sidebar-foreground/65 hover:bg-sidebar-foreground/5 hover:text-sidebar-foreground")}>
      <Icon className="size-[18px]" aria-hidden="true" />{label}
    </Link>)}
    <Link href="/app/whatsapp" onClick={onNavigate} className={cn(link, "mt-4 text-sidebar-foreground/65 hover:bg-sidebar-foreground/5 hover:text-sidebar-foreground")}><ArrowLeft className="size-[18px]" aria-hidden="true" />Voltar às conversas</Link>
  </nav>
}
