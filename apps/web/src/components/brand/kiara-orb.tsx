"use client"

import { cn } from "@/lib/utils"
import { KiaraParticles, type KiaraMood } from "@/components/brand/kiara-particles"

/** Kiara's symbol: a living sphere of particles with glowing eyes. `mood` picks the motion (speaking, searching…). */
export function KiaraOrb({ className, size = "md", active = false, mood = "idle" }: { className?: string; size?: "sm" | "md" | "lg"; active?: boolean; mood?: KiaraMood }) {
  return <span className={cn("kiara-orb kiara-orb-particles", `kiara-orb-${size}`, active && "kiara-orb-active", className)} aria-hidden="true">
    <KiaraParticles mood={mood} className="kiara-orb-canvas" density={size === "sm" ? .8 : 1} />
  </span>
}
