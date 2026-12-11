import { SettingsForm } from "@/components/app-shell/settings-form"
import { requireWorkspace } from "@/lib/auth"

const TABS = { atendimento: "service", conexoes: "connections", rotina: "routine", conta: "account" } as const

export default async function SettingsPage({ searchParams }: { searchParams: Promise<{ aba?: string | string[] }> }) {
  // Identidade, Mensagens and Integrações are for the system administrators only.
  const { isSystemAdmin, modules } = await requireWorkspace()
  const aba = (await searchParams).aba
  const initial = typeof aba === "string" && aba in TABS ? TABS[aba as keyof typeof TABS] : undefined
  return <div className="mx-auto w-full max-w-7xl"><SettingsForm fullAccess={isSystemAdmin} hasWhatsApp={modules.includes("whatsapp")} hasMarketing={modules.includes("marketing")} initialSection={initial} /></div>
}
