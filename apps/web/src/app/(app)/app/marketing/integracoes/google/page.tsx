import { redirect } from "next/navigation"
import { GoogleAdsReturn } from "@/components/marketing/google-ads-return"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Conectando o Google Ads · Kiara Marketing" }

/** Google sends the agency back here after the consent screen, with ?code=…&state=… (or ?error=…). */
export default async function GoogleAdsReturnPage({ searchParams }: { searchParams: Promise<{ [key: string]: string | string[] | undefined }> }) {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")
  const params = await searchParams
  const text = (value: string | string[] | undefined) => typeof value === "string" ? value.slice(0, 1000) : ""
  return <GoogleAdsReturn code={text(params.code)} state={text(params.state)} error={text(params.error)} />
}
