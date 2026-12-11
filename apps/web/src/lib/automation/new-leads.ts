import type { Workflow } from "@/lib/automation/catalog"

/** The weekly "Leads novos" routine: shared by Rotinas and the start form (Começar). */
export const NEW_LEADS_ID = "rotina-new-leads"
export type LeadSearch = { query: string; location: string; limit: number; weekday: string; market: string; sources: string }

export function newLeadsFlow(search: LeadSearch): Workflow {
  return { id: NEW_LEADS_ID, name: "Rotina: Leads novos", updatedAt: Date.now(), edges: [{ id: "e1", from: "start", to: "hunt" }], nodes: [
    { id: "start", type: "trigger.schedule", x: 40, y: 40, config: { cadence: "weekly", weekday: search.weekday, time: "07:00" } },
    { id: "hunt", type: "hunter.search", x: 340, y: 40, config: { query: search.query, location: search.location, limit: search.limit, market: search.market, sources: search.sources } },
  ] }
}
