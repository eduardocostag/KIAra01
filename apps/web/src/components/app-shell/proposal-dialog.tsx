"use client"

import { useEffect, useState } from "react"
import { FileText, LoaderCircle, MessageCircle, Plus, Printer, RefreshCw, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { growth } from "@/lib/api/growth"
import { leadDisplayName, type PipelineEntry, whatsappComposerUrl } from "@/lib/api/pipeline"

type Item = { name: string; description: string; price: string }
type Proposal = { title: string; intro: string; items: Item[]; conditions: string; closing: string; lead: string; company: string; sender: string }

const escape = (text: string) => text.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]!)

/** "R$ 1.500,00" → 1500; null when the price is not a plain amount ("sob consulta", "a partir de"). */
function amount(price: string): number | null {
  const match = price.trim().match(/^R\$\s*([\d.]+(?:,\d{1,2})?)$/i)
  return match ? Number(match[1].replace(/\./g, "").replace(",", ".")) : null
}

function total(items: Item[]): string {
  const values = items.map((item) => amount(item.price))
  if (values.length < 2 || values.some((value) => value === null)) return ""
  return (values as number[]).reduce((sum, value) => sum + value, 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })
}

/** A clean A4 page; the browser's "Salvar como PDF" turns it into the file to send. */
function printable(proposal: Proposal): string {
  const sum = total(proposal.items)
  const date = new Date().toLocaleDateString("pt-BR", { day: "numeric", month: "long", year: "numeric" })
  const rows = proposal.items.map((item) => `<tr><td><b>${escape(item.name)}</b>${item.description ? `<br><span>${escape(item.description)}</span>` : ""}</td><td class="price">${escape(item.price)}</td></tr>`).join("")
  return `<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><title>${escape(proposal.title)}</title><style>
  @page { size: A4; margin: 18mm } * { box-sizing: border-box } body { font: 14px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; color: #1f2430; margin: 0 }
  header { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 3px solid #7c3aed; padding-bottom: 14px }
  .company { font-size: 20px; font-weight: 700 } .muted, td span { color: #667085; font-size: 12.5px }
  h1 { font-size: 26px; margin: 28px 0 6px; letter-spacing: -.01em } .to { margin: 0 0 18px; color: #667085 }
  p.intro { white-space: pre-line; margin: 0 0 22px } table { width: 100%; border-collapse: collapse }
  td { padding: 12px 10px; border-bottom: 1px solid #e6e8ee; vertical-align: top } td.price { text-align: right; white-space: nowrap; font-weight: 600 }
  tr.total td { border: 0; font-size: 16px; font-weight: 700; padding-top: 16px } .box { margin-top: 22px; padding: 14px 16px; background: #f5f3ff; border-radius: 10px }
  footer { margin-top: 34px; font-weight: 600 }
  </style></head><body>
  <header><div class="company">${escape(proposal.company || "")}</div><div class="muted">${escape(date)}</div></header>
  <h1>${escape(proposal.title)}</h1><p class="to">Para ${escape(proposal.lead)}</p>
  ${proposal.intro ? `<p class="intro">${escape(proposal.intro)}</p>` : ""}
  <table>${rows}${sum ? `<tr class="total"><td>Total</td><td class="price">${escape(sum)}</td></tr>` : ""}</table>
  ${proposal.conditions ? `<div class="box"><b>Condições</b><br>${escape(proposal.conditions)}</div>` : ""}
  <footer>${escape(proposal.closing || "")}${proposal.sender ? `<div class="muted" style="font-weight:400;margin-top:6px">${escape(proposal.sender)}</div>` : ""}</footer>
  <script>window.onload = () => setTimeout(() => window.print(), 150)</script></body></html>`
}

function whatsappText(proposal: Proposal): string {
  const lines = proposal.items.map((item) => `• ${item.name}${item.price ? `: ${item.price}` : ""}`)
  const sum = total(proposal.items)
  return [`Olá! Segue a proposta: *${proposal.title}*`, "", ...lines, ...(sum ? ["", `Total: ${sum}`] : []),
    ...(proposal.conditions ? ["", proposal.conditions] : []), ...(proposal.closing ? ["", proposal.closing] : [])].join("\n")
}

/** Proposal in one tap: Kiara writes it from the company's services and prices; the person edits, saves the PDF or sends it. */
export function ProposalDialog({ entry, onClose, onSent }: { entry: PipelineEntry; onClose: () => void; onSent: () => void }) {
  const [proposal, setProposal] = useState<Proposal | null>(null)
  const [note, setNote] = useState("")
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState("")
  const name = leadDisplayName(entry.consumer)

  async function generate(adjust: string) {
    setBusy(true); setError("")
    try { setProposal(await growth<Proposal>("sales/proposal", { method: "POST", body: JSON.stringify({ pipeline_entry_id: entry.id, note: adjust }) })) }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível montar a proposta.") }
    finally { setBusy(false) }
  }

  // eslint-disable-next-line react-hooks/set-state-in-effect -- the proposal is written as soon as the dialog opens
  useEffect(() => { void generate("") }, [entry.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const set = (patch: Partial<Proposal>) => setProposal((current) => current && { ...current, ...patch })
  const setItem = (index: number, patch: Partial<Item>) => setProposal((current) => current && { ...current, items: current.items.map((item, at) => at === index ? { ...item, ...patch } : item) })
  const whatsapp = proposal ? whatsappComposerUrl(entry.consumer.phone, entry.consumer.whatsapp_url, whatsappText(proposal)) : null

  /** Sends the proposal as Kiara's page (/proposta/...): the seller is told when the lead opens it. */
  async function sendLink() {
    if (!proposal || !whatsapp) return
    const tab = window.open("", "_blank")  // opened now: browsers block windows opened after a wait
    setBusy(true); setError("")
    try {
      const link = await growth<{ url: string }>("sales/proposal/link", { method: "POST", body: JSON.stringify({ pipeline_entry_id: entry.id, proposal }) })
      const text = [`Olá! Segue a proposta: *${proposal.title}*`, "", link.url, ...(proposal.closing ? ["", proposal.closing] : [])].join("\n")
      const target = whatsappComposerUrl(entry.consumer.phone, entry.consumer.whatsapp_url, text)
      if (tab && target) tab.location.href = target.url
      else tab?.close()
      onSent()
    } catch (cause) {
      tab?.close()
      setError(cause instanceof Error ? cause.message : "Não foi possível criar o link da proposta.")
    } finally { setBusy(false) }
  }

  function pdf() {
    if (!proposal) return
    const page = window.open("", "_blank")
    if (!page) return setError("Libere as janelas deste site para baixar o PDF.")
    page.document.write(printable(proposal)); page.document.close()
    onSent()
  }

  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-xl">
      <DialogHeader><DialogTitle className="flex items-center gap-2"><FileText className="size-5 text-primary" aria-hidden="true" />Proposta para {name}</DialogTitle>
        <DialogDescription>Com os serviços e preços de Minha empresa.</DialogDescription></DialogHeader>
      {busy && !proposal ? <div className="grid min-h-48 place-items-center text-sm text-muted-foreground"><span className="flex items-center gap-2"><LoaderCircle className="size-4 animate-spin" />Escrevendo a proposta…</span></div> : null}
      {proposal ? <div className="space-y-3">
        <Input value={proposal.title} onChange={(event) => set({ title: event.target.value.slice(0, 80) })} aria-label="Título" className="font-semibold" />
        <Textarea value={proposal.intro} onChange={(event) => set({ intro: event.target.value.slice(0, 900) })} rows={3} aria-label="Apresentação" placeholder="Apresentação" />
        <ul className="space-y-2">{proposal.items.map((item, index) => <li key={index} className="flex gap-2">
          <Input value={item.name} onChange={(event) => setItem(index, { name: event.target.value.slice(0, 120) })} aria-label={`Item ${index + 1}`} className="flex-[2]" />
          <Input value={item.price} onChange={(event) => setItem(index, { price: event.target.value.slice(0, 60) })} aria-label={`Valor do item ${index + 1}`} placeholder="Valor" className="min-w-0 flex-1" />
          <Button type="button" variant="ghost" size="icon" aria-label={`Remover ${item.name}`} onClick={() => set({ items: proposal.items.filter((_, at) => at !== index) })}><X /></Button>
        </li>)}</ul>
        <div className="flex items-center justify-between">
          <Button type="button" variant="ghost" size="sm" onClick={() => set({ items: [...proposal.items, { name: "", description: "", price: "" }] })} disabled={proposal.items.length >= 10}><Plus />Item</Button>
          {total(proposal.items) ? <span className="text-sm font-semibold tabular-nums">Total {total(proposal.items)}</span> : null}
        </div>
        <Input value={proposal.conditions} onChange={(event) => set({ conditions: event.target.value.slice(0, 500) })} aria-label="Condições" placeholder="Condições (pagamento, validade)" />
        <Input value={proposal.closing} onChange={(event) => set({ closing: event.target.value.slice(0, 300) })} aria-label="Fechamento" placeholder="Próximo passo" />
        <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); void generate(note.trim()) }}>
          <Input value={note} onChange={(event) => setNote(event.target.value.slice(0, 600))} aria-label="Ajuste" placeholder="Ajuste (ex.: pacote de 3 meses)" className="min-w-0 flex-1" />
          <Button type="submit" variant="outline" disabled={busy} aria-label="Gerar de novo">{busy ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}</Button>
        </form>
      </div> : null}
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      {proposal ? <div className="flex flex-wrap gap-2 pt-1">
        <Button type="button" variant="outline" className="flex-1" onClick={pdf} disabled={busy || !proposal.items.some((item) => item.name.trim())}><Printer />Baixar PDF</Button>
        {whatsapp ? <Button type="button" onClick={() => void sendLink()} disabled={busy || !proposal.items.some((item) => item.name.trim())} className="flex-1 bg-emerald-500 font-semibold text-emerald-950 hover:bg-emerald-400">
          <MessageCircle />Enviar no WhatsApp</Button> : null}
      </div> : null}
      {proposal && whatsapp ? <p className="text-xs text-muted-foreground">Vai como link: você recebe um aviso quando o cliente abrir.</p> : null}

    </DialogContent>
  </Dialog>
}
