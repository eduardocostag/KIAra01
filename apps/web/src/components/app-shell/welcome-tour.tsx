"use client"

import { useEffect, useRef, useState } from "react"
import type { ModuleKey } from "@/lib/modules"
import Link from "next/link"
import { Play } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { KiaraOrb } from "@/components/brand/kiara-orb"

/** First visit: Kiara offers her live demonstration (voice, real screens). Shown once per person and browser, never forced. */
/** `modules`: the account's modules; the demonstration is about prospecting, so it only shows with KIARA Leads. */
export function WelcomeTour({ userId, modules }: { userId: string; modules: readonly ModuleKey[] }) {
  const key = `kiara-welcome:v1:${userId}`
  const [open, setOpen] = useState(false)

  useEffect(() => {
    let seen = true
    try { seen = localStorage.getItem(key) === "done" } catch { /* storage blocked: do not insist */ }
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (!seen) setOpen(true)
    const reopen = () => setOpen(true)
    window.addEventListener("kiara:welcome", reopen)
    return () => window.removeEventListener("kiara:welcome", reopen)
  }, [key])

  function close() {
    setOpen(false)
    try { localStorage.setItem(key, "done") } catch { /* optional */ }
  }

  if (!modules.includes("leads")) return null
  return <TourInvite open={open} onClose={close} href="/tour/leads" title="Quer que eu te mostre?"
    text="Eu mesma apresento, nas telas de verdade, como encontro clientes e cuido de cada um até o fechamento." />
}

/** Kiara offering one of her live demonstrations (first visit to a module): one tap to watch, one to skip. */
export function TourInvite({ open, onClose, href, title, text }: { open: boolean; onClose: () => void; href: string; title: string; text: string }) {
  const startRef = useRef<HTMLAnchorElement>(null)
  return <Dialog open={open} onOpenChange={(next) => { if (!next) onClose() }}>
    <DialogContent className="overflow-hidden text-center sm:max-w-md" onOpenAutoFocus={(event) => { event.preventDefault(); startRef.current?.focus() }}>
      <div className="pointer-events-none absolute inset-x-0 top-0 h-40 bg-[radial-gradient(60%_100%_at_50%_0%,rgb(124_77_255/.28),transparent)]" aria-hidden="true" />
      <KiaraOrb size="lg" mood="speaking" className="relative mx-auto mt-2" />
      <p className="relative text-[11px] font-semibold uppercase tracking-[.2em] text-primary">Ao vivo · 2 minutos · com voz</p>
      <DialogTitle className="relative text-2xl">{title}</DialogTitle>
      <DialogDescription className="relative">{text}</DialogDescription>
      <div className="relative mt-2 grid gap-2">
        <Button asChild size="lg" onClick={onClose}><Link ref={startRef} href={href}><Play />Ver a Kiara ao vivo</Link></Button>
        <Button type="button" variant="ghost" onClick={onClose}>Agora não</Button>
      </div>
    </DialogContent>
  </Dialog>
}

/** Small link to see the tour again. */
export function WelcomeTourLink({ className }: { className?: string }) {
  return <button type="button" onClick={() => window.dispatchEvent(new Event("kiara:welcome"))} className={className}>Ver a Kiara ao vivo</button>
}
