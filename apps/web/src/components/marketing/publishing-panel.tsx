"use client"

import Link from "next/link"
import { useEffect, useRef, useState } from "react"
import { ExternalLink, Film, ImagePlus, LoaderCircle, Send, Sparkles, Trash2, TriangleAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"
import {
  formatDateTime, paddedSize, PUBLISH_STATUS, TARGET_LABEL, type TikTokStatus,
  type AgencyClient, type Deliverable, type MediaItem, type PublishStatus, type PublishTarget,
} from "@/lib/marketing"
import { marketingCall } from "@/components/marketing/reports-workspace"
import { AssistedPost } from "@/components/marketing/assisted-post"

const MAX_BYTES = 50 * 1024 * 1024

/** A photo → JPEG inside Instagram's proportions, padded with a blurred copy of itself (no crop). */
async function toInstagramJpeg(file: File, kind: string): Promise<Blob> {
  const bitmap = await createImageBitmap(file)
  const longest = Math.max(bitmap.width, bitmap.height)
  const scale = longest > 2160 ? 2160 / longest : 1
  const width = Math.round(bitmap.width * scale), height = Math.round(bitmap.height * scale)
  const size = paddedSize(width, height, kind)
  const canvas = document.createElement("canvas")
  canvas.width = size.width; canvas.height = size.height
  const context = canvas.getContext("2d")!
  if (size.width !== width || size.height !== height) {
    const cover = Math.max(size.width / width, size.height / height)
    context.filter = "blur(40px) brightness(0.8)"
    context.drawImage(bitmap, (size.width - width * cover) / 2, (size.height - height * cover) / 2, width * cover, height * cover)
    context.filter = "none"
  }
  context.drawImage(bitmap, (size.width - width) / 2, (size.height - height) / 2, width, height)
  bitmap.close()
  return await new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error("jpeg")), "image/jpeg", 0.9))
}

async function uploadOne(clientId: string, file: File, kind: string): Promise<MediaItem> {
  const video = file.type.startsWith("video/")
  if (!video && !file.type.startsWith("image/")) throw new Error("Envie foto (JPG/PNG) ou vídeo (MP4).")
  const blob: Blob = video ? file : await toInstagramJpeg(file, kind)
  const type = video ? (file.type === "video/quicktime" ? "video/quicktime" : "video/mp4") : "image/jpeg"
  if (blob.size > MAX_BYTES) throw new Error("O arquivo passa de 50 MB. Comprima o vídeo e tente de novo.")
  const ticket = await marketingCall<{ upload_url: string; public_url: string; type: "image" | "video" }>("/media/upload-url", {
    method: "POST", body: JSON.stringify({ client_id: clientId, content_type: type, size: blob.size }),
  })
  const response = await fetch(ticket.upload_url, { method: "PUT", body: blob, headers: { "Content-Type": type, "x-upsert": "false" } })
  if (!response.ok) throw new Error("O envio do arquivo falhou. Tente de novo.")
  return { url: ticket.public_url, type: ticket.type, name: file.name.slice(0, 200) }
}

export function MediaPicker({ clientId, kind, media, onChange }: { clientId: string; kind: string; media: MediaItem[]; onChange: (media: MediaItem[]) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(0)
  const [error, setError] = useState("")
  const limit = kind === "stories" ? 1 : 10

  async function add(files: FileList | null) {
    if (!files?.length) return
    const chosen = Array.from(files).slice(0, Math.max(0, limit - media.length))
    if (!chosen.length) return setError(kind === "stories" ? "Stories levam um arquivo só." : "Até 10 arquivos por post (carrossel).")
    setError(""); setBusy(chosen.length)
    const added: MediaItem[] = []
    for (const file of chosen) {
      try { added.push(await uploadOne(clientId, file, kind)) }
      catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível enviar.") }
      setBusy((count) => count - 1)
    }
    if (added.length) onChange([...media, ...added])
    if (input.current) input.current.value = ""
  }

  return <div className="space-y-2">
    {media.length ? <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4">{media.map((item, index) => <li key={item.url} className="group relative aspect-square overflow-hidden rounded-xl border bg-muted/30">
      {item.type === "video"
        ? <video src={item.url} className="size-full object-cover" muted playsInline preload="metadata" />
        // eslint-disable-next-line @next/next/no-img-element -- public file in Storage, any size
        : <img src={item.url} alt={item.name || `Arquivo ${index + 1}`} className="size-full object-cover" />}
      {item.type === "video" ? <Film className="absolute left-1.5 top-1.5 size-4 text-white drop-shadow" aria-hidden="true" /> : null}
      <span className="absolute bottom-1 left-1.5 rounded bg-black/60 px-1 text-[10px] text-white">{index + 1}</span>
      <button type="button" onClick={() => onChange(media.filter((_, position) => position !== index))} aria-label={`Remover arquivo ${index + 1}`}
        className="absolute right-1 top-1 rounded-md bg-black/60 p-1 text-white hover:bg-black/80"><Trash2 className="size-3.5" /></button>
    </li>)}</ul> : null}
    <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/heic,video/mp4,video/quicktime" multiple={kind !== "stories"} className="hidden"
      onChange={(event) => void add(event.target.files)} />
    <Button type="button" size="sm" variant="outline" onClick={() => input.current?.click()} disabled={busy > 0 || media.length >= limit}>
      {busy ? <LoaderCircle className="animate-spin" /> : <ImagePlus />}{busy ? `Enviando ${busy}…` : media.length ? "Adicionar arquivo" : "Enviar foto ou vídeo"}</Button>
    <p className="text-xs text-muted-foreground">{kind === "stories" ? "Stories: 1 foto ou vídeo (vertical)." : kind === "reels" ? "Reels: 1 vídeo MP4 vertical, até 50 MB." : "1 foto, 1 vídeo ou 2 a 10 arquivos (carrossel). Fotos são ajustadas ao formato do Instagram."}</p>
    {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
  </div>
}

export function PublishStatusPill({ status, className }: { status: PublishStatus; className?: string }) {
  if (status === "none") return null
  const info = PUBLISH_STATUS[status]
  return <span className={cn("inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium", info.tone, className)}>{info.label}</span>
}

export type PublishForm = { media: MediaItem[]; publish_enabled: boolean; publish_at: string; publish_targets: PublishTarget[] }

/** "Publicação" part of the delivery: where and when Kiara posts it, and how it went. */
export function PublishingSection({ client, kind, existing, form, onChange, onPublished }: {
  client?: AgencyClient; kind: string; existing: Deliverable | null; form: PublishForm; onChange: (patch: Partial<PublishForm>) => void; onPublished: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [tiktok, setTiktok] = useState<TikTokStatus | null>(null)
  useEffect(() => { marketingCall<TikTokStatus>("/tiktok").then(setTiktok).catch(() => setTiktok(null)) }, [])
  const linked: Record<PublishTarget, string> = { instagram: client?.ig_username ? `@${client.ig_username}` : client?.ig_user_id ? "conta ligada" : "",
    facebook: client?.fb_page_name || (client?.fb_page_id ? "Página ligada" : ""),
    tiktok: tiktok?.connected && tiktok.privacy ? (tiktok.name || "conta ligada") : "" }
  const hasVideo = form.media.some((item) => item.type === "video")
  const status = existing?.publish_status ?? "none"
  // Without the Meta API for a target the post is "pronto para postar" at its time: posted from the phone in one tap.
  const assisted = form.publish_targets.some((target) => !linked[target])

  async function publishNow() {
    if (!existing) return
    setBusy(true); setError("")
    try {
      const result = await marketingCall<{ status: string; error?: string }>(`/deliverables/${existing.id}/publish-now`, { method: "POST" })
      if (result.status === "failed") setError(result.error || "Não foi possível publicar.")
      onPublished()
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível publicar.") } finally { setBusy(false) }
  }

  return <fieldset className="space-y-3 rounded-2xl border p-3 sm:col-span-2">
    <legend className="flex items-center gap-2 px-1 text-sm font-medium"><Send className="size-4 text-primary" aria-hidden="true" />Publicação</legend>
    {status !== "none" ? <div className="flex flex-wrap items-center gap-2 text-xs">
      <PublishStatusPill status={status} />
      {status === "scheduled" && existing?.publish_at ? <span className="text-muted-foreground">para {formatDateTime(existing.publish_at)}</span> : null}
      {status === "published" && existing?.published_at ? <span className="text-muted-foreground">em {formatDateTime(existing.published_at)}</span> : null}
      {Object.entries(existing?.published_links ?? {}).map(([target, link]) => link ? <a key={target} href={link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary underline-offset-2 hover:underline">
        <ExternalLink className="size-3" />Ver no {TARGET_LABEL[target as PublishTarget]}</a> : null)}
    </div> : null}
    {existing?.publish_error && status === "failed" ? <p className="flex gap-2 rounded-xl bg-red-400/10 p-2 text-xs text-red-200"><TriangleAlert className="size-4 shrink-0" aria-hidden="true" />{existing.publish_error}</p> : null}
    {existing && (status === "ready" || (status === "failed" && existing.media.length)) ? <AssistedPost item={existing} onPublished={async (link) => {
      await marketingCall(`/deliverables/${existing.id}/published`, { method: "POST", body: JSON.stringify({ link }) }); onPublished()
    }} /> : null}
    {status === "waiting_approval" ? <p className="rounded-xl bg-amber-400/10 p-2 text-xs text-amber-100">Chegou a hora, mas você ainda não aprovou este post. Mude a etapa para Aprovado e a Kiara publica na hora.</p> : null}

    <div className="space-y-1.5"><Label>Arquivos para publicar</Label>
      {client ? <MediaPicker clientId={client.id} kind={kind} media={form.media} onChange={(media) => onChange({ media })} /> : null}</div>

    <>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-primary" checked={form.publish_enabled}
          onChange={(event) => onChange({ publish_enabled: event.target.checked, publish_targets: event.target.checked && !form.publish_targets.length
            ? (["instagram", "facebook"] as PublishTarget[]).filter((target) => (linked[target] || target === "instagram") && !(kind === "stories" && target === "facebook")) : form.publish_targets })} />
          Agendar a publicação</label>
        {form.publish_enabled ? <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5"><Label htmlFor="pub-at">Dia e hora</Label>
            <Input id="pub-at" type="datetime-local" value={form.publish_at} onChange={(event) => onChange({ publish_at: event.target.value })} /></div>
          <fieldset className="space-y-1.5"><legend className="mb-1.5 text-sm font-medium">Onde</legend>
            <div className="flex flex-wrap gap-1.5">{(["instagram", "facebook", "tiktok"] as PublishTarget[]).filter((target) => target !== "tiktok" || hasVideo || form.publish_targets.includes("tiktok")).map((target) => {
              const on = form.publish_targets.includes(target)
              return <button key={target} type="button" aria-pressed={on} title={linked[target] ? `A Kiara posta sozinha em ${linked[target]}` : "Postagem assistida: no horário fica pronto para você postar do celular"}
                onClick={() => onChange({ publish_targets: on ? form.publish_targets.filter((item) => item !== target) : [...form.publish_targets, target] })}
                className={cn("rounded-full border px-2.5 py-1 text-xs disabled:opacity-40", on ? "border-primary bg-primary/15" : "text-muted-foreground hover:bg-muted/40")}>
                {TARGET_LABEL[target]}{linked[target] ? ` · ${linked[target]}` : " · assistida"}</button>
            })}</div>
          </fieldset>
          {assisted ? <p className="rounded-xl bg-muted/40 p-2 text-xs text-muted-foreground sm:col-span-2">Postagem assistida: no horário o post aparece como <b>Pronto para postar</b> (aqui e no aviso do celular). Pelo celular, um toque salva a arte, copia a legenda e abre o Instagram. Para a Kiara postar sozinha, ligue as contas em
            {" "}<Link href="/app/marketing/integracoes" className="text-primary underline">Integrações</Link> (opcional).</p> : null}
          <p className="text-xs text-muted-foreground sm:col-span-2">{client?.require_approval
            ? "Você revisa antes: o post só sai depois que você mudar a etapa para Aprovado."
            : "Sai no horário marcado, sem precisar de revisão."}</p>
        </div> : null}
      </>
    {existing && existing.publish_targets.length && existing.publish_targets.every((target) => linked[target]) && status !== "published" && status !== "publishing"
      ? <Button type="button" size="sm" variant="outline" onClick={() => void publishNow()} disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : <Send />}Publicar agora (sem esperar)</Button> : null}
    {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
  </fieldset>
}

/** "Escrever com IA" next to a caption field. */
export function CaptionButton({ clientId, title, kind, channel, idea, current, onCaption }: {
  clientId: string; title: string; kind: string; channel: string; idea: string; current: string; onCaption: (caption: string) => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function write() {
    if (!title.trim()) return setError("Escreva primeiro o título do post.")
    setBusy(true); setError("")
    try {
      const body = await marketingCall<{ caption: string }>("/caption", { method: "POST", body: JSON.stringify({ client_id: clientId, title, kind, channel, idea, current }) })
      onCaption(body.caption)
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível escrever agora.") } finally { setBusy(false) }
  }
  return <span className="inline-flex items-center gap-2">
    <Button type="button" size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => void write()} disabled={busy || !clientId}>
      {busy ? <LoaderCircle className="animate-spin" /> : <Sparkles />}{current.trim() ? "Melhorar com IA" : "Escrever com IA"}</Button>
    {error ? <span role="alert" className="text-xs text-destructive">{error}</span> : null}
  </span>
}
