"use client"

import { ViewTransition, useSyncExternalStore } from "react"

/* Phones and tablets: screens swap with no page animation. The crossfade ran on every React transition (each
   navigation, its loading skeleton, every refresh), the page ignored taps while it ran and a phone's GPU dropped
   frames capturing the whole screen: switching screens felt stuck and flashed. */
const TOUCH = "(pointer: coarse), (max-width: 767px)"

function subscribe(listener: () => void) {
  const query = window.matchMedia(TOUCH)
  query.addEventListener("change", listener)
  return () => query.removeEventListener("change", listener)
}

export function RouteTransition({ children }: { children: React.ReactNode }) {
  const animate = useSyncExternalStore(subscribe, () => !window.matchMedia(TOUCH).matches, () => true)
  return <ViewTransition default={animate ? "fx-route" : "none"}>{children}</ViewTransition>
}
