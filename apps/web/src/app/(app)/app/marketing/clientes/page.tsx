import { redirect } from "next/navigation"

/** Old address (the module used to manage agency clients): the brand now lives in Automação. */
export default function MarketingClientsPage() {
  redirect("/app/marketing/automacao")
}
