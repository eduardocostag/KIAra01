"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useRef, useState } from "react"
import { CalendarCheck2, LoaderCircle, TriangleAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { DEFAULT_AGENDA, type Agenda } from "@/lib/service-setup"
import { cn } from "@/lib/utils"

export type CalendarStatus = { available: boolean; connected: boolean; email: string; connected_at: string }

const DAYS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]
const LENGTHS: [number, string][] = [[30, "30 min"], [45, "45 min"], [60, "1 h"], [90, "1h30"], [120, "2 h"]]
export const CALENDAR_RETURN = "/app/settings/google-agenda"

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...init, headers: { "Content-Type": "application/json", ...init?.headers } })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(body?.error?.message || "Não foi possível concluir agora.")
  return body as T
}

/** One click: Google's window opens, the client picks the account, and Kiara reads and fills the calendar. */
export async function connectGoogleCalendar() {
  const { auth_url } = await call<{ auth_url: string }>("/api/calendar/connect", { method: "POST", body: JSON.stringify({ redirect_uri: `${window.location.origin}${CALENDAR_RETURN}` }) })
  window.location.assign(auth_url)
}

export function useCalendarStatus(preview?: CalendarStatus) {
  const [status, setStatus] = useState<CalendarStatus | null>(preview ?? null)
  useEffect(() => {
    if (preview) return
    let alive = true
    call<CalendarStatus>("/api/calendar").then((value) => { if (alive) setStatus(value) })
      .catch(() => { if (alive) setStatus({ available: false, connected: false, email: "", connected_at: "" }) })
    return () => { alive = false }
  }, [preview])
  return [status, setStatus] as const
}

/** Inside "O que a Kiara pode fazer", under Agendar horário. Hidden while Kiara's Google app is not released. */
export function GoogleAgendaSettings({ value, onChange, preview }: { value: Agenda | null; onChange: (agenda: Agenda) => void; preview?: CalendarStatus }) {
  const [status, setStatus] = useCalendarStatus(preview)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const agenda = value ?? DEFAULT_AGENDA
  const set = (changes: Partial<Agenda>) => onChange({ ...agenda, ...changes })

  if (!status || (!status.available && !status.connected)) return null

  async function connect() {
    setBusy(true); setError("")
    try { await connectGoogleCalendar() } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível abrir o Google."); setBusy(false) }
  }
  async function disconnect() {
    setBusy(true); setError("")
    try { await call("/api/calendar", { method: "DELETE" }); setStatus({ ...status!, connected: false, email: "" }) }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível desconectar.") }
    finally { setBusy(false) }
  }

  const field = "h-9 rounded-lg border bg-background px-2 text-sm"
  return <div className="ml-1 space-y-3 rounded-xl border border-primary/20 bg-primary/5 p-3">
    <div className="flex flex-wrap items-center gap-2">
      <CalendarCheck2 className="size-4 text-primary" aria-hidden="true" />
      <p className="min-w-0 flex-1 text-sm font-medium">{status.connected ? `Google Agenda conectada${status.email ? ` · ${status.email}` : ""}` : "Agenda de verdade"}</p>
      {status.connected
        ? <Button type="button" size="sm" variant="ghost" className="text-muted-foreground" disabled={busy} onClick={() => void disconnect()}>Desconectar</Button>
        : <Button type="button" size="sm" disabled={busy} onClick={() => void connect()}>{busy ? <LoaderCircle className="animate-spin" /> : null}Conectar Google Agenda</Button>}
    </div>
    {!status.connected ? <p className="text-xs text-muted-foreground">A Kiara oferece só horários livres da sua agenda e marca sozinha.</p> : <>
      <div className="flex flex-wrap gap-1" role="group" aria-label="Dias de atendimento">
        {DAYS.map((label, day) => <button key={label} type="button" aria-pressed={agenda.days.includes(day)}
          onClick={() => set({ days: agenda.days.includes(day) ? agenda.days.filter((item) => item !== day) : [...agenda.days, day].sort() })}
          className={cn("h-8 rounded-full border px-2.5 text-xs", agenda.days.includes(day) ? "border-primary bg-primary/15 font-medium" : "text-muted-foreground hover:bg-muted/50")}>{label}</button>)}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-muted-foreground">Das</span>
        <input type="time" aria-label="Início do atendimento" value={agenda.start} onChange={(event) => set({ start: event.target.value })} className={field} />
        <span className="text-muted-foreground">às</span>
        <input type="time" aria-label="Fim do atendimento" value={agenda.end} onChange={(event) => set({ end: event.target.value })} className={field} />
        <select aria-label="Duração de cada horário" value={agenda.minutes} onChange={(event) => set({ minutes: Number(event.target.value) })} className={field}>
          {LENGTHS.map(([minutes, label]) => <option key={minutes} value={minutes}>{label}</option>)}
        </select>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={agenda.confirm} onChange={(event) => set({ confirm: event.target.checked })} />
        <span>A Kiara marca o horário sozinha na agenda<span className="block text-xs text-muted-foreground">Desligado: ela oferece horários livres e você confirma.</span></span>
      </label>
      {agenda.start >= agenda.end ? <p className="text-xs text-amber-500">O fim precisa ser depois do início.</p> : null}
    </>}
    {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
  </div>
}

/** Google sends the client back here (?code=…&state=…): Kiara keeps the access and returns to Atendimento. */
export function GoogleAgendaReturn({ code, state, error }: { code: string; state: string; error: string }) {
  const router = useRouter()
  const started = useRef(false)
  const [problem, setProblem] = useState(error ? (error === "access_denied" ? "Você cancelou a autorização no Google." : "O Google não autorizou a conexão.")
    : !code || !state ? "Endereço de retorno incompleto." : "")

  useEffect(() => {
    if (problem || started.current) return
    started.current = true
    call("/api/calendar/callback", { method: "POST", body: JSON.stringify({ code, state }) })
      .then(() => router.replace("/app/settings?aba=atendimento"))
      .catch((failure) => setProblem(failure instanceof Error ? failure.message : "Não foi possível conectar a Google Agenda."))
  }, [code, state, problem, router])

  return <div className="mx-auto flex max-w-md flex-col items-center gap-4 py-16 text-center">
    {problem ? <>
      <TriangleAlert className="size-8 text-amber-400" aria-hidden="true" />
      <p role="alert" className="text-sm">{problem}</p>
      <Button asChild><Link href="/app/settings?aba=atendimento">Voltar para Atendimento</Link></Button>
    </> : <>
      <LoaderCircle className="size-8 animate-spin text-primary" aria-hidden="true" />
      <p className="text-sm text-muted-foreground">Conectando a Google Agenda…</p>
    </>}
  </div>
}
