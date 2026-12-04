import { notFound, redirect } from "next/navigation"
import { FlowEditor } from "@/components/attendance/flow-editor"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Fluxo de atendimento · Kiara" }

export default async function AttendanceFlowPage({ params }: { params: Promise<{ id: string }> }) {
  const { modules } = await requireWorkspace()
  if (!modules.includes("attendance")) redirect("/app")
  const { id } = await params
  if (!/^[0-9a-f-]{36}$/.test(id)) notFound()
  return <FlowEditor flowId={id} hasWhatsApp={modules.includes("whatsapp")} />
}
