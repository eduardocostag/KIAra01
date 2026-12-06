"use client"

import { useSyncExternalStore, type ReactNode } from "react"
import { createPortal } from "react-dom"
import { Printer } from "lucide-react"
import { cn } from "@/lib/utils"

/** When printing (or "Salvar como PDF"), only the report sheet goes on paper, in A4 with margins. */
export function ReportPrintStyles() {
  return <style>{`@media print {
  @page { size: A4; margin: 14mm; }
  html, body { background: #fff !important; }
  body:has(.report-print-root) > *:not(.report-print-root) { display: none !important; }
  .report-print-root { display: block !important; }
}`}</style>
}

const subscribe = () => () => {}

/** Inside the app the sheet sits in the shell; for printing, a copy goes straight under <body> so nothing else is laid out. */
export function PrintOnly({ children }: { children: ReactNode }) {
  const mounted = useSyncExternalStore(subscribe, () => true, () => false)
  return mounted ? createPortal(<div className="report-print-root hidden">{children}</div>, document.body) : null
}

export function PrintButton({ className }: { className?: string }) {
  return <button type="button" onClick={() => window.print()} className={cn("inline-flex items-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-2 text-sm font-medium text-white hover:bg-zinc-700", className)}>
    <Printer className="size-4" aria-hidden="true" />Salvar PDF / Imprimir
  </button>
}
