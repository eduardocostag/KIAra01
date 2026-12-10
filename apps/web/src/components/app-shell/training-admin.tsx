"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { Check, GraduationCap, LoaderCircle, Play, RefreshCw, Sparkles, X } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"

/** Administração → Treinamento: what Kiara studies (by role), notes suggested from won and lost deals,
 *  and the exam that answers each scenario without and with the training and grades both. */
type Note = { id: string | null; source: string; status: string; path: string; title: string; roles: string[]; body: string; reason?: string }
type Exam = { with_grade: number | null; without_grade: number | null; with_reply: string; without_reply: string; missing: string; at: string }
type Scenario = { name: string; title: string; role: string; conversation: string; last: Exam | null }
export type TrainingOverview = { notes: Note[]; suggestions: Note[]; scenarios: Scenario[] }

const ROLE_LABEL: Record<string, string> = {
  todos: "Base", sdr: "SDR", closer: "Closer", whatsapp: "WhatsApp", trafego: "Tráfego", marketing: "Marketing",
}
const SOURCE_LABEL: Record<string, string> = { kiara: "Kiara", vault: "Obsidian", learned: "Aprendida" }

async function call<T>(path: string, method: "GET" | "POST" = "GET"): Promise<T> {
  const response = await fetch(`/api/admin/training${path}`, { method, cache: "no-store" })
  const body = await response.json().catch(() => null) as (T & { error?: { message?: string } | string }) | null
  if (!response.ok || !body) {
    const error = body?.error
    throw new Error(typeof error === "string" ? error : error?.message || "Não foi possível concluir agora.")
  }
  return body
}

function grade(value: number | null | undefined) {
  return value === null || value === undefined ? "–" : value.toLocaleString("pt-BR", { maximumFractionDigits: 1 })
}

/** `initial`: sample data for the UI preview (no request is made). */
export function TrainingAdmin({ initial }: { initial?: TrainingOverview } = {}) {
  const [data, setData] = useState<TrainingOverview | null>(initial ?? null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState("")
  const [open, setOpen] = useState<string | null>(null)
  const [role, setRole] = useState("closer")

  const load = useCallback(() => call<TrainingOverview>("").then((next) => { setData(next); setError("") }, (problem: Error) => setError(problem.message)), [])
  useEffect(() => {
    if (initial) return
    let alive = true
    call<TrainingOverview>("").then((next) => { if (alive) setData(next) }, (problem: Error) => { if (alive) setError(problem.message) })
    return () => { alive = false }
  }, [initial])

  async function act(key: string, path: string) {
    setBusy(key)
    setError("")
    try {
      await call(path, "POST")
      await load()
    } catch (problem) {
      setError((problem as Error).message)
    } finally {
      setBusy("")
    }
  }

  const roles = useMemo(() => {
    const counts = new Map<string, number>()
    for (const note of data?.notes ?? []) for (const item of note.roles) counts.set(item, (counts.get(item) ?? 0) + 1)
    return [...counts.entries()].sort((a, b) => b[1] - a[1])
  }, [data])
  const shown = (data?.notes ?? []).filter((note) => note.roles.includes(role))

  if (!data) {
    return <Card><CardContent className="grid min-h-52 place-items-center p-8 text-center text-sm text-muted-foreground">
      {error ? <div><p>{error}</p><Button className="mt-3" variant="outline" onClick={() => void load()}><RefreshCw />Tentar de novo</Button></div> : <LoaderCircle className="size-6 animate-spin" />}
    </CardContent></Card>
  }

  return <div className="space-y-5">
    {error ? <p className="rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">{error}</p> : null}

    <Card className="gap-0 py-0">
      <CardHeader className="border-b p-5 sm:p-6">
        <CardTitle className="flex items-center gap-2"><GraduationCap className="size-5" />Prova da Kiara</CardTitle>
        <CardDescription>Cada cenário é respondido sem e com o treinamento, e uma avaliadora dá nota de 0 a 10.</CardDescription>
      </CardHeader>
      <CardContent className="divide-y p-0">
        {data.scenarios.map((item) => {
          const last = item.last
          const gain = last && last.with_grade !== null && last.without_grade !== null ? last.with_grade - last.without_grade : null
          return <div key={item.name} className="p-4 sm:px-6">
            <div className="flex flex-wrap items-center gap-3">
              <div className="min-w-0 flex-1">
                <p className="font-medium">{item.title}</p>
                <p className="text-xs text-muted-foreground">{ROLE_LABEL[item.role] ?? item.role}</p>
              </div>
              {last ? <button type="button" className="text-right text-sm" onClick={() => setOpen(open === item.name ? null : item.name)}>
                <span className="text-muted-foreground">{grade(last.without_grade)} → </span>
                <span className="font-semibold">{grade(last.with_grade)}</span>
                {gain !== null ? <Badge variant="outline" className={gain >= 0 ? "ml-2 text-emerald-500" : "ml-2 text-destructive"}>{gain >= 0 ? "+" : ""}{grade(gain)}</Badge> : null}
              </button> : <span className="text-sm text-muted-foreground">Sem prova</span>}
              <Button size="sm" variant="outline" disabled={!!busy} onClick={() => void act(`exam:${item.name}`, `/exam/${item.name}`)}>
                {busy === `exam:${item.name}` ? <LoaderCircle className="animate-spin" /> : <Play />}Rodar prova
              </Button>
            </div>
            {open === item.name && last ? <div className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
              <div className="rounded-xl border p-3"><p className="mb-1 text-xs text-muted-foreground">Sem treinamento · {grade(last.without_grade)}</p><p className="whitespace-pre-wrap">{last.without_reply}</p></div>
              <div className="rounded-xl border border-primary/40 p-3"><p className="mb-1 text-xs text-muted-foreground">Com treinamento · {grade(last.with_grade)}</p><p className="whitespace-pre-wrap">{last.with_reply}</p></div>
              {last.missing ? <p className="text-xs text-muted-foreground sm:col-span-2">Faltou: {last.missing}</p> : null}
            </div> : null}
          </div>
        })}
      </CardContent>
    </Card>

    <Card className="gap-0 py-0">
      <CardHeader className="flex flex-col gap-3 border-b p-5 sm:flex-row sm:items-start sm:justify-between sm:p-6">
        <div>
          <CardTitle className="flex items-center gap-2"><Sparkles className="size-5" />Sugestões das vendas</CardTitle>
          <CardDescription>Quando o mesmo motivo de perda se repete em várias empresas, a Kiara escreve uma nota. Ela só vale depois de aprovada.</CardDescription>
        </div>
        <Button size="sm" variant="outline" className="shrink-0" disabled={!!busy} onClick={() => void act("suggest", "/suggest")}>
          {busy === "suggest" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}Pedir sugestão agora
        </Button>
      </CardHeader>
      <CardContent className="divide-y p-0">
        {data.suggestions.length ? data.suggestions.map((note) => <div key={note.id} className="space-y-3 p-4 sm:px-6">
          <div className="flex flex-wrap items-start gap-3">
            <div className="min-w-0 flex-1">
              <p className="font-medium">{note.title}</p>
              {note.reason ? <p className="text-xs text-muted-foreground">{note.reason}</p> : null}
            </div>
            <Button size="sm" disabled={!!busy} onClick={() => void act(`ok:${note.id}`, `/notes/${note.id}/approve`)}>
              {busy === `ok:${note.id}` ? <LoaderCircle className="animate-spin" /> : <Check />}Aprovar
            </Button>
            <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => void act(`no:${note.id}`, `/notes/${note.id}/discard`)}>
              <X />Descartar
            </Button>
          </div>
          <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-xl bg-muted/40 p-3 font-sans text-sm">{note.body}</pre>
        </div>) : <p className="p-6 text-sm text-muted-foreground">Nenhuma sugestão esperando.</p>}
      </CardContent>
    </Card>

    <Card className="gap-0 py-0">
      <CardHeader className="border-b p-5 sm:p-6">
        <CardTitle>O que a Kiara estuda</CardTitle>
        <CardDescription>Notas da Kiara, do Obsidian (pasta Ensinar a Kiara/Treinamento) e aprovadas das vendas.</CardDescription>
        <div className="flex flex-wrap gap-2 pt-2">
          {roles.map(([key, count]) => <Button key={key} size="sm" variant={role === key ? "default" : "outline"} onClick={() => setRole(key)}>
            {ROLE_LABEL[key] ?? key} · {count}
          </Button>)}
        </div>
      </CardHeader>
      <CardContent className="divide-y p-0">
        {shown.map((note) => <details key={note.path} className="group px-4 py-3 sm:px-6">
          <summary className="flex cursor-pointer list-none items-center gap-2 text-sm">
            <span className="min-w-0 flex-1 truncate font-medium">{note.title}</span>
            <Badge variant="outline">{SOURCE_LABEL[note.source] ?? note.source}</Badge>
          </summary>
          <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap rounded-xl bg-muted/40 p-3 font-sans text-sm">{note.body}</pre>
        </details>)}
      </CardContent>
    </Card>
  </div>
}
