"use client"

import { useState } from "react"
import { AdsWorkspace } from "@/components/marketing/ads-workspace"
import type { AdLead, MetaAd, MetaAdsPanel } from "@/lib/marketing"

const ID = "00000000-0000-4000-8000-0000000000a1"
const hoursAgo = (hours: number) => new Date(Date.now() - hours * 3_600_000).toISOString()

function ad(id: string, title: string, extra: Partial<MetaAd>): MetaAd {
  return { id, status: "active", title, reason: "", preview: "", preview_kind: "image", daily_budget_cents: 1500, days: 7, radius_km: 5,
    spend_cents: 0, impressions: 0, reach: 0, clicks: 0, conversations: 0, cost_per_conversation_cents: null, leads: 0, sales: 0,
    goal: "whatsapp", results: 0, cost_per_result_cents: null, paused_reason: "", error: "", starts_at: hoursAgo(120), ends_at: null, synced_at: hoursAgo(1), ...extra }
}

const panel: MetaAdsPanel = {
  meta_connected: true, problem: "", missing_permissions: [], page_linked: true, instagram_linked: true,
  ad_account: { id: "123", name: "Clínica Bella" }, ad_accounts: [{ id: "123", name: "Clínica Bella", currency: "BRL", active: true }],
  settings: { radius_km: 5, daily_budget_cents: 1500, days: 7, max_cost_per_conversation_cents: 1200, address: "Rua das Flores, 120, Porto Alegre",
    latitude: -30.03, longitude: -51.2, goal: "whatsapp", website: "www.clinicabella.com.br", monthly_budget_cents: 60000, pilot: true },
  totals: { spend_cents: 21200, conversations: 48, cost_per_conversation_cents: 441, leads: 19, sales: 3, clicks: 41, reach: 18400,
    sales_value_cents: 294000, return_ratio: 13.9 },
  month: { budget_cents: 60000, spent_cents: 21200, committed_cents: 14000, left_cents: 24800, days_left: 23, pace: "no ritmo" },
  ads: [
    ad("s1", "Limpeza de pele em 40 min", { status: "suggested", reason: "Alcançou 2.140 pessoas e teve 186 interações, 64% acima da média dos seus posts.", starts_at: null }),
    ad("s2", "Antes e depois: clareamento", { status: "suggested", goal: "instagram_direct", reason: "O post mais salvo do mês: 92 salvamentos.", starts_at: null }),
    ad("a1", "Promo de março", { spend_cents: 8400, results: 29, conversations: 29, cost_per_result_cents: 290, leads: 9, sales: 2, impressions: 9100, clicks: 210 }),
    ad("a2", "Antes e depois", { goal: "instagram_direct", spend_cents: 6100, results: 12, conversations: 12, cost_per_result_cents: 508, leads: 4 }),
    ad("a3", "Agenda online", { goal: "website", spend_cents: 2900, results: 41, clicks: 41, cost_per_result_cents: 71 }),
    ad("a4", "Story botox", { status: "paused", spend_cents: 3800, paused_reason: "A Kiara pausou: Gastou R$ 38,00 sem nenhuma conversa no WhatsApp." }),
  ],
  events: [
    { kind: "budget", title: "Moveu verba para o anúncio mais barato", detail: "“Promo de março” traz resultado por R$ 2,90 e “Antes e depois” por R$ 5,08: passei R$ 4,00/dia para o mais barato.", by_kiara: true, at: hoursAgo(1) },
    { kind: "paused", title: "Pausou “Story botox”", detail: "Gastou R$ 38,00 sem nenhuma conversa no WhatsApp.", by_kiara: true, at: hoursAgo(3) },
    { kind: "leads", title: "Marina Costa pediu contato", detail: "Formulário “Avaliação grátis”. Entrou no CRM.", by_kiara: true, at: hoursAgo(20) },
    { kind: "live", title: "“Agenda online” entrou no ar", detail: "A Meta aprovou o anúncio.", by_kiara: true, at: hoursAgo(50) },
    { kind: "created", title: "Criou “Agenda online”", detail: "Visitas ao site · R$ 10,00/dia por 7 dia(s). Aprovado por você.", by_kiara: true, at: hoursAgo(52) },
  ],
  learnings: [
    { tone: "good", title: "“Promo de março” se pagou 23,8×", detail: "R$ 84,00 investidos viraram R$ 2.000,00 em vendas." },
    { tone: "good", title: "Conversas no WhatsApp saem mais baratas", detail: "R$ 2,90 cada, contra R$ 5,08 em conversas no Direct. Prefira esse objetivo." },
    { tone: "warn", title: "“Antes e depois” está cansando", detail: "As mesmas pessoas já viram 3,4 vezes. Troque a imagem ou o vídeo para o custo não subir." },
  ],
  plan: [
    { title: "Concentre a verba em menos anúncios", detail: "Com pouco dinheiro dividido em muitos anúncios, a Meta não aprende. Mantenha 1 ou 2 e pause o resto." },
    { title: "Responda rápido quem chamar", detail: "Conversa de anúncio esfria em minutos. A KIARA WhatsApp responde na hora e leva o contato para o CRM." },
  ],
}
const leads: AdLead[] = [
  { id: "l1", name: "Marina Costa", phone: "5551999990001", source: "Formulário “Avaliação grátis”", ad_title: "", at: hoursAgo(20), stage: "new", value_cents: 0 },
  { id: "l2", name: "Paula Reis", phone: "5551999990002", source: "Mensagem pelo anúncio", ad_title: "Promo de março", at: hoursAgo(30), stage: "won", value_cents: 98000 },
]

/** Dev-only: the Anúncios screen with sample numbers (fetch answered locally). */
export function AdsPreview() {
  useState(() => {
    if (typeof window === "undefined") return false
    const real = window.fetch.bind(window)
    window.fetch = async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
      const reply = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } })
      if (url.endsWith("/api/marketing")) return reply({ clients: [{ id: ID, plan: { ads_strategy: "" } }] })
      if (url.endsWith("/meta-ads/leads")) return reply({ leads })
      if (url.includes("/meta-ads")) return reply(panel)
      return real(input, init)
    }
    return true
  })
  return <AdsWorkspace />
}
