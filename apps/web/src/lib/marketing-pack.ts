/**
 * "Pacote do mês": the month's posts as numbered files plus one text file with date, time and caption of each,
 * ready to schedule in Meta Business Suite (Meta's own free scheduler). No Meta API involved.
 */
import type { Deliverable, DeliverableKind } from "@/lib/marketing"

export type PackFile = { url: string; name: string }
export type PackPost = { item: Deliverable; number: number; date: string; time: string; files: PackFile[]; scheduled: boolean }

/** Note left on a post once it is scheduled in Business Suite; it also keeps the time (publish_at is cleared then). */
export const SCHEDULED_NOTE = "Agendado no Meta Business Suite"
export const scheduledNote = (date: string, time: string) => `${SCHEDULED_NOTE} para ${date.slice(8, 10)}/${date.slice(5, 7)} às ${time}.`
export type MonthPack = { posts: PackPost[]; waiting: number; text: string }

const SOCIAL_KINDS: readonly DeliverableKind[] = ["post", "reels", "stories", "campaign"]
const KIND_LABEL: Partial<Record<DeliverableKind, string>> = { post: "post", reels: "Reels", stories: "Stories", campaign: "campanha" }
const WEEKDAY = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"]

/** Date and time in Brasília for a stored publish moment ("2026-12-05", "18:00"). */
export function brasilia(iso: string): { date: string; time: string } {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
    .formatToParts(new Date(iso)).map((part) => [part.type, part.value]))
  return { date: `${parts.year}-${parts.month}-${parts.day}`, time: `${parts.hour}:${parts.minute}` }
}

function extension(url: string, type: string): string {
  const match = /\.([a-z0-9]{2,5})(?:$|[?#])/i.exec(new URL(url, "https://x.invalid").pathname)
  return (match?.[1] ?? (type === "video" ? "mp4" : "jpg")).toLowerCase()
}

const clean = (value: string) => value.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 40)

export function buildMonthPack(items: Deliverable[], month: string, options: { requireApproval: boolean; defaultTime?: string }): MonthPack {
  const defaultTime = /^\d{2}:\d{2}$/.test(options.defaultTime ?? "") ? options.defaultTime! : "18:00"
  let waiting = 0
  const dated = items.flatMap((item) => {
    if (!SOCIAL_KINDS.includes(item.kind) || item.status === "published" || item.publish_status === "published") return []
    const noted = /Agendado no Meta Business Suite para \d{2}\/\d{2} às (\d{2}:\d{2})/.exec(item.notes)
    const moment = item.publish_at ? brasilia(item.publish_at) : item.due_date ? { date: item.due_date, time: noted?.[1] ?? defaultTime } : null
    if (!moment || !moment.date.startsWith(month) || !(item.caption.trim() || item.media.length)) return []
    if (options.requireApproval && item.status !== "approved") { waiting += 1; return [] }
    return [{ item, ...moment, scheduled: Boolean(noted) }]
  }).sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`))

  const posts = dated.map(({ item, date, time, scheduled }, index) => {
    const number = index + 1
    const base = `${String(number).padStart(2, "0")} - ${date.slice(8, 10)}-${date.slice(5, 7)} ${time.replace(":", "h")} - ${clean(item.channel || "Instagram")}`
    const files = item.media.map((media, at) => ({ url: media.url, name: `${base}${item.media.length > 1 ? ` (${at + 1})` : ""}.${extension(media.url, media.type)}` }))
    return { item, number, date, time, files, scheduled }
  })

  const lines = [
    `Pacote do mês ${month.slice(5, 7)}/${month.slice(0, 4)} · ${posts.length} post(s)`,
    "",
    "Como agendar no Meta Business Suite (business.facebook.com):",
    "1. Abra Planejador e toque em Criar post.",
    "2. Escolha Instagram e/ou Facebook, anexe o arquivo com o mesmo número e cole a legenda.",
    "3. Em Opções de agendamento, coloque a data e a hora abaixo e toque em Programar.",
    "Depois disso a Meta publica sozinha no horário.",
    "",
  ]
  for (const post of posts) {
    const weekday = WEEKDAY[new Date(`${post.date}T12:00:00`).getDay()]
    lines.push("────────────────────────────────",
      `${String(post.number).padStart(2, "0")} · ${weekday} ${post.date.slice(8, 10)}/${post.date.slice(5, 7)} às ${post.time} · ${post.item.channel || "Instagram"} (${KIND_LABEL[post.item.kind] ?? post.item.kind})`,
      post.item.title,
      post.files.length ? `Arquivo(s): ${post.files.map((file) => file.name).join(" · ")}`
        : post.item.preview_url ? `Arte: ${post.item.preview_url}` : "Sem arte: crie a imagem antes de agendar.",
      "", "Legenda:", post.item.caption.trim() || "(sem legenda)", "")
  }
  return { posts, waiting, text: lines.join("\r\n") }
}
