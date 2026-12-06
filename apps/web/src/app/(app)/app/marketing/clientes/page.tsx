import { redirect } from "next/navigation"
import { MarketingWorkspace } from "@/components/marketing/marketing-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Clientes · Kiara Marketing" }

export default async function MarketingClientsPage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <MarketingWorkspace view="clients" />
}
