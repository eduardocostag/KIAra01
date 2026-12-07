"use client"

import { useMemo, useState } from "react"
import { Check, Download, ExternalLink, LoaderCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { buildMonthPack } from "@/lib/marketing-pack"
import { monthLabel, shiftMonth, todayIso, type AgencyClient, type Deliverable } from "@/lib/marketing"
import { zipBytes, type ZipFile } from "@/lib/zip"
import { cn } from "@/lib/utils"

const BUSINESS_SUITE = "https://business.facebook.com/latest/content_calendar"

/**
 * Pacote do mês: every post of the month as numbered files plus the captions, to schedule once in Meta Business Suite
 * (Meta's own scheduler, which then publishes by itself). Built in the browser: no Meta API and no size limit on our side.
 */
export function MonthPackDialog({ items, brand, onClose, onSaved }: { items: Deliverable[]; brand: AgencyClient; onClose: () => void; onSaved: () => void }) {
  const current = todayIso().slice(0, 7)
  const [month, setMonth] = useState(current)
  const [busy, setBusy] = useState<"zip" | "mark" | null>(null)
  const [progress, setProgress] = useState("")
  const [downloaded, setDownloaded] = useState(false)
  const [error, setError] = useState("")
  const [marked, setMarked] = useState(false)
  const pack = useMemo(() => buildMonthPack(items, month, { requireApproval: brand.require_approval, defaultTime: brand.autopilot?.publish_time }),
    [items, month, brand.require_approval, brand.autopilot?.publish_time])
  const fileCount = pack.posts.reduce((sum, post) => sum + post.files.length, 0)

  async function download() {
    setBusy("zip"); setError(""); setProgress("")
    try {
      const files: ZipFile[] = []
      const missing: string[] = []
      let done = 0
      for (const post of pack.posts) for (const file of post.files) {
        setProgress(`Baixando ${++done} de ${fileCount}…`)
        try {
          const response = await fetch(file.url, { cache: "no-store" })
          if (!response.ok) throw new Error(String(response.status))
          files.push({ name: file.name, data: new Uint8Array(await response.arrayBuffer()) })
        } catch { missing.push(`${file.name}: ${file.url}`) }
      }
      const text = pack.text + (missing.length ? `\r\n\r\nNão consegui baixar (abra o link e salve):\r\n${missing.join("\r\n")}\r\n` : "")
      files.unshift({ name: "LEIA-ME - legendas e horários.txt", data: new TextEncoder().encode(`﻿${text}`) })
      const bytes = zipBytes(files)
      const url = URL.createObjectURL(new Blob([bytes.buffer as ArrayBuffer], { type: "application/zip" }))
      const link = document.createElement("a")
      link.href = url; link.download = `kiara-posts-${month}.zip`
      document.body.append(link); link.click(); link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
      setDownloaded(true)
      setProgress(missing.length ? `Pronto. ${missing.length} arquivo(s) não baixaram; os links estão no LEIA-ME.` : "Pronto. O pacote foi para os seus downloads.")
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível montar o pacote.") }
    finally { setBusy(null) }
  }

  /** Once scheduled in Business Suite, Kiara stops the phone reminders for these posts so nothing goes out twice. */
  async function markScheduled() {
    setBusy("mark"); setError("")
    try {
      for (const post of pack.posts) {
        const item = post.item
        const note = `Agendado no Meta Business Suite para ${post.date.slice(8, 10)}/${post.date.slice(5, 7)} às ${post.time}.`
        const response = await fetch(`/api/marketing/deliverables/${item.id}`, {
          method: "PUT", headers: { "Content-Type": "application/json" }, cache: "no-store",
          body: JSON.stringify({ ...item, status: item.status === "todo" || item.status === "production" || item.status === "review" ? "approved" : item.status,
            notes: item.notes.includes(note) ? item.notes : [item.notes.trim(), note].filter(Boolean).join("\n").slice(0, 4000), publish_enabled: false }),
        })
        if (!response.ok) throw new Error((await response.json().catch(() => null))?.error?.message || "Não foi possível marcar todos.")
      }
      setMarked(true); onSaved()
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível marcar.") }
    finally { setBusy(null) }
  }

  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent className="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>Pacote do mês</DialogTitle>
        <DialogDescription>Agende tudo de uma vez no Meta Business Suite e a Meta publica sozinha.</DialogDescription>
      </DialogHeader>
      <div className="space-y-4">
        <div className="inline-flex rounded-full border p-0.5" role="radiogroup" aria-label="Mês">
          {[current, shiftMonth(current, 1)].map((value) => <button key={value} type="button" role="radio" aria-checked={month === value}
            onClick={() => { setMonth(value); setDownloaded(false); setMarked(false); setProgress("") }}
            className={cn("rounded-full px-3 py-1 text-sm", month === value ? "bg-primary text-primary-foreground" : "text-muted-foreground")}>{monthLabel(value).replace(/^./, (letter) => letter.toUpperCase())}</button>)}
        </div>
        <p className="text-sm">{pack.posts.length ? <><b>{pack.posts.length}</b> post(s) · {fileCount} arquivo(s)</> : "Nenhum post para este mês."}
          {pack.waiting ? <span className="block text-xs text-amber-300">{pack.waiting === 1 ? "1 post esperando a sua aprovação ficou de fora." : `${pack.waiting} posts esperando a sua aprovação ficaram de fora.`}</span> : null}</p>
        <ol className="space-y-1.5 text-sm text-muted-foreground">
          <li><b className="text-foreground">1.</b> Baixe o pacote.</li>
          <li><b className="text-foreground">2.</b> No Business Suite, em Planejador, crie cada post com o arquivo e a legenda do LEIA-ME.</li>
          <li><b className="text-foreground">3.</b> Volte aqui e marque como agendado.</li>
        </ol>
        {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : progress ? <p role="status" className="text-sm text-muted-foreground">{progress}</p> : null}
        <div className="flex flex-col gap-2">
          <Button onClick={() => void download()} disabled={busy !== null || !pack.posts.length}>{busy === "zip" ? <LoaderCircle className="animate-spin" /> : <Download />}Baixar pacote</Button>
          <Button variant="outline" asChild><a href={BUSINESS_SUITE} target="_blank" rel="noreferrer"><ExternalLink />Abrir o Business Suite</a></Button>
          {marked ? <p className="flex items-center justify-center gap-1.5 text-sm text-emerald-300"><Check className="size-4" />Marcados. A Kiara não vai avisar estes posts no celular.</p>
            : <Button variant="ghost" onClick={() => void markScheduled()} disabled={busy !== null || !pack.posts.length || !downloaded}>{busy === "mark" ? <LoaderCircle className="animate-spin" /> : <Check />}Já agendei tudo</Button>}
        </div>
      </div>
    </DialogContent>
  </Dialog>
}
