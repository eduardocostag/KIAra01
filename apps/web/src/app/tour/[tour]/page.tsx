import { notFound, redirect } from "next/navigation"
import { LiveTour } from "@/components/tour/live-tour"
import { AuthenticationRequiredError, requireWorkspace } from "@/lib/auth"
import { createClient } from "@/lib/supabase/server"
// Same stylesheets as the app, so the demonstration looks exactly like the real screens.
import "@/components/fx/effects.css"
import "../../(app)/app/reference-surfaces.css"
import "../../(app)/app/orbit-dashboard.css"

export const metadata = { title: "Conheça a Kiara · demonstração ao vivo" }

const TOURS = new Set(["leads", "whatsapp", "marketing", "settings"])

export default async function TourPage({ params }: { params: Promise<{ tour: string }> }) {
  const { tour } = await params
  if (!TOURS.has(tour)) notFound()
  try { await requireWorkspace() } catch (error) {
    if (error instanceof AuthenticationRequiredError) redirect("/sign-in")
    throw error
  }
  const { data } = await (await createClient()).auth.getUser()
  const meta = data.user?.user_metadata ?? {}
  const firstName = String(meta.first_name || String(meta.full_name || meta.name || "").split(" ")[0] || "").trim().slice(0, 40)
  return <LiveTour tourId={tour} firstName={firstName} />
}
