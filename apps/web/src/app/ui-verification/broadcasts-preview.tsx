"use client"

import { useState } from "react"
import { BroadcastCard, type Broadcast } from "@/components/app-shell/whatsapp-broadcasts"

const ITEMS: Broadcast[] = [
  { id: "1", name: "Promoção de dezembro", status: "sending", reason: "", created_at: "2026-12-10T12:00:00Z", template: { name: "kiara_promo", body: "", category: "marketing" },
    stages: ["Novos", "Em contato"], total: 240, sent: 160, delivered: 151, read: 98, replied: 23, failed: 2, pending: 78, cost: 51.47 },
  { id: "2", name: "Retomada de orçamentos", status: "done", reason: "", created_at: "2026-12-03T12:00:00Z", template: { name: "kiara_retomada", body: "", category: "marketing" },
    stages: ["Oportunidades"], total: 42, sent: 42, delivered: 41, read: 35, replied: 12, failed: 0, pending: 0, cost: 13.51,
    recipients: [{ name: "Ana Lima", phone_end: "0001", status: "read", error: "", replied: true }, { name: "Bruno Alves", phone_end: "0042", status: "delivered", error: "", replied: false }, { name: "Carla Dias", phone_end: "0077", status: "failed", error: "Número sem WhatsApp", replied: false }] },
  { id: "3", name: "Aviso de horário", status: "paused", reason: "Pausada depois de 3 falhas seguidas da Meta: limite de envio atingido", created_at: "2026-12-01T12:00:00Z", template: { name: "kiara_lembrete", body: "", category: "utility" },
    stages: ["Clientes"], total: 80, sent: 30, delivered: 30, read: 22, replied: 4, failed: 3, pending: 47, cost: 1.05 },
]

export function BroadcastsPreview() {
  const [open, setOpen] = useState<string | null>("2")
  return <div className="mx-auto max-w-4xl space-y-3 p-4">
    {ITEMS.map((item) => <BroadcastCard key={item.id} item={item} busy={false} open={open === item.id} onAction={() => undefined} onOpen={() => setOpen(open === item.id ? null : item.id)} />)}
  </div>
}
