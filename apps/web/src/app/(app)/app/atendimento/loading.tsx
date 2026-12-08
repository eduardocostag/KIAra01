import { PageSkeleton } from "@/components/app-shell/page-skeleton"

/** Instant feedback when switching screens: the menu moves right away while the page loads. */
export default function Loading() {
  return <PageSkeleton variant="cards" />
}
