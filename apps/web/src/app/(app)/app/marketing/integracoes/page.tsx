import { redirect } from "next/navigation"
import { IntegrationsWorkspace } from "@/components/marketing/integrations-workspace"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Integrações · Kiara Marketing" }

export default async function MarketingIntegrationsPage({ searchParams }: { searchParams: Promise<{ [key: string]: string | string[] | undefined }> }) {
  const { modules, isSystemAdmin } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  const { conectado } = await searchParams
  return <IntegrationsWorkspace admin={isSystemAdmin} notice={conectado === "google" ? "Google Ads conectado. Agora escolha a conta da empresa em Automação → Google Ads."
    : conectado === "tiktok" ? "TikTok conectado. Escolha abaixo quem pode ver os vídeos." : undefined} />
}
