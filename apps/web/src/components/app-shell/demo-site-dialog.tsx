"use client"

import { useEffect, useState } from "react"
import { Check, Copy, ExternalLink, Eye, Globe, LoaderCircle, MessageCircle, RefreshCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { growth } from "@/lib/api/growth"
import { leadDisplayName, type PipelineEntry, whatsappComposerUrl } from "@/lib/api/pipeline"
import { demoWhatsappText, type DemoSite } from "@/lib/demo-site"

type Made = { token: string; content: DemoSite; views: number }

/** Site demonstração: Kiara builds a one-page preview of the lead's site; the seller sends the link in the approach. */
export function DemoSiteDialog({ entry, onClose }: { entry: PipelineEntry; onClose: () => void }) {
  const [made, setMade] = useState<Made | null>(null)
  const [note, setNote] = useState("")
  const [busy, setBusy] = useState(true)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState("")
  const name = leadDisplayName(entry.consumer).replace(/^@/, "")

  async function generate(adjust: string, fresh = false) {
    setBusy(true); setError("")
    try { setMade(await growth<Made>("sales/demo-site", { method: "POST", body: JSON.stringify({ pipeline_entry_id: entry.id, note: adjust, fresh }) })) }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível montar a prévia.") }
    finally { setBusy(false) }
  }

  // eslint-disable-next-line react-hooks/set-state-in-effect -- the preview is made (or reopened) as soon as the dialog opens
  useEffect(() => { void generate("") }, [entry.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const url = made ? `${window.location.origin}/demo/${made.token}` : ""
  const whatsapp = made ? whatsappComposerUrl(entry.consumer.phone, entry.consumer.whatsapp_url, demoWhatsappText(name, url)) : null

  async function copy() {
    await navigator.clipboard.writeText(url).catch(() => null)
    setCopied(true); setTimeout(() => setCopied(false), 1800)
  }

  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent className="sm:max-w-lg">
      <DialogHeader><DialogTitle className="flex items-center gap-2"><Globe className="size-5 text-primary" aria-hidden="true" />Site demonstração</DialogTitle>
        <DialogDescription>Uma prévia do site de {name}, para mandar na abordagem. Você é avisado quando o lead abrir.</DialogDescription></DialogHeader>
      {busy && !made ? <div className="grid min-h-40 place-items-center text-sm text-muted-foreground"><span className="flex items-center gap-2"><LoaderCircle className="size-4 animate-spin" />Montando a prévia…</span></div> : null}
      {made ? <div className="space-y-3">
        <div className="rounded-xl border bg-muted/30 p-4">
          <p className="font-semibold leading-snug">{made.content.headline}</p>
          {made.content.subheadline ? <p className="mt-1 text-sm text-muted-foreground">{made.content.subheadline}</p> : null}
          <p className="mt-2 text-xs text-muted-foreground">{made.content.services.map((item) => item.name).join(" · ")}</p>
          <p className="mt-3 flex items-center gap-1.5 text-xs text-muted-foreground"><Eye className="size-3.5" aria-hidden="true" />{made.views ? `Aberto ${made.views} ${made.views === 1 ? "vez" : "vezes"}` : "Ainda não foi aberto"}</p>
        </div>
        <div className="flex gap-2">
          <Input readOnly value={url} aria-label="Link da prévia" className="min-w-0 flex-1 text-xs" onFocus={(event) => event.currentTarget.select()} />
          <Button type="button" variant="outline" size="icon" onClick={() => void copy()} aria-label="Copiar link">{copied ? <Check /> : <Copy />}</Button>
          <Button asChild variant="outline" size="icon"><a href={url} target="_blank" rel="noopener noreferrer" aria-label="Abrir prévia"><ExternalLink /></a></Button>
        </div>
        <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); void generate(note.trim(), true) }}>
          <Input value={note} onChange={(event) => setNote(event.target.value.slice(0, 300))} aria-label="Ajuste" placeholder="Ajuste (ex.: destaque o delivery)" className="min-w-0 flex-1" />
          <Button type="submit" variant="outline" disabled={busy} aria-label="Refazer">{busy ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}</Button>
        </form>
      </div> : null}
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      {whatsapp ? <Button asChild className="w-full bg-emerald-500 font-semibold text-emerald-950 hover:bg-emerald-400">
        <a href={whatsapp.url} target="_blank" rel="noopener noreferrer"><MessageCircle />Enviar no WhatsApp</a></Button> : null}
    </DialogContent>
  </Dialog>
}
