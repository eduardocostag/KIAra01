import type { Metadata } from "next"
import { redirect } from "next/navigation"
import { ApprovalCenter } from "@/components/approvals/approval-center"
import { AuthenticationRequiredError, requireWorkspace } from "@/lib/auth"

export const metadata: Metadata = { title: "Central de aprovações · Kiara" }

export default async function ApprovalsPage() {
  let canAutomate = false
  try { canAutomate = (await requireWorkspace()).modules.includes("automation") }
  catch (error) { if (error instanceof AuthenticationRequiredError) redirect("/sign-in"); throw error }
  return <ApprovalCenter canAutomate={canAutomate} />
}
