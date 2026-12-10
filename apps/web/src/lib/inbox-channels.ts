/** One inbox for every channel: which tab a conversation belongs to and Meta's 24 h reply window. */
export type ChannelTab = "all" | "whatsapp" | "instagram" | "facebook"
export const CHANNEL_TABS: readonly { id: Exclude<ChannelTab, "all">; label: string }[] = [
  { id: "whatsapp", label: "WhatsApp" }, { id: "instagram", label: "Instagram" }, { id: "facebook", label: "Facebook" },
]

export function channelGroup(channel: string): Exclude<ChannelTab, "all"> | "other" {
  if (channel === "whatsapp" || channel === "whatsapp_web") return "whatsapp"
  if (channel === "instagram" || channel === "facebook") return channel
  return "other"
}

type Conversation = Readonly<{ channel: string; messages: readonly Readonly<{ from: "lead" | "operator"; at: string }>[] }>
export type ReplyWindow = { applies: false } | { applies: true; open: boolean; closesAt: number }

const DAY = 24 * 60 * 60 * 1000

/** Meta only accepts a free reply up to 24 h after the customer's last message (official WhatsApp, Instagram,
 * Messenger). The QR Code WhatsApp has no window. */
export function replyWindow(conversation: Conversation, officialWhatsApp: boolean, now = Date.now()): ReplyWindow {
  const group = channelGroup(conversation.channel)
  const applies = group === "instagram" || group === "facebook" || (conversation.channel === "whatsapp" && officialWhatsApp)
  if (!applies) return { applies: false }
  const last = conversation.messages.filter((message) => message.from === "lead").at(-1)
  const lastAt = last ? Date.parse(last.at) : NaN
  if (!Number.isFinite(lastAt)) return { applies: true, open: false, closesAt: 0 }
  return { applies: true, open: now < lastAt + DAY, closesAt: lastAt + DAY }
}

export function windowText(window: ReplyWindow, channel: string, now = Date.now()): string {
  if (!window.applies) return ""
  const group = channelGroup(channel)
  if (window.open) {
    const left = window.closesAt - now
    const when = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo", ...(left > 12 * 3600_000 ? { weekday: "short" } : {}) }).format(window.closesAt)
    return left < 3 * 3600_000 ? `A janela de 24 h fecha às ${when}: responda logo.` : `Pode responder até ${when}.`
  }
  return group === "whatsapp"
    ? "Passaram 24 h da última mensagem do cliente: a Meta só aceita um modelo aprovado. A conversa reabre quando ele escrever."
    : `Passaram 24 h da última mensagem do cliente: o ${group === "instagram" ? "Instagram" : "Facebook"} não aceita mais resposta. A conversa reabre quando ele escrever.`
}
