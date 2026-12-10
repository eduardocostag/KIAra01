"use client"

import { useEffect } from "react"
import { RefreshCw } from "lucide-react"
import { Button } from "@/components/ui/button"

/** A file of the previous version that no longer exists (the app was updated while open, common in the installed app). */
function isStaleVersion(error: unknown) {
  const text = error instanceof Error ? `${error.name} ${error.message}` : String(error)
  return /ChunkLoadError|Loading (CSS )?chunk|dynamically imported module|Failed to fetch dynamically/i.test(text)
}

/** A screen that failed shows this inside the app (menu kept) instead of the browser's broken page. */
export default function AppError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error)
    // The app was updated: load the new version (at most once a minute, so it never loops).
    const last = Number(sessionStorage.getItem("kiara-reloaded") || 0)
    if (isStaleVersion(error) && Date.now() - last > 60_000) {
      sessionStorage.setItem("kiara-reloaded", String(Date.now()))
      window.location.reload()
    }
  }, [error])

  return <div role="alert" className="mx-auto grid min-h-[50vh] w-full max-w-md place-items-center text-center">
    <div className="space-y-3">
      <h1 className="text-xl font-semibold">Esta tela não abriu</h1>
      <p className="text-sm text-muted-foreground">Pode ter sido a conexão. Seus dados estão salvos.</p>
      <div className="flex justify-center gap-2">
        <Button onClick={() => retry()}><RefreshCw />Tentar de novo</Button>
        <Button variant="outline" onClick={() => window.location.reload()}>Recarregar</Button>
      </div>
    </div>
  </div>
}
