import { redirect } from "next/navigation"

/** Reports left the menu (2026-12-08): the overview shows the numbers that matter. */
export default function MarketingReportsPage() {
  redirect("/app/marketing")
}
