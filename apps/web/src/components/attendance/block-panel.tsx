"use client"

import { useRef, useState } from "react"
import { ArrowRight, Braces, Check, Copy, LogIn, LogOut, Play, Plus, Search, SlidersHorizontal, Trash2, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { blockKind, builtinVariables, categories, flowVariables, newId, optionList, ports, variableName, type Definition, type Field, type FlowNode } from "@/lib/attendance/catalog"
import { cn } from "@/lib/utils"
import { BlockIcon } from "./attendance-canvas"

type Variable = { name: string; label: string; example?: string }
const selectClass = "h-9 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"

/** Insert text at the caret of an input or textarea (or at the end). */
function insertAt(element: HTMLInputElement | HTMLTextAreaElement | null, current: string, text: string): string {
  if (!element || element.selectionStart === null) return current + text
  const start = element.selectionStart, end = element.selectionEnd ?? start
  requestAnimationFrame(() => { element.focus(); element.setSelectionRange(start + text.length, start + text.length) })
  return current.slice(0, start) + text + current.slice(end)
}

function VariableMenu({ variables, onPick }: { variables: Variable[]; onPick: (name: string) => void }) {
  return <DropdownMenu>
    <DropdownMenuTrigger asChild><button type="button" className="grid size-7 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Inserir variável"><Braces className="size-4" /></button></DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="max-h-72 overflow-y-auto">
      {variables.map((variable) => <DropdownMenuItem key={variable.name} onSelect={() => onPick(variable.name)}>
        <span className="font-mono text-xs text-emerald-300">{`{{${variable.name}}}`}</span><span className="ml-2 text-xs text-muted-foreground">{variable.label}</span>
      </DropdownMenuItem>)}
    </DropdownMenuContent>
  </DropdownMenu>
}

function FieldEditor({ field, node, onChange, variables, queues, register }: {
  field: Field
  node: FlowNode
  onChange: (config: Record<string, unknown>) => void
  variables: Variable[]
  queues: string[]
  register: (element: HTMLInputElement | HTMLTextAreaElement | null, key: string) => void
}) {
  const value = node.config[field.key]
  const set = (next: unknown) => onChange({ ...node.config, [field.key]: next })
  const id = `field-${node.id}-${field.key}`
  const elementRef = useRef<HTMLInputElement | HTMLTextAreaElement | null>(null)
  const bind = (element: HTMLInputElement | HTMLTextAreaElement | null) => { elementRef.current = element; register(element, field.key) }
  const label = <label htmlFor={id} className="text-sm font-medium">{field.label}</label>
  const hint = field.hint ? <p className="text-xs text-muted-foreground">{field.hint}</p> : null

  if (field.type === "options") {
    const list = optionList(value)
    return <div className="space-y-2">
      <p className="text-sm font-medium">{field.label}</p>
      <ol className="space-y-2">{list.map((option, index) => <li key={option.id} className="flex items-center gap-2">
        <span className="w-5 text-right text-xs tabular-nums text-muted-foreground">{index + 1}.</span>
        <Input value={option.label} maxLength={24} aria-label={`Opção ${index + 1}`} placeholder={`Opção ${index + 1}`}
          onChange={(event) => set(list.map((item) => item.id === option.id ? { ...item, label: event.target.value } : item))} />
        <Button type="button" variant="ghost" size="icon" aria-label={`Remover opção ${index + 1}`} disabled={list.length <= 1} onClick={() => set(list.filter((item) => item.id !== option.id))}><X /></Button>
      </li>)}</ol>
      <Button type="button" variant="outline" size="sm" disabled={list.length >= 10} onClick={() => set([...list, { id: newId("o"), label: "" }])}><Plus />Adicionar</Button>
      {hint}
    </div>
  }
  if (field.type === "select") {
    return <div className="space-y-1.5">{label}
      <select id={id} className={selectClass} value={String(value ?? field.options?.[0]?.value ?? "")} onChange={(event) => set(event.target.value)}>
        {field.options?.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>{hint}</div>
  }
  if (field.type === "number") {
    return <div className="space-y-1.5">{label}
      <Input id={id} type="number" inputMode="numeric" min={field.min} max={field.max} value={value === undefined || value === null ? "" : String(value)}
        onChange={(event) => set(event.target.value === "" ? 0 : Math.max(field.min ?? 0, Math.min(field.max ?? 100000, Number(event.target.value) || 0)))} />{hint}</div>
  }
  if (field.type === "variable") {
    return <div className="space-y-1.5">{label}
      <Input id={id} className="font-mono" value={String(value ?? "")} placeholder={field.placeholder} maxLength={40}
        onChange={(event) => set(event.target.value)} onBlur={(event) => set(variableName(event.target.value))} />
      {hint ?? <p className="text-xs text-muted-foreground">Use depois como <span className="font-mono">{`{{${variableName(value) || field.placeholder}}}`}</span></p>}</div>
  }
  if (field.type === "queue") {
    return <div className="space-y-1.5">{label}
      <Input id={id} list={`${id}-queues`} value={String(value ?? "")} placeholder={field.placeholder} maxLength={80} onChange={(event) => set(event.target.value)} />
      <datalist id={`${id}-queues`}>{queues.map((queue) => <option key={queue} value={queue} />)}</datalist>
      <p className="text-xs text-muted-foreground">Escolha uma fila de Filas e horários ou escreva o nome.</p></div>
  }
  const text = String(value ?? "")
  const pick = (name: string) => set(insertAt(elementRef.current, text, `{{${name}}}`))
  return <div className="space-y-1.5">
    <div className="flex items-center justify-between gap-2">{label}{field.variables ? <VariableMenu variables={variables} onPick={pick} /> : null}</div>
    {field.type === "textarea"
      ? <Textarea id={id} ref={bind} rows={3} value={text} placeholder={field.placeholder} maxLength={2000} onChange={(event) => set(event.target.value)} />
      : <Input id={id} ref={bind} value={text} placeholder={field.placeholder} maxLength={300} onChange={(event) => set(event.target.value)} />}
    {hint}
  </div>
}

/** Block settings: available variables (input), parameters, and what the block produces and where it goes (output). */
export function BlockPanel({ node, definition, queues, onChange, onDelete, onClose, onTest }: {
  node: FlowNode
  definition: Definition
  queues: string[]
  onChange: (node: FlowNode) => void
  onDelete: () => void
  onClose: () => void
  onTest: () => void
}) {
  const kind = blockKind(node.type)!
  const [search, setSearch] = useState("")
  const [copied, setCopied] = useState("")
  const lastField = useRef<{ element: HTMLInputElement | HTMLTextAreaElement; key: string } | null>(null)
  const produced = flowVariables(definition)
  const variables: Variable[] = [...builtinVariables, ...produced.map((item) => ({ name: item.name, label: `Coletada em ${item.from}` }))]
  const shown = variables.filter((item) => !search.trim() || `${item.name} ${item.label}`.toLowerCase().includes(search.trim().toLowerCase()))
  const setConfig = (config: Record<string, unknown>) => onChange({ ...node, config })
  const visible = kind.fields.filter((field) => !field.when || String(node.config[field.when.key] ?? "") === field.when.value)
  const outputs = ports(node)
  const targetName = (port: string) => {
    const edge = definition.edges.find((item) => item.from === node.id && (item.port ?? "out") === port)
    const target = edge ? definition.nodes.find((item) => item.id === edge.to) : undefined
    return target ? String(target.config.label ?? "").trim() || blockKind(target.type)?.label || "Bloco" : ""
  }
  const ownVariable = ["collect", "wait", "menu", "set"].includes(node.type) ? variableName(node.config.variable) || (node.type === "menu" ? "opcao" : node.type === "set" ? "" : "resposta") : ""

  function copy(text: string) {
    void navigator.clipboard?.writeText(text).then(() => { setCopied(text); setTimeout(() => setCopied(""), 1500) }).catch(() => {})
  }
  function insertVariable(name: string) {
    const target = lastField.current
    if (!target) { copy(`{{${name}}}`); return }
    const current = String(node.config[target.key] ?? "")
    setConfig({ ...node.config, [target.key]: insertAt(target.element, current, `{{${name}}}`) })
  }

  return <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent showCloseButton={false} className="flex h-[min(92dvh,860px)] max-w-[calc(100%-1rem)] flex-col gap-0 overflow-hidden p-0 sm:max-w-6xl">
      <header className="flex items-center gap-3 border-b px-4 py-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg" style={{ background: `color-mix(in oklab, ${categories[kind.category].color} 18%, transparent)`, color: categories[kind.category].color }}><BlockIcon name={kind.icon} className="size-4" /></span>
        <div className="min-w-0 flex-1">
          <DialogTitle className="truncate text-base">{String(node.config.label ?? "").trim() || kind.label}</DialogTitle>
          <DialogDescription className="truncate text-xs">{kind.description}</DialogDescription>
        </div>
        <Button type="button" variant="outline" size="sm" className="border-emerald-400/40 text-emerald-300" onClick={onTest} aria-label="Testar fluxo"><Play /><span className="hidden sm:inline">Testar fluxo</span></Button>
        {node.type !== "start" ? <Button type="button" variant="ghost" size="icon" aria-label="Apagar bloco" className="text-muted-foreground hover:text-destructive" onClick={onDelete}><Trash2 /></Button> : null}
        <Button type="button" size="sm" onClick={onClose} aria-label="Concluir"><Check /><span className="hidden sm:inline">Concluir</span></Button>
      </header>
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:grid lg:grid-cols-[280px_1fr_280px] lg:overflow-hidden">
        <section aria-label="Variáveis disponíveis" className="order-2 flex flex-col border-t lg:order-1 lg:min-h-0 lg:border-r lg:border-t-0">
          <h3 className="flex items-center gap-2 px-4 pb-2 pt-4 text-xs font-semibold uppercase tracking-wide"><LogIn className="size-3.5" aria-hidden="true" />Entrada</h3>
          <div className="px-4">
            <div className="relative"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
              <Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Buscar variável…" className="pl-8" aria-label="Buscar variável" /></div>
            <p className="mt-2 text-xs text-muted-foreground">{variables.length} variáveis. Clique para inserir no campo selecionado.</p>
          </div>
          <ul className="mt-2 max-h-72 space-y-1 overflow-y-auto px-2 pb-4 lg:max-h-none lg:min-h-0 lg:flex-1">{shown.map((variable) => <li key={variable.name}>
            <button type="button" onClick={() => insertVariable(variable.name)} className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left hover:bg-muted">
              <span className="grid size-6 shrink-0 place-items-center rounded-md bg-emerald-400/15 font-mono text-[11px] text-emerald-300">T</span>
              <span className="min-w-0 flex-1"><span className="block truncate font-mono text-xs">{variable.name}</span><span className="block truncate text-xs text-muted-foreground">{variable.label}{variable.example ? ` · ex.: ${variable.example}` : ""}</span></span>
            </button>
          </li>)}</ul>
        </section>
        <section aria-label="Parâmetros" className="order-1 space-y-5 p-4 sm:p-5 lg:order-2 lg:min-h-0 lg:overflow-y-auto">
          <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide"><SlidersHorizontal className="size-3.5" aria-hidden="true" />Parâmetros</h3>
          <div className="rounded-xl border bg-muted/30 p-3 text-sm">
            <p>{kind.description}</p>
            <p className="mt-1.5 text-xs text-muted-foreground"><b>Entrada:</b> {kind.input} · <b>Saída:</b> {kind.output}</p>
          </div>
          <div className="space-y-1.5"><label htmlFor={`label-${node.id}`} className="text-sm font-medium">Nome do bloco</label>
            <Input id={`label-${node.id}`} value={String(node.config.label ?? "")} placeholder={kind.label} maxLength={60} onChange={(event) => setConfig({ ...node.config, label: event.target.value })} /></div>
          {visible.map((field) => <FieldEditor key={field.key} field={field} node={node} onChange={setConfig} variables={variables} queues={queues}
            register={(element, key) => { if (element) element.onfocus = () => { lastField.current = { element, key } } }} />)}
          {node.type === "hours" ? <p className="text-sm text-muted-foreground">Os dias e horários ficam em <b>Filas e horários</b>, no menu do Atendimento.</p> : null}
          {node.type === "ai_answer" ? <p className="rounded-xl border border-violet-400/25 bg-violet-400/5 p-3 text-xs text-muted-foreground">A IA usa o que está em Configurar atendimento e no conhecimento da empresa. Ela não inventa preço nem prazo: quando não souber, segue pela saída &quot;Precisa de atendente&quot;.</p> : null}
        </section>
        <section aria-label="Saída" className="order-3 flex flex-col gap-5 border-t p-4 lg:min-h-0 lg:overflow-y-auto lg:border-l lg:border-t-0">
          <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide"><LogOut className="size-3.5" aria-hidden="true" />Saída</h3>
          {ownVariable ? <div><p className="mb-2 text-xs font-semibold uppercase tracking-wide text-emerald-300">Variável produzida</p>
            <button type="button" onClick={() => copy(`{{${ownVariable}}}`)} className="flex w-full items-center justify-between rounded-lg border bg-muted/30 px-3 py-2 font-mono text-xs">
              {`{{${ownVariable}}}`}{copied === `{{${ownVariable}}}` ? <Check className="size-4 text-emerald-300" /> : <Copy className="size-4 text-muted-foreground" />}
            </button></div> : null}
          <div><p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Caminhos</p>
            {!outputs.length ? <p className="text-sm text-muted-foreground">{node.type === "transfer" ? "A conversa vai para a fila e o fluxo termina." : "O atendimento automático termina aqui."}</p>
              : <ul className="space-y-2">{outputs.map((port) => { const target = targetName(port.id); return <li key={port.id} className="rounded-lg border p-2.5 text-sm">
                <p className="font-medium">{port.label || "Seguinte"}</p>
                <p className={cn("mt-0.5 flex items-center gap-1 text-xs", target ? "text-muted-foreground" : "text-amber-300")}><ArrowRight className="size-3" aria-hidden="true" />{target || "Sem ligação: o atendimento termina"}</p>
              </li> })}</ul>}
            {outputs.length ? <p className="mt-3 text-xs text-muted-foreground">Para ligar, arraste da bolinha à direita do bloco até o próximo bloco no canvas.</p> : null}
          </div>
        </section>
      </div>
    </DialogContent>
  </Dialog>
}
