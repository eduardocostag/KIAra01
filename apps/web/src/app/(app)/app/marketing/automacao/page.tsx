import { redirect } from "next/navigation"
import { MarketingWorkspace } from "@/components/marketing/marketing-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Automação · Kiara Marketing" }

export default async function MarketingAutomationPage() {
  const { modules, isSystemAdmin } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <MarketingWorkspace view="automation" admin={isSystemAdmin} />
}
