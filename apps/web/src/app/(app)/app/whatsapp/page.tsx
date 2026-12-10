import { WhatsAppInbox } from "@/components/app-shell/whatsapp-inbox"
import { getInboxDTO } from "@/lib/api/inbox"
import { kiaraApi } from "@/lib/api/server-client"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Caixa de entrada" }

export default async function WhatsAppPage({ searchParams }: { searchParams: Promise<{ c?: string }> }) {
  const [{ c }, inbox, { isSystemAdmin }, official] = await Promise.all([
    searchParams,
    getInboxDTO().then((data) => ({ ...data, error: "" })).catch(() => ({ conversations: [], canSend: false, error: "Não foi possível carregar as conversas. Atualize para tentar novamente." })),
    requireWorkspace(),
    // Official WhatsApp connected: messages arrive by Meta's webhook (no QR Code sync).
    kiaraApi("/v1/whatsapp-official/status").then((response) => response.ok ? response.json() : null).catch(() => null),
  ])
  return <WhatsAppInbox conversations={inbox.conversations} canSend={inbox.canSend} initialId={c ?? ""} loadError={inbox.error} isAdmin={isSystemAdmin} official={Boolean(official?.connected)} health={official?.health ?? null} />
}
