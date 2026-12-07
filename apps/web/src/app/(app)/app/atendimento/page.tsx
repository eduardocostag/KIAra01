import { redirect } from "next/navigation"
import { AttendanceHome } from "@/components/attendance/attendance-home"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Atendimento automático · Kiara" }

export default async function AttendancePage() {
  const { modules } = await requireWorkspace()
  if (!modules.includes("whatsapp")) redirect("/app")  // the proxy redirects first; this is the backstop
  return <AttendanceHome />
}
