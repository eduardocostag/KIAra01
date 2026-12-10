/** Kiara Closer: the negotiation sheet and the tracked proposal of one lead (API: /v1/deals/<id>). */
export const LOSS_REASONS = { preco: "Preço", prazo: "Prazo", concorrente: "Escolheu outra empresa", sem_resposta: "Parou de responder",
  sem_necessidade: "Não precisa agora", outro: "Outro motivo" } as const
export type LossReason = keyof typeof LOSS_REASONS
export type DealSheet = { loss?: { reason: LossReason; label: string; detail?: string; source?: string; at?: string }; need?: string; budget?: string; decision_maker?: string; deadline?: string
  objections?: string[]; missing?: string[]; summary?: string; next_step?: string }
export type TrackedProposal = { url: string; views: number; first_viewed_at: string | null; last_viewed_at: string | null; sent_at: string | null; title: string }
export type DealChance = { chance: number; reasons: string[]; value_cents: number; value_source: "lead" | "proposal" | "average"; expected_cents: number }
export type Deal = { sheet: DealSheet | null; proposal: TrackedProposal | null; chance?: DealChance | null }
export type SalesReport = { days: number; forecast_cents: number; pipeline_cents: number; month_won_cents: number; month_won: number
  won: number; lost: number; won_cents: number; win_rate: number | null; average_days_to_win: number | null
  loss_reasons: { reason: string; label: string; total: number }[]; reached: Record<string, number>
  deals: (DealChance & { id: string; name: string; stage: string })[]; estimated: boolean }
export type PublicProposal = { title: string; intro: string; items: { name: string; description: string; price: string }[]
  conditions: string; closing: string; lead: string; company: string; sender: string }
