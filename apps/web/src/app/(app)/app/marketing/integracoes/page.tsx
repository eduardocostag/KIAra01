import { redirect } from "next/navigation"
import { IntegrationsWorkspace } from "@/components/marketing/integrations-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Integrações · Kiara Marketing" }

export default async function MarketingIntegrationsPage({ searchParams }: { searchParams: Promise<{ [key: string]: string | string[] | undefined }> }) {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  const { conectado } = await searchParams
  return <IntegrationsWorkspace notice={conectado === "google" ? "Google Ads conectado. Agora ligue a conta de anúncios de cada cliente em Clientes → Automação." : undefined} />
}
