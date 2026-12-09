import type { Metadata } from "next"
import { ProposalPage } from "@/components/closer/proposal-page"
import { APPROVAL_TOKEN, publicKiaraApi } from "@/lib/api/public-client"
import type { PublicProposal } from "@/lib/closer"

// A private link sent to one customer: never indexed, never cached.
export const metadata: Metadata = { title: "Proposta", robots: { index: false, follow: false }, referrer: "no-referrer" }
export const dynamic = "force-dynamic"

export default async function ProposalRoute({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params
  let proposal: PublicProposal | null = null
  if (APPROVAL_TOKEN.test(token)) {
    const response = await publicKiaraApi(`/v1/public/proposals/${token}`)
    if (response.ok) proposal = await response.json().catch(() => null)
  }
  if (!proposal) return <main className="grid min-h-dvh place-items-center bg-white px-6 text-center text-neutral-700">
    <div><h1 className="text-xl font-semibold">Proposta indisponível</h1><p className="mt-2 text-sm">Este link não existe ou foi removido.</p></div>
  </main>
  return <ProposalPage proposal={proposal} token={token} />
}
