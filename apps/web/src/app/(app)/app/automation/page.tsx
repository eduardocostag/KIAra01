import { redirect } from "next/navigation"
import { Routines } from "@/components/automation/routines"
import { getPipelineDTO } from "@/lib/api/pipeline-server"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Rotinas · Kiara" }

export default async function AutomationPage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("leads")) redirect("/app")  // the proxy redirects first; this is the backstop
  const entries = await getPipelineDTO().catch(() => [])
  return <div className="mx-auto w-full max-w-5xl space-y-6">
    <header>
      <h1 className="text-3xl font-medium tracking-tight">Rotinas</h1>
      <p className="mt-1 text-sm text-muted-foreground">Ligue o que a Kiara faz por você. Ela prepara as mensagens, você revisa e envia.</p>
    </header>
    <Routines entries={entries} hasWhatsApp={modules.includes("whatsapp")} />
  </div>
}
