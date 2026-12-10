"use client"

import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { useEffect, useState } from "react"
import { ArrowLeft, ArrowRight, Blocks, Building2, Cable, CircleHelp, Clock3, FileBarChart, Headset, Inbox, ListChecks, Megaphone, MessageCircle, MessagesSquare, Play, ScanLine, Search, SlidersHorizontal, Sparkles, UsersRound, Workflow, type LucideIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { guideForPath } from "@/lib/module-guides"
import { TourInvite } from "@/components/app-shell/welcome-tour"
import { cn } from "@/lib/utils"

const icons: Record<string, LucideIcon> = { Blocks, Building2, Cable, Clock3, FileBarChart, Headset, Inbox, ListChecks, Megaphone, MessageCircle, MessagesSquare, Play, ScanLine, Search, SlidersHorizontal, Sparkles, UsersRound, Workflow }
const OPEN_EVENT = "kiara:guide"
/** Modules whose "Como funciona" is Kiara's live demonstration (guide id → tour page) and the first-visit invite. */
const LIVE_TOURS: Record<string, string> = { leads: "/tour/leads", whatsapp: "/tour/whatsapp", automation: "/tour/whatsapp", marketing: "/tour/marketing" }
const INVITES: Record<string, { title: string; text: string }> = {
  "/tour/settings": { title: "Quer me ensinar sobre a sua empresa?", text: "Eu mostro, em dois minutos, o que você me conta aqui, como eu uso isso e como me instalar no seu celular." },
  "/tour/marketing": { title: "Quer ver eu cuidando do seu marketing?", text: "Eu mostro, nas telas de verdade, como planejo o mês, escrevo os posts e publico por você." },
  "/tour/whatsapp": { title: "Quer me ver atendendo?", text: "Eu mesma mostro, nas telas de verdade, como atendo seus clientes no WhatsApp e passo para você o que precisa de você." },
}

/** Opens the current module's guide (from any "Como funciona" button). */
export function openModuleGuide() {
  window.dispatchEvent(new Event(OPEN_EVENT))
}

export function ModuleGuideButton({ className, label = "Como funciona" }: { className?: string; label?: string }) {
  return <button type="button" onClick={openModuleGuide} className={className}><CircleHelp className="size-4" aria-hidden="true" />{label}</button>
}

/** The module's "Como funciona" guide: opens by itself the first time a person enters the module, then from the button. */
export function ModuleGuide({ userId, previewPath }: { userId: string; /** Development preview: show the guide of this path. */ previewPath?: string }) {
  const currentPath = usePathname()
  const pathname = previewPath ?? currentPath
  const guide = guideForPath(pathname)
  const [openId, setOpenId] = useState("")
  const [step, setStep] = useState(0)
  const key = guide ? `kiara-guide:v1:${userId}:${guide.id}` : ""
  const router = useRouter()
  // Configurações has no guide of its own: only the invite to its demonstration.
  const tour = pathname === "/app/settings" ? "/tour/settings" : guide ? LIVE_TOURS[guide.id] : undefined
  // One invite per demonstration (WhatsApp and its automatic answers share one).
  const inviteKey = tour ? `kiara-guide:v1:${userId}:${tour}` : ""
  const [invite, setInvite] = useState(false)

  useEffect(() => {
    if (!guide && !tour) return
    // Modules with a live demonstration offer it instead of the guide; KIARA Leads is offered on the home screen.
    const storeKey = tour ? inviteKey : key
    if (tour && !INVITES[tour]) return
    let seen = true
    try { seen = localStorage.getItem(storeKey) === "done" } catch { /* storage blocked: do not insist */ }
    if (seen) return
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first visit to a module opens its guide once
    if (tour) setInvite(true)
    else if (guide) { setStep(0); setOpenId(guide.id) }
  }, [guide, key, tour, inviteKey])

  useEffect(() => {
    const reopen = () => {
      const current = guideForPath(window.location.pathname)
      if (!current) return
      if (LIVE_TOURS[current.id]) { router.push(LIVE_TOURS[current.id]); return }
      setStep(0); setOpenId(current.id)
    }
    window.addEventListener(OPEN_EVENT, reopen)
    return () => window.removeEventListener(OPEN_EVENT, reopen)
  }, [router])

  function close() {
    setOpenId("")
    try { localStorage.setItem(key, "done") } catch { /* optional */ }
  }

  if (invite && tour && INVITES[tour]) return <TourInvite open href={tour} {...INVITES[tour]}
    onClose={() => { setInvite(false); try { localStorage.setItem(inviteKey, "done") } catch { /* optional */ } }} />
  if (!guide || openId !== guide.id) return null
  const current = guide.steps[step]
  const last = step === guide.steps.length - 1
  const Icon = icons[current.icon] ?? CircleHelp

  return <Dialog open onOpenChange={(next) => { if (!next) close() }}>
    <DialogContent className="max-h-[92dvh] overflow-y-auto p-0 sm:max-w-3xl">
      <div className="grid md:grid-cols-[230px_1fr]">
        <nav aria-label="Etapas do guia" className="hidden border-r bg-muted/20 p-4 md:block">
          <p className="mb-3 text-[11px] font-semibold uppercase tracking-[.16em] text-primary">{guide.module}</p>
          <ol className="space-y-1">{guide.steps.map((item, index) => <li key={item.title}>
            <button type="button" onClick={() => setStep(index)} aria-current={index === step ? "step" : undefined}
              className={cn("w-full rounded-lg px-2.5 py-2 text-left text-sm transition-colors", index === step ? "bg-primary/15 font-medium text-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>{item.title}</button>
          </li>)}</ol>
        </nav>
        <div className="flex min-h-[420px] flex-col p-5 sm:p-6">
          <p className="text-[11px] font-semibold uppercase tracking-[.16em] text-primary md:hidden">{guide.module} · {step + 1} de {guide.steps.length}</p>
          {step === 0 ? <p className="mb-4 rounded-xl border border-primary/25 bg-primary/5 p-3 text-sm text-muted-foreground">{guide.intro}</p> : null}
          <div key={step} className="fx-rise flex-1">
            <div className="flex items-start gap-3">
              <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-primary/15 text-primary"><Icon className="size-5" aria-hidden="true" /></span>
              <div className="min-w-0">
                <DialogTitle className="text-xl">{current.title}</DialogTitle>
                <DialogDescription className="mt-1 text-sm">{current.text}</DialogDescription>
              </div>
            </div>
            <ul className="mt-5 space-y-3">{current.points.map((point) => <li key={point} className="flex gap-3 text-sm leading-6">
              <span className="mt-2 size-1.5 shrink-0 rounded-full bg-primary" aria-hidden="true" /><span>{point}</span>
            </li>)}</ul>
            {current.action ? <Button asChild variant="outline" size="sm" className="mt-5"><Link href={current.action.href} onClick={close}>{current.action.label}<ArrowRight /></Link></Button> : null}
          </div>
          <div className="mt-6 flex items-center gap-2 border-t pt-4">
            <div className="flex gap-1.5" aria-hidden="true">{guide.steps.map((_, index) => <span key={index} className={cn("h-1.5 rounded-full transition-all", index === step ? "w-6 bg-primary" : "w-1.5 bg-muted-foreground/30")} />)}</div>
            <div className="ml-auto flex gap-2">
              {step ? <Button type="button" variant="ghost" onClick={() => setStep(step - 1)}><ArrowLeft />Voltar</Button> : <Button type="button" variant="ghost" onClick={close}>Pular</Button>}
              {last ? <Button asChild onClick={close}><Link href={guide.start.href}>{guide.start.label}<ArrowRight /></Link></Button>
                : <Button type="button" onClick={() => setStep(step + 1)}>Próximo<ArrowRight /></Button>}
            </div>
          </div>
        </div>
      </div>
    </DialogContent>
  </Dialog>
}
