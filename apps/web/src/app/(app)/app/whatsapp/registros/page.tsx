import { ServiceRequests } from "@/components/app-shell/service-requests"
import { WhatsAppSectionShell } from "@/components/app-shell/whatsapp-inbox"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Agendamentos e pedidos · WhatsApp" }

export default async function ServiceRequestsPage() {
  const { isSystemAdmin } = await requireWorkspace()
  return <WhatsAppSectionShell title="Agendamentos e pedidos" isAdmin={isSystemAdmin}><ServiceRequests /></WhatsAppSectionShell>
}
