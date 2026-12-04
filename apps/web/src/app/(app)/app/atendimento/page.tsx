import { redirect } from "next/navigation"
import { AttendanceHome } from "@/components/attendance/attendance-home"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Kiara Atendimento" }

export default async function AttendancePage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("attendance")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <AttendanceHome hasWhatsApp={modules.includes("whatsapp")} />
}
