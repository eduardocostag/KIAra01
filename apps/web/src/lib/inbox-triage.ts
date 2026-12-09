/** Organizing WhatsApp conversations: what still waits for the business's answer, what was resolved or snoozed.
 * Resolved and snoozed are kept by Kiara only (nothing reaches WhatsApp) and lift when the customer writes again. */

export type Triage = Readonly<{ handledAt: string; snoozedUntil: string; snoozedAt: string }>
export type TriageView = "all" | "waiting" | "snoozed" | "resolved"
type Conversation = Readonly<{ messages: readonly Readonly<{ from: "lead" | "operator"; text: string; at: string }>[]; triage?: Triage }>

// Short closings do not ask for an answer: "ok", "obrigado", 👍, a sticker.
const CLOSING = /^(ok(ay|ey)?|ok+|blz|beleza|valeu|vlw|obrigad[oa]s?|obg|brigad[oa]|grat[oa]|show|top|perfeito|certo|combinado|t[aá] bom|tá|ta|sim obrigad[oa]|de nada|tmj|👍|🙏|❤️|😊|👌|🙂|\[figurinha\])[\s!.,]*$/i

export function isClosing(text: string): boolean {
  const clean = text.trim().toLowerCase()
  if (!clean || CLOSING.test(clean) || /^[\p{Extended_Pictographic}\s\uFE0F]+$/u.test(clean)) return true
  // "Obrigada pelas informações!", "valeu, até amanhã": a short thanks with no question still closes.
  return !clean.includes("?") && clean.split(/\s+/).length <= 6 && /^(muito )?(obrigad|obg|brigad|valeu|vlw|grat|agrade|perfeito|combinado|beleza|blz|ok\b|show|tmj)/.test(clean)
}

function time(value: string): number {
  const parsed = Date.parse(value)
  return Number.isFinite(parsed) ? parsed : 0
}

/** Where the conversation is now. "waiting": the customer's last message still has no answer. */
export function triageState(conversation: Conversation, now = Date.now()): Exclude<TriageView, "all"> | "open" {
  const lastLead = conversation.messages.filter((message) => message.from === "lead").at(-1)
  const lastLeadAt = lastLead ? time(lastLead.at) : 0
  const { handledAt = "", snoozedUntil = "", snoozedAt = "" } = conversation.triage ?? {}
  if (time(snoozedUntil) > now && lastLeadAt <= time(snoozedAt)) return "snoozed"
  if (handledAt && lastLeadAt <= time(handledAt)) return "resolved"
  const last = conversation.messages.at(-1)
  if (last?.from === "lead" && !isClosing(last.text)) return "waiting"
  return "open"
}

export function matchesView(state: ReturnType<typeof triageState>, view: TriageView): boolean {
  if (view === "all") return state !== "snoozed" && state !== "resolved"
  return state === view
}

/** Snooze choices: in 1 hour, tomorrow 9:00, next Monday 9:00 (the browser's local time). */
export function snoozeOptions(now = new Date()): { label: string; until: Date }[] {
  const tomorrow = new Date(now); tomorrow.setDate(now.getDate() + 1); tomorrow.setHours(9, 0, 0, 0)
  const monday = new Date(now); monday.setDate(now.getDate() + (((8 - now.getDay()) % 7) || 7)); monday.setHours(9, 0, 0, 0)
  return [{ label: "Por 1 hora", until: new Date(now.getTime() + 3_600_000) }, { label: "Amanhã, 9h", until: tomorrow }, { label: "Segunda, 9h", until: monday }]
}
