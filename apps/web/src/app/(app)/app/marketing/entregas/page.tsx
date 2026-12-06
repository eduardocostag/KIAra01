import { redirect } from "next/navigation"

/** Old address: deliveries are now the brand's Posts. */
export default function MarketingDeliverablesPage() {
  redirect("/app/marketing/posts")
}
