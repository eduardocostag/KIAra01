"use client"

import Link from "next/link"
import { useState } from "react"
import { Check, ChevronRight, ExternalLink, FileBarChart, LoaderCircle, MessageSquareWarning, PartyPopper, Undo2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import { AssistedPost } from "@/components/marketing/assisted-post"
import { DELIVERABLE_KIND, formatDate, isImageUrl, monthLabel, type DeliverableKind } from "@/lib/marketing"

type PendingItem = { id: string; title: string; kind: DeliverableKind; channel: string; due_date: string | null; preview_url: string; caption: string
  media?: { url: string; type: "image" | "video" }[]; publish_at?: string | null; publish_targets?: string[] }
type Answered = { id: string; deliverable_id: string; decision: "approved" | "changes"; comment: string; author: string; created_at: string; title: string; kind: DeliverableKind }
export type ApprovalView = { agency: string; client: string; pending: PendingItem[]; ready?: PendingItem[]; answered: Answered[] }

/** What the agency's client sees from the approval link: each piece waiting, with approve or ask for changes. */
export type PublishedReport = { id: string; month: string }

export function ApprovalPortal({ token, initial, reports = [] }: { token: string; initial: ApprovalView; reports?: PublishedReport[] }) {
  const [pending, setPending] = useState(initial.pending)
  const [answered, setAnswered] = useState(initial.answered)
  const [author, setAuthor] = useState("")
  const total = initial.pending.length

  function done(item: PendingItem, decision: "approved" | "changes", comment: string) {
    setPending((current) => current.filter((entry) => entry.id !== item.id))
    setAnswered((current) => [{ id: `${item.id}-${Date.now()}`, deliverable_id: item.id, decision, comment, author, created_at: new Date().toISOString(), title: item.title, kind: item.kind }, ...current])
  }

  return <div className="space-y-6">
    <header className="space-y-2">
      <p className="text-[11px] font-semibold uppercase tracking-[.16em] text-primary">{initial.agency || "Sua agência"} · aprovação de conteúdo</p>
      <h1 className="text-3xl font-semibold tracking-tight">Olá, {initial.client}</h1>
      <p className="text-sm text-muted-foreground">{pending.length
        ? `${pending.length} ${pending.length === 1 ? "peça espera" : "peças esperam"} a sua aprovação. Veja cada uma e aprove ou diga o que precisa mudar.`
        : total ? "Tudo respondido. Obrigado! A agência já recebeu as suas respostas." : "Nada esperando a sua aprovação agora. Quando a agência enviar novas peças, elas aparecem neste mesmo link."}</p>
    </header>
    {pending.length ? <label className="block max-w-xs space-y-1.5 text-sm"><span className="text-muted-foreground">Seu nome (opcional)</span>
      <Input value={author} onChange={(event) => setAuthor(event.target.value)} maxLength={80} placeholder="Para a agência saber quem respondeu" /></label> : null}
    {!pending.length && total ? <div className="flex items-center gap-3 rounded-2xl border border-emerald-400/30 bg-emerald-400/10 p-4 text-sm text-emerald-200"><PartyPopper className="size-5" aria-hidden="true" />Respostas enviadas para a agência.</div> : null}
    {reports.length ? <section className="space-y-2">
      <h2 className="text-sm font-semibold text-muted-foreground">Relatórios mensais</h2>
      <ul className="divide-y rounded-2xl border">{reports.map((report) => <li key={report.id}>
        <Link href={`/aprovar/${token}/relatorio/${report.id}`} className="flex items-center gap-3 p-3 text-sm hover:bg-muted/40">
          <FileBarChart className="size-4 shrink-0 text-primary" aria-hidden="true" />
          <span className="flex-1 font-medium">Relatório de {monthLabel(report.month)}</span>
          <ChevronRight className="size-4 text-muted-foreground" aria-hidden="true" />
        </Link></li>)}</ul>
    </section> : null}
    {initial.ready?.length ? <section className="space-y-3">
      <h2 className="text-lg font-semibold">Prontos para postar</h2>
      <p className="text-sm text-muted-foreground">Chegou a hora destes posts. Pelo celular, toque em Compartilhar post, escolha o Instagram ou o Facebook, cole a legenda e publique.</p>
      <ul className="space-y-4">{initial.ready.map((item) => <li key={item.id} className="space-y-3 rounded-2xl border p-4">
        <p className="font-medium">{item.title}</p>
        {item.media?.length ? <div className="grid grid-cols-3 gap-2">{item.media.slice(0, 6).map((entry) => entry.type === "video"
          ? <video key={entry.url} src={entry.url} className="aspect-square w-full rounded-xl object-cover" muted playsInline preload="metadata" />
          // eslint-disable-next-line @next/next/no-img-element -- public file in Storage
          : <img key={entry.url} src={entry.url} alt="" className="aspect-square w-full rounded-xl object-cover" />)}</div> : null}
        <AssistedPost compact item={item} onPublished={async (link) => {
          const response = await fetch(`/api/public/aprovar/${token}/${item.id}/publicado`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ link }) })
          if (!response.ok) throw new Error((await response.json().catch(() => null))?.error?.message || "Não foi possível marcar agora.")
        }} />
      </li>)}</ul>
    </section> : null}
    <ul className="space-y-4">{pending.map((item) => <PendingCard key={item.id} token={token} item={item} author={author} onDone={done} />)}</ul>
    {answered.length ? <section className="space-y-2 pt-4">
      <h2 className="text-sm font-semibold text-muted-foreground">Respondidas recentemente</h2>
      <ul className="divide-y rounded-2xl border">{answered.map((entry) => <li key={entry.id} className="flex items-start gap-3 p-3 text-sm">
        {entry.decision === "approved" ? <Check className="mt-0.5 size-4 shrink-0 text-emerald-400" aria-hidden="true" /> : <MessageSquareWarning className="mt-0.5 size-4 shrink-0 text-amber-400" aria-hidden="true" />}
        <span className="min-w-0"><span className="block font-medium">{entry.title}</span>
          <span className="block text-xs text-muted-foreground">{entry.decision === "approved" ? "Aprovada" : `Ajuste pedido: ${entry.comment}`} · {new Date(entry.created_at).toLocaleDateString("pt-BR")}</span></span>
      </li>)}</ul>
    </section> : null}
  </div>
}

function PendingCard({ token, item, author, onDone }: { token: string; item: PendingItem; author: string; onDone: (item: PendingItem, decision: "approved" | "changes", comment: string) => void }) {
  const [asking, setAsking] = useState(false)
  const [comment, setComment] = useState("")
  const [busy, setBusy] = useState<"approved" | "changes" | null>(null)
  const [error, setError] = useState("")

  async function send(decision: "approved" | "changes") {
    if (decision === "changes" && !comment.trim()) return setError("Conte o que precisa mudar para a agência ajustar.")
    setBusy(decision); setError("")
    try {
      const response = await fetch(`/api/public/aprovar/${token}/${item.id}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ decision, comment: comment.trim(), author: author.trim() }) })
      const body = await response.json().catch(() => null)
      if (!response.ok) throw new Error(body?.error?.message || "Não foi possível enviar. Tente de novo.")
      onDone(item, decision, comment.trim())
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível enviar.") } finally { setBusy(null) }
  }

  const media = item.media ?? []
  return <li className="overflow-hidden rounded-3xl border bg-card/60">
    {media.length ? <div className={cn("grid gap-0.5 bg-black/40", media.length > 1 && "grid-cols-2")}>{media.map((file, index) => file.type === "video"
      ? <video key={file.url} src={file.url} controls playsInline preload="metadata" className="max-h-[480px] w-full object-contain" aria-label={`Vídeo ${index + 1} de ${item.title}`} />
      // eslint-disable-next-line @next/next/no-img-element -- the agency's file in Storage
      : <img key={file.url} src={file.url} alt={`Arte ${index + 1} de ${item.title}`} className="max-h-[480px] w-full object-contain" />)}</div>
    : item.preview_url && isImageUrl(item.preview_url)
      // eslint-disable-next-line @next/next/no-img-element -- the agency's own link, any host
      ? <a href={item.preview_url} target="_blank" rel="noreferrer noopener"><img src={item.preview_url} alt={`Prévia de ${item.title}`} referrerPolicy="no-referrer" className="max-h-[480px] w-full bg-black/40 object-contain" /></a> : null}
    <div className="space-y-3 p-5">
      <div>
        <h2 className="text-lg font-semibold">{item.title}</h2>
        <p className="text-xs text-muted-foreground">{DELIVERABLE_KIND[item.kind]}{item.channel ? ` · ${item.channel}` : ""}{item.publish_at ? ` · sai em ${new Date(item.publish_at).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}${item.publish_targets?.length ? ` no ${item.publish_targets.map((target) => target === "instagram" ? "Instagram" : "Facebook").join(" e ")}` : ""} depois da sua aprovação` : item.due_date ? ` · publicar em ${formatDate(item.due_date)}` : ""}</p>
      </div>
      {item.preview_url ? <a href={item.preview_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline"><ExternalLink className="size-4" aria-hidden="true" />Ver a arte / arquivo</a> : null}
      {item.caption ? <div className="whitespace-pre-wrap rounded-2xl bg-muted/30 p-3 text-sm leading-6">{item.caption}</div> : null}
      {asking ? <div className="space-y-2">
        <Textarea value={comment} onChange={(event) => setComment(event.target.value)} maxLength={2000} rows={3} autoFocus placeholder="Ex.: trocar a foto por uma da fachada e tirar o preço" aria-label={`O que mudar em ${item.title}`} />
      </div> : null}
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      <div className={cn("flex flex-wrap gap-2", asking && "justify-end")}>
        {asking ? <>
          <Button variant="ghost" onClick={() => { setAsking(false); setError("") }} disabled={busy !== null}><Undo2 />Voltar</Button>
          <Button onClick={() => void send("changes")} disabled={busy !== null}>{busy === "changes" ? <LoaderCircle className="animate-spin" /> : <MessageSquareWarning />}Enviar pedido de ajuste</Button>
        </> : <>
          <Button onClick={() => void send("approved")} disabled={busy !== null} className="bg-emerald-600 text-white hover:bg-emerald-500">{busy === "approved" ? <LoaderCircle className="animate-spin" /> : <Check />}Aprovar</Button>
          <Button variant="outline" onClick={() => setAsking(true)} disabled={busy !== null}><MessageSquareWarning />Pedir ajuste</Button>
        </>}
      </div>
    </div>
  </li>
}
