"use client"

import Link from "next/link"
import { useCallback, useEffect, useRef, useState } from "react"
import { ArrowLeft, CircleAlert, LoaderCircle, Maximize2, Play, Plus, Save, Search, X, ZoomIn, ZoomOut } from "lucide-react"
import { ImmersiveShell } from "@/components/app-shell/immersive-shell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { getFlow, getSettings, saveFlow } from "@/lib/attendance/api"
import { blockKind, blockKinds, categories, newNode, problems, type CategoryId, type Definition, type FlowNode } from "@/lib/attendance/catalog"
import { cn } from "@/lib/utils"
import { AttendanceCanvas, BlockIcon, NODE_WIDTH, nodeHeight, type View } from "./attendance-canvas"
import { AttendanceNav } from "./attendance-nav"
import { BlockPanel } from "./block-panel"
import { FlowSimulator } from "./flow-simulator"

type Loaded = { name: string; definition: Definition; enabled: boolean }

export function FlowEditor({ flowId, hasWhatsApp }: { flowId: string; hasWhatsApp: boolean }) {
  const [flow, setFlow] = useState<Loaded | null>(null)
  const [loadError, setLoadError] = useState("")
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null)
  const [view, setView] = useState<View>({ x: 40, y: 60, zoom: 0.85 })
  const [selectedId, setSelectedId] = useState("")
  const [openId, setOpenId] = useState("")
  const [pickerOpen, setPickerOpen] = useState(false)
  const [search, setSearch] = useState("")
  const [testOpen, setTestOpen] = useState(false)
  const [liveId, setLiveId] = useState("")
  const [queues, setQueues] = useState<string[]>([])
  const areaRef = useRef<HTMLDivElement>(null)

  const fit = useCallback((definition: Definition) => {
    const area = areaRef.current
    if (!area || !definition.nodes.length) return
    const xs = definition.nodes.map((node) => node.x), ys = definition.nodes.map((node) => node.y)
    const minX = Math.min(...xs), minY = Math.min(...ys)
    const maxX = Math.max(...xs) + NODE_WIDTH, maxY = Math.max(...definition.nodes.map((node) => node.y + nodeHeight(node)))
    const zoom = Math.min(1, Math.max(0.3, Math.min((area.clientWidth - 80) / (maxX - minX), (area.clientHeight - 80) / (maxY - minY))))
    setView({ zoom, x: 40 - minX * zoom + Math.max(0, (area.clientWidth - 80 - (maxX - minX) * zoom) / 2), y: 40 - minY * zoom })
  }, [])

  useEffect(() => {
    getFlow(flowId).then((data) => { setFlow({ name: data.name, definition: data.definition, enabled: data.enabled }); requestAnimationFrame(() => fit(data.definition)) })
      .catch((reason: unknown) => setLoadError(reason instanceof Error ? reason.message : "Não foi possível abrir o fluxo."))
    getSettings().then((settings) => setQueues(settings.queues.map((queue) => queue.name))).catch(() => {})
  }, [flowId, fit])

  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault() }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [dirty])

  function change(definition: Definition) {
    setFlow((current) => current ? { ...current, definition } : current)
    setDirty(true); setMessage(null)
  }

  const save = useCallback(async (enabled?: boolean) => {
    if (!flow) return
    const wantEnabled = enabled ?? flow.enabled
    if (wantEnabled) {
      const found = problems(flow.definition)
      if (found.length) { setMessage({ tone: "error", text: `Antes de ativar: ${found.slice(0, 2).join(" ")}` }); return }
    }
    setSaving(true); setMessage(null)
    try {
      const saved = await saveFlow(flowId, flow.name, flow.definition, wantEnabled)
      setFlow((current) => current ? { ...current, enabled: saved.enabled } : current)
      setDirty(false)
      setMessage({ tone: "ok", text: enabled === true ? "Fluxo ativo: ele já responde às novas mensagens do seu WhatsApp." : enabled === false ? "Fluxo desativado." : "Salvo." })
    } catch (reason) {
      setMessage({ tone: "error", text: reason instanceof Error ? reason.message : "Não foi possível salvar." })
    }
    setSaving(false)
  }, [flow, flowId])

  useEffect(() => {
    function keys(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") { event.preventDefault(); void save() }
      const typing = event.target instanceof HTMLElement && event.target.closest("input, textarea, select, [contenteditable]")
      if ((event.key === "Delete" || event.key === "Backspace") && selectedId && !openId && !typing) removeNode(selectedId)
    }
    window.addEventListener("keydown", keys)
    return () => window.removeEventListener("keydown", keys)
  })

  function addBlock(type: string) {
    if (!flow) return
    const area = areaRef.current
    const cx = area ? (area.clientWidth / 2 - view.x) / view.zoom - NODE_WIDTH / 2 : 200
    const cy = area ? (area.clientHeight / 2 - view.y) / view.zoom - 40 : 200
    const offset = (flow.definition.nodes.length % 5) * 24
    const node = newNode(type, Math.round(cx + offset), Math.round(cy + offset))
    change({ ...flow.definition, nodes: [...flow.definition.nodes, node] })
    setPickerOpen(false); setSearch(""); setSelectedId(node.id); setOpenId(node.id)
  }
  function updateNode(node: FlowNode) {
    if (!flow) return
    change({ ...flow.definition, nodes: flow.definition.nodes.map((item) => item.id === node.id ? node : item) })
  }
  function removeNode(id: string) {
    if (!flow) return
    const node = flow.definition.nodes.find((item) => item.id === id)
    if (!node || node.type === "start") return
    change({ nodes: flow.definition.nodes.filter((item) => item.id !== id), edges: flow.definition.edges.filter((edge) => edge.from !== id && edge.to !== id) })
    setSelectedId(""); setOpenId("")
  }

  const opened = flow?.definition.nodes.find((node) => node.id === openId)
  const term = search.trim().toLowerCase()
  const pickable = blockKinds.filter((kind) => kind.type !== "start" && (!term || `${kind.label} ${kind.description}`.toLowerCase().includes(term)))
  const zoomBy = (factor: number) => setView((current) => ({ ...current, zoom: Math.min(1.8, Math.max(0.25, current.zoom * factor)) }))

  const topBar = <>
    <Link href="/app/atendimento" className="grid size-8 shrink-0 place-items-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Voltar aos fluxos"><ArrowLeft className="size-4" /></Link>
    {flow ? <>
      <input value={flow.name} onChange={(event) => { setFlow({ ...flow, name: event.target.value.slice(0, 120) }); setDirty(true) }} aria-label="Nome do fluxo" className="min-w-0 flex-1 truncate bg-transparent text-sm font-semibold outline-none" />
      <span className="hidden text-xs text-muted-foreground sm:inline" role="status">{saving ? "Salvando…" : dirty ? "Alterações não salvas" : "Salvo"}</span>
      <button type="button" role="switch" aria-checked={flow.enabled} disabled={saving} onClick={() => void save(!flow.enabled)}
        title={flow.enabled ? "Respondendo no WhatsApp" : "Ative para responder no WhatsApp"}
        className={cn("inline-flex h-8 shrink-0 items-center gap-2 rounded-full border px-3 text-xs font-medium transition", flow.enabled ? "border-emerald-400/50 bg-emerald-400/15 text-emerald-300" : "text-muted-foreground hover:text-foreground")}>
        <span className={cn("relative h-4 w-7 rounded-full transition", flow.enabled ? "bg-emerald-400" : "bg-muted")}><span className={cn("absolute top-0.5 size-3 rounded-full bg-white transition-all", flow.enabled ? "left-3.5" : "left-0.5")} /></span>
        <span className="hidden sm:inline">{flow.enabled ? "Ativo" : "Inativo"}</span>
      </button>
      <Button size="sm" variant="outline" className="border-emerald-400/40 text-emerald-300" onClick={() => setTestOpen(true)}><Play /><span className="hidden sm:inline">Testar</span></Button>
      <Button size="sm" onClick={() => void save()} disabled={saving || !dirty}>{saving ? <LoaderCircle className="animate-spin" /> : <Save />}<span className="hidden sm:inline">Salvar</span></Button>
    </> : <span className="text-sm text-muted-foreground">Fluxo de atendimento</span>}
  </>

  return <ImmersiveShell label="KIARA Atendimento" sidebar={(close) => <AttendanceNav hasWhatsApp={hasWhatsApp} onNavigate={close} />} topBar={topBar}>
    {loadError ? <p role="alert" className="m-6 rounded-xl border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive">{loadError}</p>
      : !flow ? <p className="m-6 flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" />Abrindo o fluxo…</p>
        : <div ref={areaRef} className="relative flex min-h-0 flex-1">
          <AttendanceCanvas definition={flow.definition} onChange={change} view={view} onViewChange={setView} selectedId={selectedId} onSelect={setSelectedId} onOpen={setOpenId} liveId={liveId} />
          <div className="absolute left-3 top-3 z-10 flex flex-col gap-2">
            <Button onClick={() => setPickerOpen((open) => !open)} aria-expanded={pickerOpen} className="self-start shadow-lg"><Plus />Adicionar bloco</Button>
            {pickerOpen ? <div className="w-[min(340px,calc(100vw-2rem))] overflow-hidden rounded-2xl border bg-popover shadow-2xl" role="dialog" aria-label="Adicionar bloco">
              <div className="flex items-center justify-between px-4 pt-3"><p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Adicionar bloco</p>
                <button type="button" className="text-muted-foreground hover:text-foreground" aria-label="Fechar" onClick={() => setPickerOpen(false)}><X className="size-4" /></button></div>
              <div className="relative px-3 py-2"><Search className="pointer-events-none absolute left-5.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                <Input autoFocus value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Buscar bloco…" className="pl-8" aria-label="Buscar bloco"
                  onKeyDown={(event) => { if (event.key === "Enter" && pickable[0]) addBlock(pickable[0].type); if (event.key === "Escape") setPickerOpen(false) }} /></div>
              <ul className="max-h-[min(420px,55dvh)] overflow-y-auto border-t p-1.5">{pickable.map((kind) => {
                const color = categories[kind.category as CategoryId].color
                return <li key={kind.type}><button type="button" onClick={() => addBlock(kind.type)} className="flex w-full items-start gap-3 rounded-xl px-2.5 py-2.5 text-left hover:bg-muted">
                  <span className="grid size-9 shrink-0 place-items-center rounded-lg" style={{ background: `color-mix(in oklab, ${color} 16%, transparent)`, color }}><BlockIcon name={kind.icon} className="size-4" /></span>
                  <span className="min-w-0"><span className="block text-sm font-semibold">{kind.label}</span><span className="line-clamp-2 block text-xs text-muted-foreground">{kind.description}</span></span>
                </button></li>
              })}{!pickable.length ? <li className="p-4 text-center text-sm text-muted-foreground">Nenhum bloco com esse nome.</li> : null}</ul>
            </div> : null}
          </div>
          <div className="absolute bottom-3 right-3 z-10 flex gap-1 rounded-xl border bg-popover/90 p-1 shadow-lg backdrop-blur">
            <Button variant="ghost" size="icon-sm" aria-label="Afastar" onClick={() => zoomBy(0.85)}><ZoomOut /></Button>
            <Button variant="ghost" size="icon-sm" aria-label="Aproximar" onClick={() => zoomBy(1.15)}><ZoomIn /></Button>
            <Button variant="ghost" size="icon-sm" aria-label="Ver o fluxo inteiro" onClick={() => fit(flow.definition)}><Maximize2 /></Button>
          </div>
          {message ? <div role={message.tone === "error" ? "alert" : "status"} className={cn("absolute bottom-3 left-3 z-10 flex max-w-[min(520px,calc(100%-9rem))] items-start gap-2 rounded-xl border px-3 py-2 text-sm shadow-lg backdrop-blur",
            message.tone === "error" ? "border-destructive/40 bg-destructive/15 text-destructive" : "border-emerald-400/40 bg-emerald-400/10 text-emerald-200")}>
            {message.tone === "error" ? <CircleAlert className="mt-0.5 size-4 shrink-0" /> : null}<span>{message.text}</span>
            <button type="button" aria-label="Fechar aviso" className="ml-1 opacity-70 hover:opacity-100" onClick={() => setMessage(null)}><X className="size-3.5" /></button>
          </div> : null}
          {flow.definition.nodes.length <= 1 ? <p className="pointer-events-none absolute inset-x-0 top-1/2 mx-auto max-w-sm text-center text-sm text-muted-foreground">Clique em <b>Adicionar bloco</b> e ligue a bolinha da direita do Início ao primeiro passo.</p> : null}
        </div>}
    {opened && flow && blockKind(opened.type) ? <BlockPanel node={opened} definition={flow.definition} queues={queues} onChange={updateNode}
      onDelete={() => removeNode(opened.id)} onClose={() => setOpenId("")} onTest={() => { setOpenId(""); setTestOpen(true) }} /> : null}
    <Sheet open={testOpen} onOpenChange={(open) => { setTestOpen(open); if (!open) setLiveId("") }} modal={false}>
      <SheetContent side="right" className="w-full gap-0 p-0 sm:max-w-md" onInteractOutside={(event) => event.preventDefault()}>
        <SheetHeader className="sr-only"><SheetTitle>Testar o fluxo</SheetTitle><SheetDescription>Conversa de teste com o fluxo</SheetDescription></SheetHeader>
        {flow ? <FlowSimulator definition={flow.definition} onLive={setLiveId} /> : null}
      </SheetContent>
    </Sheet>
  </ImmersiveShell>
}
