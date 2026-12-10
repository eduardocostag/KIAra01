"use client"

import { useEffect, useState } from "react"
import { Eye, Handshake } from "lucide-react"
import { growth } from "@/lib/api/growth"
import type { Deal } from "@/lib/closer"

const LABELS = [["need", "Precisa"], ["budget", "Orçamento"], ["decision_maker", "Decide"], ["deadline", "Prazo"]] as const

function when(iso: string): string {
  const date = new Date(iso)
  return date.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })
}

/** What Kiara Closer knows about this negotiation, and whether the lead opened the proposal. Hidden when empty. */
export function DealCard({ entryId, stage, refresh = 0 }: { entryId: string; stage?: string; refresh?: number }) {
  const [deal, setDeal] = useState<Deal | null>(null)
  useEffect(() => {
    let alive = true
    growth<Deal>(`deals/${entryId}`).then((data) => { if (alive) setDeal(data) }).catch(() => null)
    return () => { alive = false }
  }, [entryId, refresh])
  const sheet = deal?.sheet
  const proposal = deal?.proposal
  const odds = deal?.chance
  if (!sheet && !proposal && !(odds && ["qualified", "opportunity"].includes(stage ?? ""))) return null
  const known = sheet ? LABELS.filter(([key]) => sheet[key]) : []
  return <section aria-label="Negociação" className="space-y-2 rounded-lg border p-3 text-sm">
    <p className="flex items-center gap-2 font-medium"><Handshake className="size-4 text-primary" aria-hidden="true" />Negociação
      {odds && odds.chance > 0 && odds.chance < 100 ? <span className="ml-auto rounded-md bg-primary/10 px-1.5 py-0.5 text-xs font-semibold tabular-nums text-primary" title={odds.reasons.join(" · ")}>{odds.chance}% de chance</span> : null}</p>
    {odds && odds.reasons.length > 0 && odds.chance > 0 && odds.chance < 100 ? <p className="text-xs text-muted-foreground">{odds.reasons.join(" · ")}</p> : null}
    {sheet?.summary ? <p className="text-muted-foreground">{sheet.summary}</p> : null}
    {known.length ? <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
      {known.map(([key, label]) => <div key={key} className="contents"><dt className="text-muted-foreground">{label}</dt><dd>{sheet![key]}</dd></div>)}
    </dl> : null}
    {sheet?.objections?.length ? <p><span className="text-muted-foreground">Objeções: </span>{sheet.objections.join("; ")}</p> : null}
    {sheet?.missing?.length ? <p className="text-muted-foreground">Falta saber: {sheet.missing.join(", ").toLowerCase()}</p> : null}
    {sheet?.loss ? <p className="text-destructive">Perdido: {sheet.loss.label}{sheet.loss.detail ? ` (${sheet.loss.detail})` : ""}</p> : null}
    {sheet?.next_step ? <p><span className="text-muted-foreground">Próximo passo: </span>{sheet.next_step}</p> : null}
    {proposal ? <p className="flex items-center gap-1.5 text-muted-foreground"><Eye className="size-3.5" aria-hidden="true" />
      {proposal.last_viewed_at ? `Proposta aberta ${proposal.views}× · última vez ${when(proposal.last_viewed_at)}` : "Proposta enviada, ainda não aberta"}
      {" · "}<a href={proposal.url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">ver</a></p> : null}
  </section>
}
