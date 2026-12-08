import { ServiceSetupWorkspace } from "@/components/app-shell/service-setup"
import { WhatsAppSectionShell } from "@/components/app-shell/whatsapp-inbox"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Seu negócio" }

export default async function ServiceSetupPage() {
  const { isSystemAdmin } = await requireWorkspace()
  return <WhatsAppSectionShell title="Seu negócio" isAdmin={isSystemAdmin}>
    <ServiceSetupWorkspace isAdmin={isSystemAdmin} />
  </WhatsAppSectionShell>
}
