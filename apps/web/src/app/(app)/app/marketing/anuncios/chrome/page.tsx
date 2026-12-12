import { redirect } from "next/navigation"
import { PageHeader } from "@/components/app-shell/page-header"
import { ChromeAdsGuide } from "@/components/marketing/chrome-ads-setup"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Anúncios pelo Chrome · Kiara Marketing" }

export default async function ChromeAdsPage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <div className="mx-auto max-w-2xl space-y-4">
    <PageHeader title="Anúncios pelo Chrome" description="Os especialistas da Kiara montam suas campanhas no Google Ads e na Meta, ao vivo, numa janela ao lado." />
    <ChromeAdsGuide />
  </div>
}
