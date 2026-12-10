import { WhatsAppBroadcasts } from "@/components/app-shell/whatsapp-broadcasts"
import { WhatsAppSectionShell } from "@/components/app-shell/whatsapp-inbox"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Campanhas no WhatsApp" }

export default async function WhatsAppBroadcastsPage() {
  const { isSystemAdmin } = await requireWorkspace()
  return <WhatsAppSectionShell title="Campanhas" isAdmin={isSystemAdmin}>
    <WhatsAppBroadcasts />
  </WhatsAppSectionShell>
}
