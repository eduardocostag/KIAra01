/** Kiara Closer: the negotiation sheet and the tracked proposal of one lead (API: /v1/deals/<id>). */
export type DealSheet = { need?: string; budget?: string; decision_maker?: string; deadline?: string
  objections?: string[]; missing?: string[]; summary?: string; next_step?: string }
export type TrackedProposal = { url: string; views: number; first_viewed_at: string | null; last_viewed_at: string | null; sent_at: string | null; title: string }
export type Deal = { sheet: DealSheet | null; proposal: TrackedProposal | null }
export type PublicProposal = { title: string; intro: string; items: { name: string; description: string; price: string }[]
  conditions: string; closing: string; lead: string; company: string; sender: string }
