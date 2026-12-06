import { notFound, redirect } from "next/navigation"
import { ReportEditor } from "@/components/marketing/report-editor"
import { requireWorkspace } from "@/lib/auth"

export const metadata = { title: "Relatório · Kiara Marketing" }

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export default async function MarketingReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { modules } = await requireWorkspace()
  if (!modules.includes("marketing")) redirect("/app")
  const { id } = await params
  if (!UUID.test(id)) notFound()
  return <ReportEditor reportId={id} />
}
