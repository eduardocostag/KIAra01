import { redirect } from "next/navigation"
import { MarketingWorkspace } from "@/components/marketing/marketing-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Automação · Kiara Marketing" }

export default async function MarketingAutomationPage() {
  const { modules, isSystemAdmin } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  // Left the menu (2026-12-08): autopilot and accounts live in the overview; only admins keep this page (Google Ads).
  if (!isSystemAdmin) redirect("/app/marketing")
  return <MarketingWorkspace view="automation" admin={isSystemAdmin} />
}
