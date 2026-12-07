import { redirect } from "next/navigation"
import { AutomationWorkspace } from "@/components/automation/automation-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Rotinas do CRM · Kiara" }

export default async function AutomationPage() {
  const { userId, modules } = await requireWorkspace()
  if (!modules.includes("leads")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <AutomationWorkspace userId={userId} hasWhatsApp={modules.includes("whatsapp")} />
}
