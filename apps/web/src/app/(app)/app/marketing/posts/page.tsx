import { redirect } from "next/navigation"

/** Posts is now the Marketing home. */
export default function MarketingPostsPage() {
  redirect("/app/marketing")
}
