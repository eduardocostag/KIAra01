import { redirect } from "next/navigation"
import { CampaignWorkspace } from "@/components/marketing/campaign-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Campanha completa · Kiara Marketing" }

export default async function MarketingCampaignPage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <CampaignWorkspace />
}
