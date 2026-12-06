import type { Metadata } from "next"
import { ApprovalPortal, type ApprovalView, type PublishedReport } from "@/components/marketing/approval-portal"
import { APPROVAL_TOKEN, publicKiaraApi } from "@/lib/api/public-client"

// A private link: never indexed, never cached, and the secret does not leak to the sites the client opens from it.
export const metadata: Metadata = { title: "Aprovação de conteúdo", robots: { index: false, follow: false }, referrer: "no-referrer" }
export const dynamic = "force-dynamic"

export default async function ApprovalPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params
  let view: ApprovalView | null = null
  let reports: PublishedReport[] = []
  let problem = "Este link de aprovação não existe ou foi desativado pela agência."
  if (APPROVAL_TOKEN.test(token)) {
    const response = await publicKiaraApi(`/v1/public/marketing/approvals/${token}`)
    const body = await response.json().catch(() => null)
    if (response.ok && body) {
      view = body as ApprovalView
      // Published monthly reports ride along; if that call fails the approvals still open.
      const listed = await publicKiaraApi(`/v1/public/marketing/approvals/${token}/reports`).then((answer) => answer.ok ? answer.json() : null).catch(() => null)
      reports = Array.isArray(listed?.reports) ? listed.reports : []
    }
    else if (response.status !== 404) problem = body?.error?.message || "Não foi possível abrir as aprovações agora. Tente de novo em instantes."
  }
  return <main className="min-h-dvh bg-background px-4 pb-16 pt-[calc(env(safe-area-inset-top)+2rem)] text-foreground sm:px-8">
    <div className="mx-auto w-full max-w-3xl">
      {view ? <ApprovalPortal token={token} initial={view} reports={reports} /> : <div className="mt-20 rounded-3xl border p-8 text-center">
        <h1 className="text-xl font-semibold">Link indisponível</h1>
        <p className="mt-2 text-sm text-muted-foreground">{problem}</p>
      </div>}
      <p className="mt-12 text-center text-xs text-muted-foreground">Aprovação feita com a Kiara</p>
    </div>
  </main>
}
