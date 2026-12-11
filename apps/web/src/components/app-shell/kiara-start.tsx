"use client"

import Link from "next/link"
import { useEffect, useState, type ReactNode } from "react"
import { ArrowLeft, CalendarDays, Check, LoaderCircle, Megaphone, MessageCircle, Radar } from "lucide-react"
import { KiaraOrb } from "@/components/brand/kiara-orb"
import { connectGoogleCalendar, useCalendarStatus, type CalendarStatus } from "@/components/app-shell/google-agenda"
import { listServerFlows, saveServerFlow } from "@/lib/automation/server"
import { NEW_LEADS_ID, newLeadsFlow } from "@/lib/automation/new-leads"
import { EMPTY_SETUP, type ActionKind, type Goal, type Niche, type ServiceSetup } from "@/lib/service-setup"
import { forgetEnabledActions } from "@/lib/use-enabled-actions"
import type { ModuleKey } from "@/lib/modules"
import { cn } from "@/lib/utils"

const GOALS: [Exclude<Goal, "">, string][] = [["schedule", "Agendar horário"], ["visit", "Marcar visita"], ["quote", "Enviar orçamento"], ["sale", "Fechar a venda"], ["handoff", "Passar para um vendedor"]]
const TONES: ["formal" | "" | "friendly", string][] = [["formal", "Formal"], ["", "Próximo e educado"], ["friendly", "Descontraído"]]
type Wish = "anytime" | "summary" | "posts"
const WISHES: { id: Wish; label: string; module?: ModuleKey }[] = [
  { id: "anytime", label: "Responder na hora, até fora do horário" },
  { id: "summary", label: "Resumo do dia no meu WhatsApp" },
  { id: "posts", label: "Postar nas redes sem esforço", module: "marketing" },
]
/** Lines this form writes into "Outras informações"; written again on each run, the rest of the text is kept. */
const MARKS = ["Cidade:", "Instagram ou site:"]

type Profile = Record<string, unknown> & { business_name: string; offer: string; owner_whatsapp: string; answer_anytime: boolean; daily_summary: boolean }
type Form = {
  name: string; city: string; social: string; phone: string
  niche: string; nicheOther: string; goal: Exclude<Goal, ""> | ""
  services: { name: string; price: string }[]; hidePrices: boolean; hours: string; tone: "" | "formal" | "friendly"
  query: string; places: string; limit: number; weekly: boolean
  wishes: Wish[]; neverSay: string
}
export type StartPreview = { step: number; setup?: Partial<ServiceSetup>; niches: Niche[]; calendar?: CalendarStatus; done?: boolean }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(body?.error?.message || body?.detail || "Não foi possível salvar. Tente de novo.")
  return body as T
}

const blankForm = (): Form => ({ name: "", city: "", social: "", phone: "", niche: "", nicheOther: "", goal: "", services: [{ name: "", price: "" }, { name: "", price: "" }, { name: "", price: "" }],
  hidePrices: false, hours: "", tone: "", query: "", places: "", limit: 20, weekly: true, wishes: ["anytime"], neverSay: "" })

const markLine = (extra: string, mark: string) => extra.split("\n").find((line) => line.startsWith(mark))?.slice(mark.length).trim() ?? ""
/** A Brazilian number with country code, or "" (the profile only accepts 10 to 15 digits). */
function phoneDigits(value: string): string {
  const digits = value.replace(/\D/g, "")
  if (digits.length === 10 || digits.length === 11) return `55${digits}`
  return digits.length >= 12 && digits.length <= 15 ? digits : ""
}

/** Começar: five short steps that configure the whole workspace (attendance, company, weekly leads) in one go. */
export function KiaraStart({ modules, preview }: { modules: readonly ModuleKey[]; preview?: StartPreview }) {
  const hasLeads = modules.includes("leads")
  const steps = hasLeads ? 5 : 4
  const [step, setStep] = useState(preview?.step ?? 1)
  const [form, setForm] = useState<Form>(() => preview?.setup?.niche ? { ...blankForm(), niche: preview.setup.niche, name: "Sorriso Centro", city: "Campinas, SP" } : blankForm())
  const [setup, setSetup] = useState<ServiceSetup>({ ...EMPTY_SETUP, ...preview?.setup })
  const [profile, setProfile] = useState<Profile | null>(null)
  const [niches, setNiches] = useState<Niche[]>(preview?.niches ?? [])
  const [loading, setLoading] = useState(!preview)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const [done, setDone] = useState<string[] | null>(preview?.done ? ["Atendimento no WhatsApp: Odontologia, 3 serviços, agenda avaliação", "Empresa: Sorriso Centro", "Leads novos toda segunda: até 20 em Campinas, SP", "Resposta na hora, até fora do horário"] : null)
  const [calendar] = useCalendarStatus(preview ? preview.calendar ?? { available: false, connected: false, email: "", connected_at: "" } : undefined)

  // Start from what the workspace already has, so running it again edits instead of starting over.
  useEffect(() => {
    if (preview) return
    let alive = true
    Promise.all([
      call<{ setup: ServiceSetup; niches: Niche[] }>("/api/sales/service"),
      call<Profile>("/api/sales/profile").catch(() => null),
      hasLeads ? listServerFlows().catch(() => []) : Promise.resolve([]),
    ]).then(([service, savedProfile, flows]) => {
      if (!alive) return
      const current = { ...EMPTY_SETUP, ...service.setup }
      const hunt = flows.find((flow) => flow.id === NEW_LEADS_ID)?.nodes.find((node) => node.type === "hunter.search")
      setSetup(current); setNiches(service.niches ?? []); setProfile(savedProfile)
      setForm((base) => ({
        ...base,
        name: savedProfile?.business_name ?? "", city: markLine(current.extra, MARKS[0]), social: markLine(current.extra, MARKS[1]),
        phone: savedProfile?.owner_whatsapp ?? "", niche: current.niche, nicheOther: current.niche_other, goal: current.goal,
        services: [...current.services, ...base.services].slice(0, Math.max(3, current.services.length)), hidePrices: current.hide_prices,
        hours: current.hours, tone: current.tone, neverSay: current.never_say,
        ...(hunt ? { query: String(hunt.config.query ?? ""), places: String(hunt.config.location ?? ""), limit: Number(hunt.config.limit ?? 20) } : {}),
        wishes: [...(savedProfile?.answer_anytime || !savedProfile ? ["anytime" as Wish] : []), ...(savedProfile?.daily_summary ? ["summary" as Wish] : [])],
      }))
    }).catch((reason) => { if (alive) setError(reason instanceof Error ? reason.message : "Não foi possível carregar.") })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [preview, hasLeads])

  const niche = niches.find((item) => item.id === form.niche)
  const goal = form.goal || niche?.goal || ""
  const set = (changes: Partial<Form>) => { setForm((current) => ({ ...current, ...changes })); setError("") }
  const wishes = WISHES.filter((wish) => !wish.module || modules.includes(wish.module))
  const leadsStep = hasLeads ? 4 : 0
  const lastStep = steps

  function check(): string {
    if (step === 1 && form.name.trim().length < 2) return "Escreva o nome da empresa."
    if (step === 2 && !form.niche) return "Escolha o seu nicho."
    if (step === 2 && form.niche === "outro" && form.nicheOther.trim().length < 2) return "Diga qual é o seu ramo."
    if (step === lastStep && form.wishes.includes("summary") && !phoneDigits(form.phone)) return "Para o resumo do dia, coloque seu WhatsApp no passo 1."
    return ""
  }

  function next() {
    const problem = check()
    if (problem) { setError(problem); return }
    if (step === 1 && !form.places) set({ places: form.city })
    if (step < lastStep) { setStep(step + 1); setError(""); return }
    void finish()
  }

  async function finish() {
    if (preview) { setDone([]); return }
    setSaving(true); setError("")
    const summary: string[] = []
    try {
      const services = form.services.map((item) => ({ name: item.name.trim(), price: item.price.trim() })).filter((item) => item.name)
      const kept = setup.extra.split("\n").filter((line) => !MARKS.some((mark) => line.startsWith(mark)))
      const extra = [form.city.trim() ? `${MARKS[0]} ${form.city.trim()}` : "", form.social.trim() ? `${MARKS[1]} ${form.social.trim()}` : "", ...kept].filter(Boolean).join("\n").slice(0, 4000)
      // Booking a time or a visit turns on "Agendar horário"; otherwise the niche decides, as before.
      const nicheActions: ActionKind[] = niche?.actions ?? []
      const actions = goal === "schedule" || goal === "visit" ? Array.from(new Set<ActionKind>([...(setup.actions ?? nicheActions), "schedule"])) : setup.actions
      const saved = await call<{ setup: ServiceSetup }>("/api/sales/service", { method: "PUT", body: JSON.stringify({ ...setup,
        niche: form.niche, niche_other: form.niche === "outro" ? form.nicheOther.trim() : "", goal: form.goal, services, hide_prices: form.hidePrices,
        hours: form.hours.trim(), tone: form.tone, never_say: form.neverSay.trim(), extra, actions }) })
      setSetup({ ...EMPTY_SETUP, ...saved.setup }); forgetEnabledActions()
      const label = form.niche === "outro" ? form.nicheOther.trim() : niche?.label ?? ""
      summary.push(`Atendimento no WhatsApp: ${label}${services.length ? `, ${services.length} ${services.length === 1 ? "serviço" : "serviços"}` : ""}${goal ? `, ${GOALS.find(([id]) => id === goal)?.[1].toLowerCase()}` : ""}`)

      const base = profile ?? await call<Profile>("/api/sales/profile")
      const phone = phoneDigits(form.phone)
      await call("/api/sales/profile", { method: "PUT", body: JSON.stringify({
        business_name: form.name.trim(), sender_name: base.sender_name ?? "", offer: String(base.offer ?? "").trim() || services.map((item) => item.price ? `${item.name} (${item.price})` : item.name).join(", ").slice(0, 4000),
        tone: base.tone ?? "", follow_up_hours: base.follow_up_hours ?? 48, contact_start: base.contact_start ?? "09:00", contact_end: base.contact_end ?? "18:00", templates: base.templates ?? {},
        average_deal_cents: base.average_deal_cents ?? 0, segment: base.segment ?? "", owner_whatsapp: phone || (form.phone.trim() ? base.owner_whatsapp : ""),
        daily_summary: form.wishes.includes("summary") && Boolean(phone), daily_summary_hour: base.daily_summary_hour ?? 8, answer_anytime: form.wishes.includes("anytime"),
      }) })
      summary.push(`Empresa: ${form.name.trim()}`)
      if (form.wishes.includes("anytime")) summary.push("Resposta na hora, até fora do horário")
      if (form.wishes.includes("summary") && phone) summary.push("Resumo do dia no seu WhatsApp às 8h")

      if (hasLeads && form.query.trim().length >= 2) {
        const weekly = form.weekly
        await saveServerFlow(newLeadsFlow({ query: form.query.trim(), location: form.places.trim() || form.city.trim(), limit: form.limit, weekday: "1", market: "b2b", sources: "google_maps,web" }), weekly)
        if (weekly) summary.push(`Leads novos toda segunda: até ${form.limit} ${form.query.trim()}${form.places.trim() || form.city.trim() ? ` em ${form.places.trim() || form.city.trim()}` : ""}`)
      }
      setDone(summary)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível salvar. Tente de novo.")
    } finally { setSaving(false) }
  }

  if (loading) return <Shell><div className="grid flex-1 place-items-center"><LoaderCircle className="size-6 animate-spin text-primary" aria-label="Carregando" /></div></Shell>

  if (done) {
    const nextSteps = [
      modules.includes("whatsapp") ? { href: "/app/whatsapp/config", label: "Conectar o WhatsApp", icon: MessageCircle } : null,
      modules.includes("leads") ? { href: "/app/hunter", label: "Buscar leads agora", icon: Radar } : null,
      modules.includes("marketing") && form.wishes.includes("posts") ? { href: "/app/marketing", label: "Montar minha marca e posts", icon: Megaphone } : null,
    ].filter((item): item is { href: string; label: string; icon: typeof Radar } => Boolean(item))
    const offerCalendar = calendar && calendar.available && !calendar.connected && (goal === "schedule" || goal === "visit")
    return <Shell>
      <div className="flex flex-1 flex-col items-center gap-5 px-5 py-8 text-center">
        <KiaraOrb size="lg" mood="acting" />
        <div className="space-y-1.5">
          <h1 className="text-2xl font-semibold">Perfil pronto!</h1>
          <p className="text-sm text-muted-foreground">Já deixei configurado:</p>
        </div>
        <ul className="w-full max-w-md space-y-2 text-left">
          {done.map((line) => <li key={line} className="flex gap-2.5 rounded-xl border bg-card p-3 text-sm"><Check className="mt-0.5 size-4 shrink-0 text-emerald-500" aria-hidden="true" />{line}</li>)}
        </ul>
        {offerCalendar || nextSteps.length ? <div className="w-full max-w-md space-y-2">
          <p className="text-left text-xs font-medium uppercase tracking-wide text-muted-foreground">Próximos passos</p>
          {offerCalendar ? <button type="button" onClick={() => void connectGoogleCalendar().catch((reason) => setError(reason instanceof Error ? reason.message : "Não foi possível abrir o Google."))}
            className="flex min-h-12 w-full items-center gap-3 rounded-xl border px-4 text-left text-sm font-medium hover:bg-muted/50"><CalendarDays className="size-4 text-primary" aria-hidden="true" />Ligar minha Google Agenda</button> : null}
          {nextSteps.map(({ href, label, icon: Icon }) => <Link key={href} href={href} className="flex min-h-12 items-center gap-3 rounded-xl border px-4 text-sm font-medium hover:bg-muted/50"><Icon className="size-4 text-primary" aria-hidden="true" />{label}</Link>)}
        </div> : null}
        {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
        <p className="text-xs text-muted-foreground">Tudo pode ser ajustado depois em Configurações.</p>
        <Link href="/app" className="inline-flex min-h-12 w-full max-w-md items-center justify-center rounded-xl bg-primary px-5 font-semibold text-primary-foreground hover:bg-primary/90">Ir para o início</Link>
      </div>
    </Shell>
  }

  const chip = (on: boolean) => cn("min-h-11 rounded-full border px-4 text-sm transition-colors", on ? "border-primary bg-primary/10 font-medium text-foreground" : "bg-card hover:bg-muted/50")
  const input = "h-12 w-full min-w-0 rounded-xl border bg-card px-3.5 text-[15px] outline-none focus:border-primary"
  return <Shell>
    <header className="space-y-3 px-5 pt-5">
      <div className="flex items-center gap-3">
        <KiaraOrb size="sm" />
        <span className="text-sm font-semibold tracking-[0.18em]">KIARA</span>
        <span className="ml-auto text-xs text-muted-foreground">Passo {step} de {steps}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true"><div className="h-full rounded-full bg-primary transition-all" style={{ width: `${(step / steps) * 100}%` }} /></div>
    </header>

    <form className="flex flex-1 flex-col" onSubmit={(event) => { event.preventDefault(); next() }}>
      <div className="flex-1 space-y-4 px-5 py-6">
        {step === 1 ? <>
          <Title text="Conte sobre sua empresa" hint="A Kiara usa isso para se apresentar e atender no seu nome." />
          <Field label="Nome da empresa"><input className={input} value={form.name} maxLength={160} onChange={(event) => set({ name: event.target.value })} placeholder="Ex.: Sorriso Centro" autoFocus /></Field>
          <Field label="Cidade"><input className={input} value={form.city} maxLength={120} onChange={(event) => set({ city: event.target.value })} placeholder="Ex.: Campinas, SP" /></Field>
          <Field label="Instagram ou site (opcional)"><input className={input} value={form.social} maxLength={200} onChange={(event) => set({ social: event.target.value })} placeholder="@suaempresa" /></Field>
          <Field label="Seu WhatsApp, para avisos (opcional)"><input className={input} value={form.phone} maxLength={20} inputMode="tel" onChange={(event) => set({ phone: event.target.value })} placeholder="(19) 99999-9999" /></Field>
        </> : null}

        {step === 2 ? <>
          <Title text="Qual é o seu nicho?" />
          <div className="flex flex-wrap gap-2">
            {[...niches, { id: "outro", label: "Outro" } as Niche].map((item) => <button key={item.id} type="button" aria-pressed={form.niche === item.id} className={chip(form.niche === item.id)}
              onClick={() => set({ niche: item.id, goal: "" })}>{item.label}</button>)}
          </div>
          {form.niche === "outro" ? <input className={input} value={form.nicheOther} maxLength={80} onChange={(event) => set({ nicheOther: event.target.value })} placeholder="Qual é o seu ramo? Ex.: pet shop" aria-label="Seu ramo" /> : null}
          {form.niche ? <>
            <p className="pt-2 text-sm font-medium">Quando chamarem no WhatsApp, a Kiara deve:</p>
            <div className="flex flex-wrap gap-2">
              {GOALS.map(([id, label]) => <button key={id} type="button" aria-pressed={goal === id} className={chip(goal === id)} onClick={() => set({ goal: id })}>{label}</button>)}
            </div>
            {niche && !form.goal ? <p className="text-xs text-primary">Sugerido para {niche.label}. Pode trocar.</p> : null}
          </> : null}
        </> : null}

        {step === 3 ? <>
          <Title text="O que você vende e quanto custa" hint="Pode deixar em branco o que não souber agora." />
          <div className="space-y-2">
            {form.services.map((item, index) => <div key={index} className="grid grid-cols-[minmax(0,2fr)_minmax(0,1fr)] gap-2">
              <input className={input} value={item.name} maxLength={120} aria-label={`Serviço ${index + 1}`} placeholder={niche?.examples[index]?.[0] ?? "Serviço ou produto"}
                onChange={(event) => set({ services: form.services.map((row, at) => at === index ? { ...row, name: event.target.value } : row) })} />
              <input className={input} value={item.price} maxLength={60} aria-label={`Preço ${index + 1}`} placeholder={niche?.examples[index]?.[1] ?? "Preço"}
                onChange={(event) => set({ services: form.services.map((row, at) => at === index ? { ...row, price: event.target.value } : row) })} />
            </div>)}
            {form.services.length < 10 ? <button type="button" className="text-sm font-medium text-primary" onClick={() => set({ services: [...form.services, { name: "", price: "" }] })}>+ Outro serviço</button> : null}
          </div>
          <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="size-4 accent-[var(--primary)]" checked={form.hidePrices} onChange={(event) => set({ hidePrices: event.target.checked })} />Não informar preços pelo WhatsApp</label>
          <Field label="Dias e horários de atendimento"><input className={input} value={form.hours} maxLength={300} onChange={(event) => set({ hours: event.target.value })} placeholder="Ex.: seg a sex, 8h às 18h; sáb até 12h" /></Field>
          <p className="text-sm font-medium">Jeito de falar</p>
          <div className="flex flex-wrap gap-2">{TONES.map(([id, label]) => <button key={label} type="button" aria-pressed={form.tone === id} className={chip(form.tone === id)} onClick={() => set({ tone: id })}>{label}</button>)}</div>
        </> : null}

        {step === leadsStep ? <>
          <Title text="Que empresas você quer como clientes?" hint="A Kiara busca toda segunda e coloca no seu CRM. Se você atende só o público final, pode pular." />
          <Field label="Tipo de empresa"><input className={input} value={form.query} maxLength={120} onChange={(event) => set({ query: event.target.value })} placeholder="Ex.: academias, clínicas, restaurantes" /></Field>
          <Field label="Cidades ou bairros"><input className={input} value={form.places} maxLength={120} onChange={(event) => set({ places: event.target.value })} placeholder="Ex.: Campinas, Valinhos" /></Field>
          <p className="text-sm font-medium">Leads novos por semana</p>
          <div className="flex flex-wrap gap-2">{[10, 20, 30].map((value) => <button key={value} type="button" aria-pressed={form.limit === value} className={chip(form.limit === value)} onClick={() => set({ limit: value })}>até {value}</button>)}</div>
          <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="size-4 accent-[var(--primary)]" checked={form.weekly} onChange={(event) => set({ weekly: event.target.checked })} />Buscar toda semana sozinha</label>
        </> : null}

        {step === lastStep ? <>
          <Title text="O que você espera da Kiara?" hint="Ela já liga o que você marcar." />
          <div className="flex flex-wrap gap-2">
            {wishes.map((wish) => { const on = form.wishes.includes(wish.id); return <button key={wish.id} type="button" aria-pressed={on} className={chip(on)}
              onClick={() => set({ wishes: on ? form.wishes.filter((item) => item !== wish.id) : [...form.wishes, wish.id] })}>{on ? <Check className="mr-1.5 inline size-3.5 text-primary" aria-hidden="true" /> : null}{wish.label}</button> })}
          </div>
          <Field label="Algo que ela nunca deve dizer ou prometer? (opcional)"><input className={input} value={form.neverSay} maxLength={600} onChange={(event) => set({ neverSay: event.target.value })} placeholder="Ex.: não dar desconto, não prometer prazo" /></Field>
        </> : null}
        {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      </div>

      <div className="sticky bottom-0 flex gap-2.5 border-t bg-background/90 px-5 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-3 backdrop-blur">
        {step > 1 ? <button type="button" onClick={() => { setStep(step - 1); setError("") }} aria-label="Voltar" className="grid size-12 shrink-0 place-items-center rounded-xl border bg-card hover:bg-muted/50"><ArrowLeft className="size-4" aria-hidden="true" /></button>
          : <Link href="/app" className="inline-flex min-h-12 shrink-0 items-center rounded-xl border bg-card px-4 text-sm font-medium hover:bg-muted/50">Depois</Link>}
        <button type="submit" disabled={saving} className="inline-flex min-h-12 flex-1 items-center justify-center gap-2 rounded-xl bg-primary px-5 font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-60">
          {saving ? <LoaderCircle className="size-4 animate-spin" aria-hidden="true" /> : null}{step === lastStep ? "Configurar minha Kiara" : step === leadsStep && !form.query.trim() ? "Pular" : "Continuar"}
        </button>
      </div>
    </form>
  </Shell>
}

function Shell({ children }: { children: ReactNode }) {
  return <main className="mx-auto flex min-h-[100dvh] w-full max-w-xl flex-col pt-[env(safe-area-inset-top)]">{children}</main>
}

function Title({ text, hint }: { text: string; hint?: string }) {
  return <div className="space-y-1"><h1 className="text-2xl font-semibold leading-tight">{text}</h1>{hint ? <p className="text-sm text-muted-foreground">{hint}</p> : null}</div>
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block space-y-1.5"><span className="text-sm text-muted-foreground">{label}</span>{children}</label>
}
