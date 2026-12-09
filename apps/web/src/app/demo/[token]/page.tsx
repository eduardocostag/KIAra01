import type { Metadata } from "next"
import { DemoSitePage } from "@/components/demo/demo-site-page"
import { APPROVAL_TOKEN, publicKiaraApi } from "@/lib/api/public-client"
import type { DemoSite } from "@/lib/demo-site"

// A private link sent to one business: never indexed, never cached.
export const metadata: Metadata = { title: "Prévia do site", robots: { index: false, follow: false }, referrer: "no-referrer" }
export const dynamic = "force-dynamic"

export default async function DemoPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params
  let site: DemoSite | null = null
  if (APPROVAL_TOKEN.test(token)) {
    const response = await publicKiaraApi(`/v1/public/demo-sites/${token}`)
    if (response.ok) site = await response.json().catch(() => null)
  }
  if (!site) return <main className="grid min-h-dvh place-items-center bg-white px-6 text-center text-neutral-700">
    <div><h1 className="text-xl font-semibold">Prévia indisponível</h1><p className="mt-2 text-sm">Este link não existe ou foi removido.</p></div>
  </main>
  return <DemoSitePage site={site} token={token} />
}
