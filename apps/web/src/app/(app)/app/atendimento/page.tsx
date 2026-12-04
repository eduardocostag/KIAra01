import { redirect } from "next/navigation"
import { AttendanceHome } from "@/components/attendance/attendance-home"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Kiara Automation · Atendimento" }

export default async function AttendancePage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("automation")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <AttendanceHome hasWhatsApp={modules.includes("whatsapp")} />
}
