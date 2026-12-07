"use client"

import { useState } from "react"
import { Check, ClipboardCopy, Download, ExternalLink, LoaderCircle, Share2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"

export type AssistedItem = { id: string; title: string; caption: string; media?: { url: string; type: "image" | "video" }[]; publish_targets?: string[] }

const OPEN: Record<string, { label: string; href: string }> = {
  instagram: { label: "Abrir o Instagram", href: "https://www.instagram.com/" },
  facebook: { label: "Abrir o Facebook", href: "https://www.facebook.com/" },
  tiktok: { label: "Abrir o TikTok", href: "https://www.tiktok.com/upload" },
}

function fileName(url: string, index: number, type: string) {
  const ext = type === "video" ? "mp4" : (url.split("?")[0].split(".").pop() || "jpg").slice(0, 4)
  return `post-${index + 1}.${ext}`
}

/**
 * Assisted publishing (no Meta API): the caption goes to the clipboard, the files go to the phone's share sheet
 * (where Instagram and Facebook appear) or are saved, and the person marks it as posted. The app never touches the
 * account, so nothing can get it blocked.
 */
export function AssistedPost({ item, onPublished, compact = false }: { item: AssistedItem; onPublished: (link: string) => Promise<void>; compact?: boolean }) {
  const media = item.media ?? []
  const targets = item.publish_targets?.length ? item.publish_targets : ["instagram"]
  const [copied, setCopied] = useState(false)
  const [sharing, setSharing] = useState(false)
  const [link, setLink] = useState("")
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const [error, setError] = useState("")

  async function copy() {
    try { await navigator.clipboard.writeText(item.caption); setCopied(true); setTimeout(() => setCopied(false), 2500) }
    catch { setError("Não foi possível copiar. Segure o texto da legenda para copiar.") }
  }

  async function files(): Promise<File[]> {
    return Promise.all(media.map(async (entry, index) => {
      const blob = await (await fetch(entry.url)).blob()
      return new File([blob], fileName(entry.url, index, entry.type), { type: blob.type || (entry.type === "video" ? "video/mp4" : "image/jpeg") })
    }))
  }

  /** One tap: caption copied, then the share sheet with the files (choose Instagram or Facebook there). */
  async function share() {
    setError(""); setSharing(true)
    try {
      if (item.caption) await navigator.clipboard.writeText(item.caption).then(() => setCopied(true)).catch(() => undefined)
      const list = media.length ? await files() : []
      if (list.length && navigator.canShare?.({ files: list })) await navigator.share({ files: list, title: item.title })
      else if (list.length) for (const file of list) {
        const anchor = document.createElement("a")
        anchor.href = URL.createObjectURL(file); anchor.download = file.name; anchor.click()
        setTimeout(() => URL.revokeObjectURL(anchor.href), 4000)
      }
    } catch (problem) {
      if (!(problem instanceof DOMException && problem.name === "AbortError")) setError("Não foi possível abrir o compartilhamento. Use \"Salvar arquivos\" e poste pelo app.")
    } finally { setSharing(false) }
  }

  async function markPublished() {
    setBusy(true); setError("")
    try { await onPublished(link.trim()); setDone(true) }
    catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível marcar agora.") } finally { setBusy(false) }
  }

  if (done) return <p className="flex items-center gap-2 rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-3 text-sm text-emerald-200"><Check className="size-4" aria-hidden="true" />Marcado como publicado. O calendário e o relatório já contam este post.</p>

  return <div className={cn("space-y-3", compact ? "" : "rounded-2xl border border-primary/30 bg-primary/5 p-3")}>
    {!compact ? <p className="text-sm font-medium">Pronto para postar</p> : null}
    <ol className="space-y-3 text-sm">
      <li className="space-y-2">
        <span className="block text-muted-foreground"><b className="text-foreground">1.</b> Toque em compartilhar: a legenda é copiada e o celular abre as opções. Escolha {targets.map((target) => target === "facebook" ? "Facebook" : target === "tiktok" ? "TikTok" : "Instagram").join(" ou ")}.</span>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" onClick={() => void share()} disabled={sharing}>{sharing ? <LoaderCircle className="animate-spin" /> : <Share2 />}Compartilhar post</Button>
          {media.map((entry, index) => <Button key={entry.url} asChild size="sm" variant="outline"><a href={entry.url} download={fileName(entry.url, index, entry.type)} target="_blank" rel="noreferrer"><Download />{media.length > 1 ? `Arquivo ${index + 1}` : "Salvar arquivo"}</a></Button>)}
        </div>
      </li>
      <li className="space-y-2">
        <span className="block text-muted-foreground"><b className="text-foreground">2.</b> Na tela de postar, cole a legenda e publique.</span>
        {item.caption ? <p className="max-h-32 overflow-auto whitespace-pre-wrap rounded-xl bg-muted/40 p-2 text-xs">{item.caption}</p> : null}
        <div className="flex flex-wrap gap-2">
          {item.caption ? <Button type="button" size="sm" variant="outline" onClick={() => void copy()}>{copied ? <Check /> : <ClipboardCopy />}{copied ? "Legenda copiada" : "Copiar legenda"}</Button> : null}
          {targets.map((target) => OPEN[target] ? <Button key={target} asChild size="sm" variant="ghost"><a href={OPEN[target].href} target="_blank" rel="noreferrer"><ExternalLink />{OPEN[target].label}</a></Button> : null)}
        </div>
      </li>
      <li className="space-y-2">
        <span className="block text-muted-foreground"><b className="text-foreground">3.</b> Depois de postar, avise aqui (o link do post é opcional).</span>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input value={link} onChange={(event) => setLink(event.target.value)} maxLength={500} inputMode="url" placeholder="Link do post (opcional)" aria-label="Link do post (opcional)" />
          <Button type="button" size="sm" className="shrink-0" onClick={() => void markPublished()} disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : <Check />}Já publiquei</Button>
        </div>
      </li>
    </ol>
    {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
  </div>
}
