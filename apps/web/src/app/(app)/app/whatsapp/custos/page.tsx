import { WhatsAppCostsPanel } from "@/components/app-shell/whatsapp-costs"
import { WhatsAppSectionShell } from "@/components/app-shell/whatsapp-inbox"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Custos da Meta" }

export default async function WhatsAppCostsPage() {
  const { isSystemAdmin } = await requireWorkspace()
  return <WhatsAppSectionShell title="Custos da Meta" isAdmin={isSystemAdmin}>
    <WhatsAppCostsPanel />
  </WhatsAppSectionShell>
}
