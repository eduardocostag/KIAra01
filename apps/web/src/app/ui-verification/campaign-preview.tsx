"use client"

import { useState } from "react"
import { CampaignWorkspace } from "@/components/marketing/campaign-workspace"

const ID = "00000000-0000-4000-8000-0000000000c1"
const art = (color: string) => `data:image/svg+xml;utf8,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="${color}"/></svg>`)}`

const campaign = {
  id: "c1", client_id: ID, brief: "Campanha de Natal com 15% no clareamento, de 12 a 21 de dezembro", status: "ready", error: "", next: "done",
  progress: [3, 3], created_at: new Date().toISOString(), review: ["título do Google com exclamação"],
  log: [
    { role: "Estrategista", text: "Definiu o ângulo e 4 peças em 10 dias" },
    { role: "Redatora", text: "Escreveu 4 legendas" },
    { role: "Designer", text: "Criou 3 artes" },
    { role: "Gestor de tráfego", text: "Escolheu 2 posts para impulsionar e o público" },
    { role: "Planejadora de mídia", text: "Dividiu a verba: R$ 360,00 em Instagram e Facebook e R$ 240,00 no Google" },
    { role: "Especialista Google Ads", text: "Escolheu 12 palavras-chave e escreveu 15 títulos" },
    { role: "Revisora", text: "Conferiu tudo e corrigiu 2 textos" },
  ],
  strategy: { name: "Sorriso de Natal", angle: "O presente que aparece em todas as fotos de fim de ano", audience: "Adultos de 25 a 55 anos perto da clínica",
    message: "Chegue nas festas com o sorriso mais branco", offer: "15% no clareamento até 21/12" },
  ads: null,
  pieces: [
    { id: "p1", title: "O presente que aparece nas fotos", kind: "post", due_date: "2026-12-12", status: "review", caption: "Natal chegando e as fotos já estão garantidas? ✨\n15% no clareamento até 21/12. Chame no WhatsApp.", idea: "", media: [{ url: art("#9d174d") }] },
    { id: "p2", title: "Bastidores do clareamento", kind: "stories", due_date: "2026-12-14", status: "review", caption: "Olha como é rapidinho 👀", idea: "", media: [{ url: art("#1e3a8a") }] },
    { id: "p3", title: "Antes e depois em 1 sessão", kind: "reels", due_date: "2026-12-15", status: "review", caption: "Uma sessão. Esse é o resultado.", idea: "Roteiro: antes, durante, depois.", media: [{ url: art("#065f46") }] },
    { id: "p4", title: "Últimos horários do ano", kind: "post", due_date: "2026-12-20", status: "review", caption: "Restam poucos horários antes do Natal.", idea: "", media: [] },
  ],
  traffic: {
    budget_cents: 60000, total_cents: 60000, notes: [], audience: "25 a 55 anos, até 6 km da clínica, interesse em estética e casamento",
    rule: "Se a conversa passar de R$ 15, a Kiara pausa e passa a verba para o post que está mais barato.",
    meta: { total_cents: 36000, ads: [
      { n: 0, title: "O presente que aparece nas fotos", kind: "post", day: 1, days: 10, daily_cents: 2250, why: "Tem a oferta clara e o prazo: é o post que mais tende a virar conversa." },
      { n: 2, title: "Antes e depois em 1 sessão", kind: "reels", day: 4, days: 7, daily_cents: 2250, why: "Antes e depois é a prova que convence quem ainda está em dúvida." },
    ] },
    google: { daily_cents: 2400, days: 10, total_cents: 24000, final_url: "https://www.clinicasorriso.com.br",
      keywords: ["clareamento dental", "clareamento dental preço", "dentista perto de mim", "clareamento a laser", "clínica odontológica", "dentista estético", "clareamento em consultório", "branqueamento dental"],
      negatives: ["grátis", "caseiro", "curso", "emprego", "como fazer"],
      headlines: ["Clareamento Dental de Natal", "15% Até 21 de Dezembro", "Sorriso Branco em 1 Sessão", "Agende pelo WhatsApp", "Dentistas Especialistas"],
      descriptions: ["Clareamento a laser com avaliação inclusa. Agende pelo WhatsApp hoje.", "Chegue nas festas com o sorriso mais branco. Poucos horários até o Natal."] },
    launch: null,
  },
}

/** Dev-only: Campanha completa with the traffic team's plan (fetch answered locally). */
export function CampaignPreview() {
  useState(() => {
    if (typeof window === "undefined") return false
    const real = window.fetch.bind(window)
    window.fetch = async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
      const reply = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } })
      if (url.endsWith("/api/marketing")) return reply({ clients: [{ id: ID }] })
      if (url.endsWith("/campaigns")) return reply({ campaigns: [{ id: "c1", brief: campaign.brief, status: "ready", name: "Sorriso de Natal", created_at: campaign.created_at }] })
      if (url.endsWith("/campaigns/c1")) return reply(campaign)
      return real(input, init)
    }
    return true
  })
  return <CampaignWorkspace />
}
