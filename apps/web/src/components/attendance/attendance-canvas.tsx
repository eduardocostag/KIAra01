"use client"

import { useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react"
import { BellRing, BrainCircuit, CalendarClock, CircleCheck, Clock, GitBranch, Headset, ListOrdered, MessageCircle, Sparkles, TextCursorInput, UsersRound, Variable, X, Zap, type LucideIcon } from "lucide-react"
import { blockKind, categories, newId, ports, preview, type Definition, type FlowEdge, type FlowNode } from "@/lib/attendance/catalog"
import { cn } from "@/lib/utils"
import styles from "./attendance.module.css"

export const NODE_WIDTH = 256
const HEAD = 62
const ROW = 26
export type View = { x: number; y: number; zoom: number }

const icons: Record<string, LucideIcon> = { BellRing, BrainCircuit, CalendarClock, CircleCheck, Clock, GitBranch, Headset, ListOrdered, MessageCircle, Sparkles, TextCursorInput, UsersRound, Variable, Zap }

export function BlockIcon({ name, className }: { name: string; className?: string }) {
  const Icon = icons[name] ?? Zap
  return <Icon className={className} aria-hidden="true" />
}

/** Blocks with named exits list them under the title; a plain block has one exit beside the title. */
function layout(node: FlowNode) {
  const exits = ports(node)
  const listed = exits.length > 1 || exits.some((port) => port.label)
  const height = HEAD + (listed ? exits.length * ROW + 8 : 0)
  const portY = (index: number) => (listed ? HEAD + 4 + index * ROW + ROW / 2 : HEAD / 2)
  return { exits, listed, height, portY }
}

export function nodeHeight(node: FlowNode) {
  return layout(node).height
}

function curve(a: { x: number; y: number }, b: { x: number; y: number }) {
  const dx = Math.max(60, Math.abs(b.x - a.x) / 2)
  return `M ${a.x} ${a.y} C ${a.x + dx} ${a.y}, ${b.x - dx} ${b.y}, ${b.x} ${b.y}`
}

type Drag =
  | { mode: "pan"; startX: number; startY: number; origin: View }
  | { mode: "node"; id: string; startX: number; startY: number; originX: number; originY: number; moved: boolean }
  | { mode: "connect"; from: string; port: string }

/** Block-and-wire editor for service flows: pan, wheel zoom, drag blocks, wire an exit to a block, click to edit. */
export function AttendanceCanvas({ definition, onChange, view, onViewChange, selectedId, onSelect, onOpen, liveId }: {
  definition: Definition
  onChange: (definition: Definition) => void
  view: View
  onViewChange: (view: View) => void
  selectedId: string
  onSelect: (id: string) => void
  onOpen: (id: string) => void
  /** The block the test conversation is waiting at. */
  liveId?: string
}) {
  const rootRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<Drag | null>(null)
  const [draft, setDraft] = useState<{ from: { x: number; y: number }; to: { x: number; y: number } } | null>(null)
  const [selectedEdge, setSelectedEdge] = useState("")
  const [panning, setPanning] = useState(false)
  const byId = new Map(definition.nodes.map((node) => [node.id, node]))

  function exitPoint(node: FlowNode, port: string) {
    const { exits, portY } = layout(node)
    const index = Math.max(0, exits.findIndex((item) => item.id === port))
    return { x: node.x + NODE_WIDTH, y: node.y + portY(index) }
  }
  const entryPoint = (node: FlowNode) => ({ x: node.x, y: node.y + HEAD / 2 })

  function toWorld(clientX: number, clientY: number) {
    const rect = rootRef.current!.getBoundingClientRect()
    return { x: (clientX - rect.left - view.x) / view.zoom, y: (clientY - rect.top - view.y) / view.zoom }
  }

  function startPan(event: ReactPointerEvent) {
    if (event.button !== 0) return
    rootRef.current?.setPointerCapture(event.pointerId)
    dragRef.current = { mode: "pan", startX: event.clientX, startY: event.clientY, origin: view }
    setPanning(true); setSelectedEdge(""); onSelect("")
  }

  function startNode(event: ReactPointerEvent, node: FlowNode) {
    event.stopPropagation()
    if (event.button !== 0) return
    rootRef.current?.setPointerCapture(event.pointerId)
    dragRef.current = { mode: "node", id: node.id, startX: event.clientX, startY: event.clientY, originX: node.x, originY: node.y, moved: false }
    onSelect(node.id); setSelectedEdge("")
  }

  function startConnect(event: ReactPointerEvent, node: FlowNode, port: string) {
    event.stopPropagation()
    rootRef.current?.setPointerCapture(event.pointerId)
    dragRef.current = { mode: "connect", from: node.id, port }
    const from = exitPoint(node, port)
    setDraft({ from, to: from })
  }

  function move(event: ReactPointerEvent) {
    const drag = dragRef.current
    if (!drag) return
    if (drag.mode === "pan") onViewChange({ ...drag.origin, x: drag.origin.x + event.clientX - drag.startX, y: drag.origin.y + event.clientY - drag.startY })
    else if (drag.mode === "node") {
      const dx = (event.clientX - drag.startX) / view.zoom, dy = (event.clientY - drag.startY) / view.zoom
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true
      if (drag.moved) onChange({ ...definition, nodes: definition.nodes.map((node) => node.id === drag.id ? { ...node, x: Math.round(drag.originX + dx), y: Math.round(drag.originY + dy) } : node) })
    } else setDraft((current) => current ? { ...current, to: toWorld(event.clientX, event.clientY) } : current)
  }

  function end(event: ReactPointerEvent) {
    const drag = dragRef.current
    dragRef.current = null
    setPanning(false)
    if (drag?.mode === "node" && !drag.moved) { onOpen(drag.id); return }
    if (drag?.mode !== "connect") return
    setDraft(null)
    const target = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>("[data-node-id]")
    const to = target?.dataset.nodeId
    if (!to || to === drag.from || byId.get(to)?.type === "start") return
    // One wire per exit: drawing a new one replaces the old.
    const edge: FlowEdge = { id: newId("e"), from: drag.from, to, ...(drag.port !== "out" ? { port: drag.port } : {}) }
    onChange({ ...definition, edges: [...definition.edges.filter((item) => !(item.from === drag.from && (item.port ?? "out") === drag.port)), edge] })
  }

  function wheel(event: React.WheelEvent) {
    const rect = rootRef.current!.getBoundingClientRect()
    const zoom = Math.min(1.8, Math.max(0.25, view.zoom * (event.deltaY > 0 ? 0.9 : 1.1)))
    const px = event.clientX - rect.left, py = event.clientY - rect.top
    onViewChange({ zoom, x: px - ((px - view.x) / view.zoom) * zoom, y: py - ((py - view.y) / view.zoom) * zoom })
  }

  const geometry = definition.edges.flatMap((edge) => {
    const from = byId.get(edge.from), to = byId.get(edge.to)
    if (!from || !to || !ports(from).some((port) => port.id === (edge.port ?? "out"))) return []
    const a = exitPoint(from, edge.port ?? "out"), b = entryPoint(to)
    return [{ edge, d: curve(a, b), mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } }]
  })
  const deletable = geometry.find((item) => item.edge.id === selectedEdge)
  const linked = new Set(definition.edges.map((edge) => `${edge.from}:${edge.port ?? "out"}`))

  return <div ref={rootRef} className={cn(styles.canvas, panning && styles.panning)}
    style={{ backgroundSize: `${22 * view.zoom}px ${22 * view.zoom}px`, backgroundPosition: `${view.x}px ${view.y}px` }}
    onPointerDown={startPan} onPointerMove={move} onPointerUp={end} onPointerCancel={end} onWheel={wheel}
    role="application" aria-label="Editor do fluxo de atendimento: arraste para mover, roda do mouse para zoom, clique num bloco para editar">
    <div className={styles.world} style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.zoom})` }}>
      <svg className={styles.edges} width="1" height="1">
        {geometry.map(({ edge, d }) => <path key={edge.id} d={d} className={cn(styles.edge, edge.id === selectedEdge && styles.edgeSelected)}
          onPointerDown={(event) => { event.stopPropagation(); setSelectedEdge(edge.id); onSelect("") }} />)}
        {draft ? <path d={curve(draft.from, draft.to)} className={styles.edgeDraft} /> : null}
      </svg>
      {deletable ? <button type="button" className={styles.edgeDelete} style={{ left: deletable.mid.x, top: deletable.mid.y }} aria-label="Remover conexão"
        onPointerDown={(event) => event.stopPropagation()}
        onClick={() => { onChange({ ...definition, edges: definition.edges.filter((edge) => edge.id !== selectedEdge) }); setSelectedEdge("") }}><X className="size-3" /></button> : null}
      {definition.nodes.map((node) => {
        const kind = blockKind(node.type)
        if (!kind) return null
        const { exits, listed, height, portY } = layout(node)
        const label = String(node.config.label ?? "").trim() || kind.label
        return <div key={node.id} data-node-id={node.id} className={cn(styles.node, node.id === selectedId && styles.selected, node.id === liveId && styles.live)}
          style={{ left: node.x, top: node.y, width: NODE_WIDTH, height, "--accent-color": categories[kind.category].color } as CSSProperties}
          onPointerDown={(event) => startNode(event, node)} role="button" tabIndex={0} aria-label={`${label}: ${preview(node)}`}
          onKeyDown={(event) => { if (event.key === "Enter") onOpen(node.id) }}>
          {node.type !== "start" ? <span className={cn(styles.port, styles.portIn)} aria-hidden="true" /> : null}
          <div className={styles.head}>
            <span className={styles.icon}><BlockIcon name={kind.icon} /></span>
            <div className="min-w-0"><p className={styles.title}>{label}</p><p className={styles.subtitle}>{preview(node)}</p></div>
          </div>
          {listed ? <div className={styles.rows}>{exits.map((port) => <div key={port.id} className={cn(styles.row, port.tone && styles[port.tone])}><span>{port.label}</span></div>)}</div> : null}
          {exits.map((port, index) => <span key={port.id} className={cn(styles.port, styles.portOut, linked.has(`${node.id}:${port.id}`) && styles.portLinked)} style={{ top: portY(index) }}
            onPointerDown={(event) => startConnect(event, node, port.id)} aria-label={`Ligar a saída ${port.label || "seguinte"}`} />)}
        </div>
      })}
    </div>
  </div>
}
