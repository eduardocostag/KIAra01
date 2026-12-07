"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import { Check, ClipboardCopy, Download, ExternalLink, LoaderCircle, Share2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { buildMonthPack, scheduledNote, type PackPost } from "@/lib/marketing-pack"
import { monthLabel, shiftMonth, todayIso, type AgencyClient, type Deliverable } from "@/lib/marketing"
import { zipBytes, type ZipFile } from "@/lib/zip"
import { cn } from "@/lib/utils"

const BUSINESS_SUITE = "https://business.facebook.com/latest/content_calendar"
const WEEKDAY = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"]

const when = (post: PackPost) => `${WEEKDAY[new Date(`${post.date}T12:00:00`).getDay()]} ${post.date.slice(8, 10)}/${post.date.slice(5, 7)} às ${post.time}`

async function fetchFiles(post: PackPost): Promise<File[]> {
  return Promise.all(post.files.map(async (file, index) => {
    const response = await fetch(file.url, { cache: "no-store" })
    if (!response.ok) throw new Error(String(response.status))
    const blob = await response.blob()
    return new File([blob], file.name, { type: blob.type || (post.item.media[index]?.type === "video" ? "video/mp4" : "image/jpeg") })
  }))
}

function save(blob: Blob, name: string) {
  const link = document.createElement("a")
  link.href = URL.createObjectURL(blob); link.download = name
  document.body.append(link); link.click(); link.remove()
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000)
}

/**
 * Agendar o mês: one post at a time, the art goes to the phone's share sheet (pick Business Suite) with the caption
 * already copied, then "Agendei" moves on. Meta's own scheduler publishes; no Meta API and no bot touch the account.
 */
export function MonthPackDialog({ items, brand, onClose, onSaved }: { items: Deliverable[]; brand: AgencyClient; onClose: () => void; onSaved: () => void }) {
  const current = todayIso().slice(0, 7)
  const [month, setMonth] = useState(current)
  const [done, setDone] = useState<Set<string>>(new Set())
  const [skipped, setSkipped] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState<"share" | "mark" | "zip" | null>(null)
  const [copied, setCopied] = useState(false)
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")
  const cache = useRef(new Map<string, Promise<File[]>>())
  const changed = useRef(false)

  const pack = useMemo(() => buildMonthPack(items, month, { requireApproval: brand.require_approval, defaultTime: brand.autopilot?.publish_time }),
    [items, month, brand.require_approval, brand.autopilot?.publish_time])
  const isDone = (post: PackPost) => post.scheduled || done.has(post.item.id)
  const doneCount = pack.posts.filter(isDone).length
  const post = pack.posts.find((entry) => !isDone(entry) && !skipped.has(entry.item.id)) ?? null
  const left = pack.posts.length - doneCount

  // Fetch the art as soon as a post shows up, so the share sheet opens right on the tap (phones drop the tap if we wait).
  useEffect(() => {
    if (!post || cache.current.has(post.item.id)) return
    const files = fetchFiles(post)
    files.catch(() => cache.current.delete(post.item.id))
    cache.current.set(post.item.id, files)
  }, [post])

  function close() { if (changed.current) onSaved(); onClose() }

  function reset(value: string) { setMonth(value); setSkipped(new Set()); setMessage(""); setError(""); setCopied(false) }

  async function copy(text: string) {
    try { await navigator.clipboard.writeText(text); setCopied(true); return true } catch { return false }
  }

  /** Caption to the clipboard, art to the share sheet (choose Business Suite there); on a computer the art is saved. */
  async function send(target: PackPost) {
    setBusy("share"); setError(""); setMessage("")
    try {
      if (target.item.caption.trim()) await copy(target.item.caption.trim())
      const files = target.files.length ? await (cache.current.get(target.item.id) ?? fetchFiles(target)) : []
      if (files.length && navigator.canShare?.({ files })) await navigator.share({ files })
      else for (const file of files) save(file, file.name)
      setMessage(files.length && !navigator.canShare?.({ files }) ? "Arte salva e legenda copiada." : "")
    } catch (problem) {
      if (!(problem instanceof DOMException && problem.name === "AbortError")) setError("Não consegui abrir o compartilhamento. Use \"Baixar tudo em ZIP\" abaixo.")
    } finally { setBusy(null) }
  }

  /** Marks it scheduled: the note keeps the time and the phone reminder for this post is turned off. */
  async function mark(target: PackPost) {
    setBusy("mark"); setError("")
    try {
      const item = target.item
      const note = scheduledNote(target.date, target.time)
      const response = await fetch(`/api/marketing/deliverables/${item.id}`, {
        method: "PUT", headers: { "Content-Type": "application/json" }, cache: "no-store",
        body: JSON.stringify({ ...item, status: item.status === "todo" || item.status === "production" || item.status === "review" ? "approved" : item.status,
          notes: item.notes.includes(note) ? item.notes : [item.notes.trim(), note].filter(Boolean).join("\n").slice(0, 4000), publish_enabled: false }),
      })
      if (!response.ok) throw new Error((await response.json().catch(() => null))?.error?.message || "Não foi possível marcar.")
      changed.current = true
      setDone((previous) => new Set(previous).add(item.id)); setCopied(false); setMessage("")
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível marcar.") }
    finally { setBusy(null) }
  }

  /** Everything at once, for a computer: numbered files plus a text with date, time and caption. */
  async function downloadZip() {
    setBusy("zip"); setError(""); setMessage("Montando o ZIP…")
    try {
      const files: ZipFile[] = []
      const missing: string[] = []
      for (const entry of pack.posts) for (const file of entry.files) {
        try {
          const response = await fetch(file.url, { cache: "no-store" })
          if (!response.ok) throw new Error(String(response.status))
          files.push({ name: file.name, data: new Uint8Array(await response.arrayBuffer()) })
        } catch { missing.push(`${file.name}: ${file.url}`) }
      }
      const text = pack.text + (missing.length ? `\r\n\r\nNão consegui baixar (abra o link e salve):\r\n${missing.join("\r\n")}\r\n` : "")
      files.unshift({ name: "LEIA-ME - legendas e horários.txt", data: new TextEncoder().encode(`﻿${text}`) })
      save(new Blob([zipBytes(files).buffer as ArrayBuffer], { type: "application/zip" }), `kiara-posts-${month}.zip`)
      setMessage(missing.length ? `ZIP pronto. ${missing.length} arquivo(s) ficaram como link no LEIA-ME.` : "ZIP pronto, nos seus downloads.")
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível montar o ZIP.") }
    finally { setBusy(null) }
  }

  const media = post?.item.media[0]
  return <Dialog open onOpenChange={(open) => { if (!open) close() }}>
    <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-md">
      <DialogHeader>
        <DialogTitle>Agendar o mês</DialogTitle>
        <DialogDescription>Um post por vez no Meta Business Suite. Depois a Meta publica sozinha.</DialogDescription>
      </DialogHeader>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex rounded-full border p-0.5" role="radiogroup" aria-label="Mês">
            {[current, shiftMonth(current, 1)].map((value) => <button key={value} type="button" role="radio" aria-checked={month === value} onClick={() => reset(value)}
              className={cn("rounded-full px-3 py-1 text-sm", month === value ? "bg-primary text-primary-foreground" : "text-muted-foreground")}>{monthLabel(value).replace(/^./, (letter) => letter.toUpperCase())}</button>)}
          </div>
          {pack.posts.length ? <span className="text-sm text-muted-foreground">{doneCount} de {pack.posts.length} agendados</span> : null}
        </div>
        {pack.posts.length ? <div className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true"><div className="h-full bg-primary transition-all" style={{ width: `${(doneCount / pack.posts.length) * 100}%` }} /></div> : null}
        {pack.waiting ? <p className="text-xs text-amber-300">{pack.waiting === 1 ? "1 post esperando a sua aprovação ficou de fora." : `${pack.waiting} posts esperando a sua aprovação ficaram de fora.`}</p> : null}

        {!pack.posts.length ? <p className="text-sm text-muted-foreground">Nenhum post para este mês.</p>
          : post ? <div className="space-y-3 rounded-2xl border p-3">
            <div className="flex items-baseline justify-between gap-2">
              <p className="font-medium">{when(post)}</p>
              <span className="text-xs text-muted-foreground">Post {post.number} · {post.item.channel || "Instagram"}</span>
            </div>
            {media ? <div className="overflow-hidden rounded-xl bg-muted/40">
              {media.type === "video" ? <video src={media.url} className="mx-auto max-h-56" muted playsInline controls />
                : <>{/* eslint-disable-next-line @next/next/no-img-element -- remote art preview from storage */}
                  <img src={media.url} alt={post.item.title} className="mx-auto max-h-56 object-contain" /></>}
            </div> : <p className="text-xs text-amber-300">Sem arte: crie a imagem antes de agendar.</p>}
            {post.files.length > 1 ? <p className="text-xs text-muted-foreground">Carrossel com {post.files.length} imagens.</p> : null}
            {post.item.caption.trim() ? <p className="max-h-28 overflow-auto whitespace-pre-wrap rounded-xl bg-muted/40 p-2 text-xs">{post.item.caption.trim()}</p> : null}
            <ol className="space-y-1 text-xs text-muted-foreground">
              <li><b className="text-foreground">1.</b> Toque em Enviar e escolha <b className="text-foreground">Business Suite</b> (a legenda já vai copiada).</li>
              <li><b className="text-foreground">2.</b> Cole a legenda, toque em Programar e escolha <b className="text-foreground">{when(post)}</b>.</li>
              <li><b className="text-foreground">3.</b> Volte aqui e toque em Agendei.</li>
            </ol>
            <div className="grid grid-cols-2 gap-2">
              <Button onClick={() => void send(post)} disabled={busy !== null}>{busy === "share" ? <LoaderCircle className="animate-spin" /> : <Share2 />}Enviar</Button>
              <Button variant="outline" onClick={() => void copy(post.item.caption.trim())} disabled={!post.item.caption.trim()}>{copied ? <Check /> : <ClipboardCopy />}{copied ? "Copiada" : "Copiar legenda"}</Button>
            </div>
            <div className="flex gap-2">
              <Button className="flex-1" variant="secondary" onClick={() => void mark(post)} disabled={busy !== null}>{busy === "mark" ? <LoaderCircle className="animate-spin" /> : <Check />}Agendei · próximo</Button>
              <Button variant="ghost" onClick={() => { setSkipped((previous) => new Set(previous).add(post.item.id)); setCopied(false); setMessage("") }} disabled={busy !== null}>Pular</Button>
            </div>
          </div>
          : left ? <div className="space-y-2 rounded-2xl border p-3 text-sm">
            <p>{left === 1 ? "1 post pulado." : `${left} posts pulados.`}</p>
            <Button size="sm" variant="outline" onClick={() => setSkipped(new Set())}>Ver de novo</Button>
          </div>
          : <p className="flex items-center gap-2 rounded-2xl border border-emerald-400/30 bg-emerald-400/10 p-3 text-sm text-emerald-200"><Check className="size-4" aria-hidden="true" />Tudo agendado. A Meta publica sozinha nos horários.</p>}

        {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : message ? <p role="status" className="text-sm text-muted-foreground">{message}</p> : null}
        <div className="flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs">
          <a href={BUSINESS_SUITE} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-muted-foreground underline-offset-4 hover:underline"><ExternalLink className="size-3.5" />Abrir o Business Suite</a>
          {left ? <button type="button" onClick={() => void downloadZip()} disabled={busy !== null} className="inline-flex items-center gap-1 text-muted-foreground underline-offset-4 hover:underline disabled:opacity-50">{busy === "zip" ? <LoaderCircle className="size-3.5 animate-spin" /> : <Download className="size-3.5" />}Baixar tudo em ZIP</button> : null}
        </div>
      </div>
    </DialogContent>
  </Dialog>
}
