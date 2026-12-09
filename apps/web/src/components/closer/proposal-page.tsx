"use client"

import { useEffect } from "react"
import type { PublicProposal } from "@/lib/closer"

/** "R$ 1.500,00" → 1500; null when the price is not a plain amount. */
function amount(price: string): number | null {
  const match = price.trim().match(/^R\$\s*([\d.]+(?:,\d{1,2})?)$/i)
  return match ? Number(match[1].replace(/\./g, "").replace(",", ".")) : null
}

/** The proposal a customer opens from WhatsApp: a clean page in the company's name. */
export function ProposalPage({ proposal, token }: { proposal: PublicProposal; token: string }) {
  // Counted by the page itself: link previews never run scripts, so they never count as the customer.
  useEffect(() => {
    const timer = setTimeout(() => { void fetch(`/api/public/proposta/${token}/seen`, { method: "POST" }).catch(() => null) }, 2500)
    return () => clearTimeout(timer)
  }, [token])
  const values = proposal.items.map((item) => amount(item.price))
  const total = proposal.items.length > 1 && values.every((value) => value !== null)
    ? (values as number[]).reduce((sum, value) => sum + value, 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" }) : ""
  const date = new Date().toLocaleDateString("pt-BR", { day: "2-digit", month: "long", year: "numeric" })

  return <main className="min-h-dvh bg-neutral-50 px-4 py-8 text-neutral-900 sm:py-14">
    <article className="mx-auto max-w-2xl rounded-2xl bg-white p-6 shadow-sm ring-1 ring-neutral-200 sm:p-10">
      <header className="flex items-start justify-between gap-4 border-b border-neutral-200 pb-5">
        <span className="text-lg font-bold tracking-tight">{proposal.company || "Proposta"}</span>
        <span className="text-sm text-neutral-500">{date}</span>
      </header>
      <h1 className="mt-6 text-2xl font-extrabold leading-tight tracking-tight sm:text-3xl">{proposal.title}</h1>
      {proposal.lead ? <p className="mt-1 text-sm text-neutral-500">Para {proposal.lead}</p> : null}
      {proposal.intro ? <p className="mt-5 whitespace-pre-line leading-relaxed text-neutral-700">{proposal.intro}</p> : null}
      {proposal.items.length ? <ul className="mt-6 divide-y divide-neutral-200 overflow-hidden rounded-xl ring-1 ring-neutral-200">
        {proposal.items.map((item, index) => <li key={index} className="flex items-start justify-between gap-4 p-4">
          <div><p className="font-semibold">{item.name}</p>{item.description ? <p className="mt-0.5 text-sm text-neutral-500">{item.description}</p> : null}</div>
          {item.price ? <span className="shrink-0 font-semibold tabular-nums">{item.price}</span> : null}
        </li>)}
        {total ? <li className="flex justify-between bg-neutral-50 p-4 font-bold"><span>Total</span><span className="tabular-nums">{total}</span></li> : null}
      </ul> : null}
      {proposal.conditions ? <div className="mt-6 rounded-xl bg-neutral-50 p-4 text-sm"><p className="font-semibold">Condições</p><p className="mt-1 text-neutral-700">{proposal.conditions}</p></div> : null}
      {proposal.closing ? <p className="mt-6 font-medium">{proposal.closing}</p> : null}
      {proposal.sender ? <p className="mt-8 text-sm text-neutral-500">{proposal.sender}{proposal.company ? ` · ${proposal.company}` : ""}</p> : null}
      <p className="mt-8 text-center text-xs text-neutral-400">Para aceitar ou tirar dúvidas, responda na conversa do WhatsApp.</p>
    </article>
  </main>
}
