import { AppShell } from "@/components/app-shell/app-shell"
import { AdminAccessProvider } from "@/components/app-shell/admin-access"
import { AuthenticationRequiredError, requireWorkspace } from "@/lib/auth"
import { redirect } from "next/navigation"
import { RouteTransition } from "@/components/app-shell/route-transition"
import { FxPointer } from "@/components/fx/fx"
import { ModuleGuide } from "@/components/app-shell/module-guide"
import { KiaraCommand } from "@/components/app-shell/kiara-command"
import "@/components/fx/effects.css"
import "./reference-surfaces.css"
import "./orbit-dashboard.css"

export default async function OperationalLayout({ children }: { children: React.ReactNode }) {
  let isSystemAdmin = false
  let userId = ""
  try {
    const workspace = await requireWorkspace()
    isSystemAdmin = workspace.isSystemAdmin
    userId = workspace.userId
  } catch (error) {
    if (error instanceof AuthenticationRequiredError) redirect("/sign-in")
    throw error
  }
  return <AdminAccessProvider allowed={isSystemAdmin}><AppShell isSystemAdmin={isSystemAdmin}><FxPointer /><ModuleGuide userId={userId} /><RouteTransition>{children}</RouteTransition></AppShell><KiaraCommand /></AdminAccessProvider>
}
