import { redirect } from "next/navigation"

/** Minha empresa moved to Configurações → Minha empresa (2026-12-08). */
export default function Page() {
  redirect("/app/settings")
}
