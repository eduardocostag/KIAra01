import { redirect } from "next/navigation"
import { AdsWorkspace } from "@/components/marketing/ads-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Anúncios · Kiara Marketing" }

export default async function MarketingAdsPage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <AdsWorkspace />
}
