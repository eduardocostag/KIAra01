import type { Metadata } from "next"
import { redirect } from "next/navigation"
import { KiaraStart } from "@/components/app-shell/kiara-start"
import { AuthenticationRequiredError, requireWorkspace } from "@/lib/auth"

export const metadata: Metadata = { title: "Configure sua Kiara · Kiara" }

export default async function StartPage() {
  let modules
  try { modules = (await requireWorkspace()).modules }
  catch (error) { if (error instanceof AuthenticationRequiredError) redirect("/sign-in"); throw error }
  return <KiaraStart modules={modules} />
}
