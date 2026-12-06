import { redirect } from "next/navigation"
import { MarketingWorkspace } from "@/components/marketing/marketing-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Entregas · Kiara Marketing" }

export default async function MarketingDeliverablesPage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <MarketingWorkspace view="deliverables" />
}
