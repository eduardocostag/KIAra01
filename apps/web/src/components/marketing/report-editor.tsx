"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useCallback, useEffect, useState } from "react"
import { ArrowLeft, Check, Copy, ExternalLink, EyeOff, LoaderCircle, Printer, Save, Send, Sparkles, Trash2 } from "lucide-react"
import { marketingCall } from "@/components/marketing/reports-workspace"
import { PrintOnly, ReportPrintStyles } from "@/components/marketing/report-print"
import { ReportView } from "@/components/marketing/report-view"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { EMPTY_RESULTS, monthLabel, RESULT_FIELDS, type AgencyClient, type Report, type ReportResults } from "@/lib/marketing"

const capitalized = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

export function ReportEditor({ reportId }: { reportId: string }) {
  const router = useRouter()
  const [report, setReport] = useState<Report | null>(null)
  const [client, setClient] = useState<AgencyClient | null>(null)
  const [form, setForm] = useState({ results: EMPTY_RESULTS, summary: "", highlights: "", next_steps: "" })
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState<"save" | "publish" | "unpublish" | "ai" | "delete" | null>(null)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [copied, setCopied] = useState(false)

  const apply = useCallback((next: Report) => {
    setReport(next)
    setForm({ results: { ...EMPTY_RESULTS, ...next.results }, summary: next.summary, highlights: next.highlights, next_steps: next.next_steps })
    setDirty(false)
  }, [])

  useEffect(() => {
    Promise.all([marketingCall<{ report: Report }>(`/reports/${reportId}`), marketingCall<{ clients: AgencyClient[] }>("")])
      .then(([body, data]) => { apply(body.report); setClient(data.clients.find((entry) => entry.id === body.report.client_id) ?? null) })
      .catch((problem) => setError(problem instanceof Error ? problem.message : "Não foi possível abrir o relatório."))
  }, [reportId, apply])

  const setResult = (key: keyof ReportResults, value: string) => { setForm((current) => ({ ...current, results: { ...current.results, [key]: value } })); setDirty(true) }
  const setText = (key: "summary" | "highlights" | "next_steps", value: string) => { setForm((current) => ({ ...current, [key]: value })); setDirty(true) }

  async function save(status: "draft" | "published", kind: "save" | "publish" | "unpublish") {
    setBusy(kind); setError(""); setNotice("")
    try {
      const body = await marketingCall<{ report: Report }>(`/reports/${reportId}`, { method: "PUT", body: JSON.stringify({ ...form, status }) })
      apply(body.report)
      setNotice(kind === "publish" ? "Publicado: o cliente já vê este relatório no link dele." : kind === "unpublish" ? "O cliente não vê mais este relatório." : "Salvo.")
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível salvar.") } finally { setBusy(null) }
  }

  async function regenerate() {
    if (!report) return
    if ((dirty || report.summary) && !window.confirm("A Kiara vai reescrever o resumo, os destaques e os próximos passos com os números atualizados. Os resultados que você digitou ficam. Continuar?")) return
    setBusy("ai"); setError(""); setNotice("")
    try {
      const body = await marketingCall<{ report: Report }>("/reports", { method: "POST", body: JSON.stringify({ client_id: report.client_id, month: report.month, results: form.results }) })
      apply(body.report); setNotice("Texto reescrito com os números atualizados. Revise e salve ou publique.")
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível reescrever.") } finally { setBusy(null) }
  }

  async function remove() {
    if (!window.confirm("Excluir este relatório? Se estiver publicado, o cliente deixa de ver.")) return
    setBusy("delete")
    try { await marketingCall(`/reports/${reportId}`, { method: "DELETE" }); router.push("/app/marketing/relatorios") }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível excluir."); setBusy(null) }
  }

  if (!report) return <div className="mx-auto max-w-5xl">{error ? <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : <div className="h-64 animate-pulse rounded-2xl border bg-muted/20" />}</div>

  const preview: Report = { ...report, ...form }
  const publicUrl = client?.approval_token && typeof window !== "undefined" ? `${window.location.origin}/aprovar/${client.approval_token}/relatorio/${report.id}` : ""
  const published = report.status === "published"
  return <div className="mx-auto w-full max-w-7xl space-y-5">
    <ReportPrintStyles />
    <PrintOnly><ReportView report={preview} clientName={client?.name ?? ""} /></PrintOnly>
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex w-full min-w-0 items-center gap-2 lg:w-auto lg:flex-1">
        <Button variant="ghost" size="sm" asChild><Link href="/app/marketing/relatorios" aria-label="Voltar para relatórios"><ArrowLeft /><span className="max-sm:hidden">Relatórios</span></Link></Button>
        <div className="min-w-0 flex-1"><h1 className="truncate text-xl font-semibold">{client?.name ?? "Cliente"} · {capitalized(monthLabel(report.month))}</h1>
          <p className="text-xs text-muted-foreground">{published ? "Publicado: aparece no link do cliente" : "Rascunho: só a agência vê"}{dirty ? " · alterações não salvas" : ""}</p></div>
      </div>
      <Button variant="outline" size="sm" onClick={() => void regenerate()} disabled={busy !== null}>{busy === "ai" ? <LoaderCircle className="animate-spin" /> : <Sparkles />}Reescrever com IA</Button>
      <Button variant="outline" size="sm" onClick={() => window.print()}><Printer />Salvar PDF</Button>
      {published ? <Button variant="outline" size="sm" onClick={() => void save("draft", "unpublish")} disabled={busy !== null}><EyeOff />Despublicar</Button> : null}
      <Button variant={published ? "default" : "outline"} size="sm" onClick={() => void save(report.status, "save")} disabled={busy !== null || !dirty}>{busy === "save" ? <LoaderCircle className="animate-spin" /> : <Save />}Salvar</Button>
      {!published ? <Button size="sm" onClick={() => void save("published", "publish")} disabled={busy !== null}>{busy === "publish" ? <LoaderCircle className="animate-spin" /> : <Send />}Publicar para o cliente</Button> : null}
    </div>
    {error ? <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p> : null}
    {notice ? <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-400/10 p-3 text-sm text-emerald-200">{notice}</p> : null}
    {published ? <div className="flex flex-wrap items-center gap-2 rounded-2xl border p-3 text-sm">
      {publicUrl ? <>
        <span className="text-muted-foreground">Link do cliente:</span>
        <Input readOnly value={publicUrl} className="h-8 min-w-0 flex-1" onFocus={(event) => event.currentTarget.select()} aria-label="Link do relatório" />
        <Button size="sm" variant="outline" onClick={async () => { try { await navigator.clipboard.writeText(publicUrl); setCopied(true) } catch { /* select and copy */ } }}>{copied ? <Check /> : <Copy />}{copied ? "Copiado" : "Copiar"}</Button>
        <Button size="sm" variant="ghost" asChild><a href={publicUrl} target="_blank" rel="noreferrer"><ExternalLink />Ver como o cliente</a></Button>
      </> : <span className="text-amber-300">Este cliente ainda não tem link de aprovação. Crie em Marketing → Clientes → Aprovação para ele ver os relatórios.</span>}
    </div> : null}

    <div className="grid gap-6 xl:grid-cols-[minmax(0,420px)_1fr]">
      <form className="space-y-5" onSubmit={(event) => { event.preventDefault(); void save(report.status, "save") }}>
        <fieldset className="space-y-3 rounded-2xl border p-4">
          <legend className="px-1 text-sm font-semibold">Resultados do mês</legend>
          <p className="text-xs text-muted-foreground">Preencha o que você mediu nas plataformas. O que ficar vazio não aparece.</p>
          <div className="grid grid-cols-2 gap-3">{RESULT_FIELDS.map(({ key, label, placeholder }) => <div key={key} className="space-y-1">
            <Label htmlFor={`rs-${key}`} className="text-xs">{label}</Label>
            <Input id={`rs-${key}`} value={form.results[key]} onChange={(event) => setResult(key, event.target.value)} maxLength={60} placeholder={placeholder} />
          </div>)}</div>
          <div className="space-y-1"><Label htmlFor="rs-other" className="text-xs">Outros resultados</Label>
            <Textarea id="rs-other" value={form.results.other} onChange={(event) => setResult("other", event.target.value)} maxLength={1500} rows={2} placeholder="Ex.: post do Natal foi o mais salvo do ano" /></div>
          <p className="text-xs text-muted-foreground">Mudou os números? Use “Reescrever com IA” para o texto considerar.</p>
        </fieldset>
        <div className="space-y-1.5"><Label htmlFor="rs-summary">Resumo</Label>
          <Textarea id="rs-summary" value={form.summary} onChange={(event) => setText("summary", event.target.value)} maxLength={6000} rows={8} /></div>
        <div className="space-y-1.5"><Label htmlFor="rs-highlights">Destaques (um por linha)</Label>
          <Textarea id="rs-highlights" value={form.highlights} onChange={(event) => setText("highlights", event.target.value)} maxLength={4000} rows={5} /></div>
        <div className="space-y-1.5"><Label htmlFor="rs-next">Próximos passos (um por linha)</Label>
          <Textarea id="rs-next" value={form.next_steps} onChange={(event) => setText("next_steps", event.target.value)} maxLength={4000} rows={5} /></div>
        <Button type="button" variant="ghost" className="text-destructive" onClick={() => void remove()} disabled={busy !== null}><Trash2 />Excluir relatório</Button>
      </form>
      <div className="min-w-0"><p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Como o cliente vê</p>
        <ReportView report={preview} clientName={client?.name ?? ""} /></div>
    </div>
  </div>
}
