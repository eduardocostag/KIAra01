"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { growth } from "@/lib/api/growth"
import type { SalesReport } from "@/lib/closer"
import { cn } from "@/lib/utils"

const money = (cents: number) => new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0, ...(cents >= 100_000_000 ? { notation: "compact" } : {}) }).format(cents / 100)
const tone = (chance: number) => chance >= 60 ? "bg-emerald-400/15 text-emerald-300" : chance >= 30 ? "bg-amber-400/15 text-amber-300" : "bg-white/[.06] text-muted-foreground"

/** Kiara Closer: how much should come in this month, the deals most likely to close and why sales were lost. */
export function ForecastPanel() {
  const [data, setData] = useState<SalesReport | null>(null)
  useEffect(() => { growth<SalesReport>("deals/report").then(setData).catch(() => null) }, [])
  if (!data || (!data.deals.length && !data.won && !data.lost)) return null
  const reasonsTotal = data.loss_reasons.reduce((sum, item) => sum + item.total, 0)

  return <section aria-labelledby="forecast-title" className="kiara-soft-panel rounded-2xl border p-5 sm:p-7">
    <h2 id="forecast-title" className="text-[13px] font-medium uppercase tracking-[.14em] text-muted-foreground">Previsão de vendas</h2>
    <div className="mt-5 flex flex-wrap items-end gap-x-10 gap-y-4">
      <div>
        <p className="text-[40px] font-semibold leading-none tracking-[-.04em] tabular-nums">{money(data.forecast_cents)}</p>
        <p className="mt-2 text-sm text-muted-foreground">devem entrar dos negócios abertos{data.estimated ? " (alguns pelo valor médio)" : ""}</p>
      </div>
      <dl className="flex flex-wrap gap-8 pb-1 text-sm">
        <div><dt className="text-muted-foreground">Vendido no mês</dt><dd className="mt-0.5 text-lg font-medium tabular-nums">{money(data.month_won_cents)}</dd></div>
        <div><dt className="text-muted-foreground">Fechamento ({data.days}d)</dt><dd className="mt-0.5 text-lg font-medium tabular-nums">{data.win_rate === null ? "—" : `${data.win_rate}%`}</dd></div>
        {data.average_days_to_win !== null ? <div><dt className="text-muted-foreground">Tempo até fechar</dt><dd className="mt-0.5 text-lg font-medium tabular-nums">{data.average_days_to_win} {data.average_days_to_win === 1 ? "dia" : "dias"}</dd></div> : null}
      </dl>
    </div>

    {data.deals.length ? <ul className="mt-6 divide-y divide-white/[.06] border-t border-white/[.06]" aria-label="Negócios com mais chance">{data.deals.slice(0, 5).map((deal) => <li key={deal.id} className="flex items-center gap-3 py-2.5 text-sm">
      <span className={cn("w-12 shrink-0 rounded-md py-0.5 text-center text-xs font-semibold tabular-nums", tone(deal.chance))} title={deal.reasons.join(" · ")}>{deal.chance}%</span>
      <Link href="/app/pipeline" className="min-w-0 flex-1 truncate hover:underline">{deal.name}</Link>
      <span className="hidden min-w-0 flex-1 truncate text-xs text-muted-foreground sm:block">{deal.reasons[0] ?? ""}</span>
      <span className="shrink-0 tabular-nums text-muted-foreground">{money(deal.value_cents)}</span>
    </li>)}</ul> : null}

    {reasonsTotal ? <div className="mt-5 text-sm">
      <p className="text-muted-foreground">Por que perdeu ({data.lost} {data.lost === 1 ? "venda" : "vendas"} em {data.days} dias)</p>
      <ul className="mt-2 space-y-1.5">{data.loss_reasons.map((item) => <li key={item.reason} className="flex items-center gap-3">
        <span className="w-40 shrink-0 truncate">{item.label}</span>
        <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[.06]"><span className="block h-full rounded-full bg-rose-400/70" style={{ width: `${(item.total / reasonsTotal) * 100}%` }} /></span>
        <span className="w-6 text-right tabular-nums text-muted-foreground">{item.total}</span>
      </li>)}</ul>
    </div> : null}
  </section>
}
