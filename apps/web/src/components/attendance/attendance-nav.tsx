"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { useSyncExternalStore } from "react"
import { Activity, Cable, Clock3, Inbox, ListChecks, MessagesSquare, Workflow } from "lucide-react"
import { cn } from "@/lib/utils"

function subscribe(listener: () => void) {
  window.addEventListener("hashchange", listener)
  return () => window.removeEventListener("hashchange", listener)
}

/** Sidebar of KIARA Automation: WhatsApp service flows and CRM routines. The inbox and the connection live in KIARA WhatsApp. */
export function AttendanceNav({ hasWhatsApp, onNavigate }: { hasWhatsApp: boolean; onNavigate?: () => void }) {
  const pathname = usePathname()
  const hash = useSyncExternalStore(subscribe, () => window.location.hash, () => "")
  const home = pathname === "/app/atendimento"
  const items = [
    { href: "/app/atendimento", label: "Fluxos de atendimento", icon: MessagesSquare, active: (home && (!hash || hash === "#fluxos")) || pathname.startsWith("/app/atendimento/") },
    { href: "/app/atendimento#atendimentos", label: "Atendimentos", icon: Activity, active: home && hash === "#atendimentos" },
    { href: "/app/atendimento#filas", label: "Filas e horários", icon: Clock3, active: home && hash === "#filas" },
    { href: "/app/automation", label: "Rotinas do CRM", icon: ListChecks, active: pathname === "/app/automation" || pathname.startsWith("/app/automation/") },
  ]
  const link = "flex min-h-11 items-center gap-3 rounded-xl px-3 text-[13px] font-medium transition-colors"
  return <nav aria-label="Navegação do KIARA Automation" className="space-y-1">
    <div className="mb-4 flex items-center gap-2 rounded-xl border border-sky-400/20 bg-sky-400/5 px-3 py-3 text-sm font-semibold text-sky-200"><Workflow className="size-4" aria-hidden="true" />KIARA Automation</div>
    {items.map(({ href, label, icon: Icon, active }) => <Link key={href} href={href} onClick={onNavigate} aria-current={active ? "page" : undefined}
      className={cn(link, active ? "bg-sidebar-accent text-sidebar-accent-foreground" : "text-sidebar-foreground/65 hover:bg-sidebar-foreground/5 hover:text-sidebar-foreground")}>
      <Icon className="size-[18px]" aria-hidden="true" />{label}
    </Link>)}
    {hasWhatsApp ? <>
      <p className="px-3 pb-1 pt-5 text-[10px] font-semibold uppercase tracking-[.16em] text-sidebar-foreground/45">No KIARA WhatsApp</p>
      <Link href="/app/inbox" onClick={onNavigate} className={cn(link, "text-sidebar-foreground/65 hover:bg-sidebar-foreground/5 hover:text-sidebar-foreground")}><Inbox className="size-[18px]" aria-hidden="true" />Caixa de entrada</Link>
      <Link href="/app/whatsapp#conexao" onClick={onNavigate} className={cn(link, "text-sidebar-foreground/65 hover:bg-sidebar-foreground/5 hover:text-sidebar-foreground")}><Cable className="size-[18px]" aria-hidden="true" />Conexão do WhatsApp</Link>
    </> : null}
  </nav>
}
