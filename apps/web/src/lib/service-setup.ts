/** Shared by the setup screen (client) and the pages that preview it (server). */
export type Goal = "" | "schedule" | "visit" | "quote" | "sale" | "handoff"
export type ServiceSetup = {
  niche: string; niche_other: string; services: { name: string; price: string }[]; hide_prices: boolean
  hours: string; address: string; payment: string; goal: Goal; goal_detail: string; discover: string[]
  handoff: string; tone: "" | "formal" | "friendly"; emojis: boolean; never_say: string; extra: string
  /** What Kiara may register in the conversation; null = not chosen yet (the niche decides). */
  actions: ActionKind[] | null
  /** Google Calendar: days (0 = Sunday), hours and length Kiara offers; confirm = she books it herself. */
  agenda: Agenda | null
}
export type Agenda = { minutes: number; days: number[]; start: string; end: string; confirm: boolean }
export const DEFAULT_AGENDA: Agenda = { minutes: 60, days: [1, 2, 3, 4, 5], start: "08:00", end: "18:00", confirm: true }
export type ActionKind = "schedule" | "order" | "ticket"
export const ACTIONS: { id: ActionKind; label: string; hint: string }[] = [
  { id: "schedule", label: "Agendar horário", hint: "Anota o serviço, o dia e o horário que o cliente quer. Você confirma." },
  { id: "order", label: "Anotar pedido", hint: "Anota produtos, quantidades e se é entrega ou retirada. Você confirma." },
  { id: "ticket", label: "Abrir chamado", hint: "Registra o problema do cliente com protocolo para sua equipe resolver." },
]
export type Niche = { id: string; label: string; goal: Exclude<Goal, "">; discover: string[]; handoff: string; care: string; examples: [string, string][]; payment_label: string; actions?: ActionKind[] }

export const EMPTY_SETUP: ServiceSetup = { niche: "", niche_other: "", services: [], hide_prices: false, hours: "", address: "", payment: "", goal: "", goal_detail: "", discover: [], handoff: "", tone: "", emojis: true, never_say: "", extra: "", actions: null, agenda: null }

const REQUEST_NAMES: Record<ActionKind, string> = { schedule: "Agendamentos", order: "Pedidos", ticket: "Chamados" }

/** The menu/page name for what this client turned on: "Agendamentos", "Pedidos", "Agendamentos e chamados"… */
export function requestsLabel(kinds: ActionKind[]): string {
  const names = ACTIONS.filter((item) => kinds.includes(item.id)).map((item, index) => index ? REQUEST_NAMES[item.id].toLowerCase() : REQUEST_NAMES[item.id])
  if (names.length < 2) return names[0] ?? "Registros"
  return `${names.slice(0, -1).join(", ")} e ${names[names.length - 1]}`
}
