import { GoogleAgendaReturn } from "@/components/app-shell/google-agenda"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Conectando a Google Agenda · Kiara" }

/** Google sends the company back here after the consent screen, with ?code=…&state=… (or ?error=…). */
export default async function GoogleAgendaReturnPage({ searchParams }: { searchParams: Promise<{ [key: string]: string | string[] | undefined }> }) {
  await requireWorkspace()
  const params = await searchParams
  const text = (value: string | string[] | undefined) => typeof value === "string" ? value.slice(0, 1000) : ""
  return <GoogleAgendaReturn code={text(params.code)} state={text(params.state)} error={text(params.error)} />
}
