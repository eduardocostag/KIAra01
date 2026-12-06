import type { Metadata } from "next"
import Link from "next/link"
import { ArrowLeft } from "lucide-react"
import { PrintButton, PrintOnly, ReportPrintStyles } from "@/components/marketing/report-print"
import { ReportView } from "@/components/marketing/report-view"
import { APPROVAL_TOKEN, ITEM_ID, publicKiaraApi } from "@/lib/api/public-client"
import type { Report } from "@/lib/marketing"

// Same private-link rules as the approval page: never indexed, never cached, no referrer.
export const metadata: Metadata = { title: "Relatório mensal", robots: { index: false, follow: false }, referrer: "no-referrer" }
export const dynamic = "force-dynamic"

type PublicReport = Report & { client_name?: string; agency?: string }

export default async function PublicReportPage({ params }: { params: Promise<{ token: string; id: string }> }) {
  const { token, id } = await params
  let report: PublicReport | null = null
  let problem = "Este relatório não existe ou não está mais disponível."
  if (APPROVAL_TOKEN.test(token) && ITEM_ID.test(id)) {
    const response = await publicKiaraApi(`/v1/public/marketing/approvals/${token}/reports/${id}`)
    const body = await response.json().catch(() => null)
    if (response.ok && body?.report) report = body.report as PublicReport
    else if (response.status !== 404) problem = body?.error?.message || "Não foi possível abrir o relatório agora. Tente de novo em instantes."
  }
  return <main className="min-h-dvh bg-zinc-100 px-3 pb-16 pt-[calc(env(safe-area-inset-top)+1.25rem)] text-zinc-900 sm:px-8 print:bg-white print:p-0">
    <ReportPrintStyles />
    <div className="mx-auto mb-4 flex w-full max-w-3xl items-center gap-2 print:hidden">
      <Link href={`/aprovar/${token}`} className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm text-zinc-600 hover:bg-zinc-200"><ArrowLeft className="size-4" aria-hidden="true" />Aprovações</Link>
      {report ? <PrintButton className="ml-auto" /> : null}
    </div>
    {report ? <>
      <ReportView report={report} clientName={report.client_name ?? ""} agency={report.agency} />
      <PrintOnly><ReportView report={report} clientName={report.client_name ?? ""} agency={report.agency} /></PrintOnly>
    </>
      : <div className="mx-auto mt-20 max-w-md rounded-3xl bg-white p-8 text-center shadow">
        <h1 className="text-xl font-semibold">Relatório indisponível</h1>
        <p className="mt-2 text-sm text-zinc-500">{problem}</p>
      </div>}
  </main>
}
