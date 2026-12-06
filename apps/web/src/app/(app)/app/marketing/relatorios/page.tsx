import { redirect } from "next/navigation"
import { ReportsWorkspace } from "@/components/marketing/reports-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Relatórios · Kiara Marketing" }

export default async function MarketingReportsPage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <ReportsWorkspace />
}
