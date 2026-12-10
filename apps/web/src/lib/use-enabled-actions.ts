"use client"

import { useEffect, useState } from "react"
import type { ActionKind } from "@/lib/service-setup"

let cached: Promise<ActionKind[]> | null = null

/** What Kiara registers for this client (their choice in Configurações, or the niche default).
 *  `null` while loading; empty when the niche is not set yet: then nothing about bookings or orders shows. */
export function useEnabledActions(): ActionKind[] | null {
  const [enabled, setEnabled] = useState<ActionKind[] | null>(null)
  useEffect(() => {
    let alive = true
    cached ??= fetch("/api/service-requests/enabled", { cache: "no-store" })
      .then(async (response) => response.ok ? ((await response.json())?.enabled ?? []) as ActionKind[] : [])
      .catch(() => [])
      .finally(() => { setTimeout(() => { cached = null }, 30_000) })
    void cached.then((value) => { if (alive) setEnabled(value) })
    return () => { alive = false }
  }, [])
  return enabled
}

/** After the client saves Configurações, the next screen reads the new choice. */
export function forgetEnabledActions() { cached = null }
