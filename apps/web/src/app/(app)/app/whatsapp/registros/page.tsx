import { RequestsTitle, ServiceRequests } from "@/components/app-shell/service-requests"
import { WhatsAppSectionShell } from "@/components/app-shell/whatsapp-inbox"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Registros · WhatsApp" }

export default async function ServiceRequestsPage() {
  const { isSystemAdmin } = await requireWorkspace()
  return <WhatsAppSectionShell title={<RequestsTitle />} isAdmin={isSystemAdmin}><ServiceRequests /></WhatsAppSectionShell>
}
