import { redirect } from "next/navigation"
import { OAuthReturn } from "@/components/marketing/google-ads-return"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Conectando o TikTok · Kiara Marketing" }

/** TikTok sends the company back here after its login, with ?code=…&state=… (or ?error=…). */
export default async function TikTokReturnPage({ searchParams }: { searchParams: Promise<{ [key: string]: string | string[] | undefined }> }) {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")
  const params = await searchParams
  const text = (value: string | string[] | undefined) => typeof value === "string" ? value.slice(0, 1000) : ""
  return <OAuthReturn provider="tiktok" code={text(params.code)} state={text(params.state)} error={text(params.error)} />
}
