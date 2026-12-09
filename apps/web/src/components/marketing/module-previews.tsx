import type { CSSProperties } from "react"
import { cn } from "@/lib/utils"
import styles from "./landing.module.css"

/** Illustrative mini previews of each module (no real customer data). */
export function LeadsPreview() {
  const rows: [string, string, string, string][] = [
    ["CA", "Clínica Aurora", "Novo", "rgb(56 189 248 / .18)"],
    ["SS", "Studio Sorriso", "Qualificado", "rgb(167 139 250 / .25)"],
    ["OP", "Odonto Prime", "Em contato", "rgb(250 204 21 / .18)"],
    ["DB", "Dental Blanc", "Oportunidade", "rgb(232 121 249 / .2)"],
  ]
  return <div className={styles.preview} aria-hidden="true">
    {rows.map(([initials, name, stage, tone]) => <div key={name} className={styles.leadRow}><span className={styles.avatar}>{initials}</span>{name}<span className={styles.pill} style={{ background: tone }}>{stage}</span></div>)}
  </div>
}

export function WhatsAppPreview() {
  return <div className={styles.preview} aria-hidden="true"><div className={styles.bubbles}>
    <span className={cn(styles.bubble, styles.bubbleIn)}>Oi! Vocês fazem site com agendamento?</span>
    <span className={cn(styles.bubble, styles.bubbleOut)} style={{ animationDelay: ".5s" }}>Fazemos sim! O plano com agenda online inclui domínio e suporte. Quer que eu envie a proposta?</span>
    <span className={cn(styles.bubble, styles.bubbleIn)} style={{ animationDelay: "1s" }}>Quero, por favor 🙌</span>
    <span className={styles.typing}><i /><i /><i /></span>
  </div></div>
}

/** A business card being read: the scan line passes and the fields it found pop in. */
export function PresencialPreview() {
  const fields: [string, string][] = [["Nome", "Ana Souza"], ["WhatsApp", "(51) 99876-5432"], ["Empresa", "Pulso Marketing"], ["Sócia", "Conferida ✓"]]
  return <div className={styles.preview} aria-hidden="true">
    <div className={styles.scanCard}><b>Pulso</b><span>Ana Souza</span><small>Diretora Comercial</small><i className={styles.scanLine} /></div>
    <div className={styles.scanFields}>{fields.map(([label, value], index) => <span key={label} className={styles.scanField} style={{ animationDelay: `${.6 + index * .35}s` }}><small>{label}</small>{value}</span>)}</div>
  </div>
}

/** The CRM funnel: deals move from one stage to the next. */
export function PipelinePreview() {
  const columns: [string, string, string[]][] = [
    ["Novos", "#38bdf8", ["Clínica Aurora", "Pulso"]],
    ["Em contato", "#facc15", ["Odonto Prime"]],
    ["Oportunidade", "#e879f9", ["Dental Blanc"]],
  ]
  return <div className={styles.preview} aria-hidden="true"><div className={styles.board}>
    {columns.map(([title, tone, deals], column) => <div key={title} className={styles.column} style={{ "--tone": tone } as CSSProperties}>
      <small>{title}</small>
      {deals.map((deal, index) => <span key={deal} className={cn(styles.deal, column === 0 && index === 1 && styles.dealMoving)} style={{ animationDelay: `${column * .2 + index * .15}s` }}>{deal}</span>)}
    </div>)}
  </div></div>
}

/** A service flow: start → menu → AI or a queue; a pulse runs along the wires. */
export function FlowPreview() {
  const nodes: [string, string, string, string][] = [
    ["Início", "6%", "44%", "#f5a524"], ["Menu", "32%", "44%", "#34d399"], ["IA responde", "62%", "16%", "#a78bfa"],
    ["Coletar CPF", "62%", "44%", "#2dd4bf"], ["Fila N2", "62%", "72%", "#38bdf8"],
  ]
  return <div className={styles.preview} aria-hidden="true"><div className={styles.flowMini}>
    <svg viewBox="0 0 300 200" preserveAspectRatio="none">
      {["M60 98 C 80 98, 80 98, 100 98", "M150 98 C 170 98, 170 42, 190 42", "M150 98 C 170 98, 170 98, 190 98", "M150 98 C 170 98, 170 154, 190 154"].map((d) => <g key={d}><path d={d} /><path d={d} className={styles.flowPulse} /></g>)}
    </svg>
    {nodes.map(([label, left, top, dot], index) => <span key={label} className={styles.flowNode} style={{ left, top, "--dot": dot, animationDelay: `${index * .15}s` } as CSSProperties}><i />{label}</span>)}
  </div></div>
}

/** The day's routines: what ran on its own and what is waiting for approval. */
export function RoutinePreview() {
  const rows: [string, string, string, string][] = [
    ["08:00", "Resumo diário do CRM", "Enviado", "rgb(52 211 153 / .2)"],
    ["09:00", "Primeira mensagem · 6 leads", "Aprovar", "rgb(167 139 250 / .28)"],
    ["10:00", "Follow-up · 3 sem resposta", "Aprovar", "rgb(167 139 250 / .28)"],
    ["Seg", "Retomar negociações paradas", "Agendado", "rgb(255 255 255 / .1)"],
  ]
  return <div className={styles.preview} aria-hidden="true">
    {rows.map(([time, label, status, tone]) => <div key={label} className={styles.leadRow}><span className={styles.timeBadge}>{time}</span>{label}<span className={styles.pill} style={{ background: tone }}>{status}</span></div>)}
  </div>
}

/** Campanha completa: Kiara's team delivers one step after another. */
export function CampaignPreview() {
  const rows: [string, string, string, string][] = [
    ["ES", "Estrategista · ângulo e 6 peças", "Feito", "rgb(52 211 153 / .2)"],
    ["RE", "Redatora · 6 legendas", "Feito", "rgb(52 211 153 / .2)"],
    ["DE", "Designer · artes do feed e stories", "Feito", "rgb(52 211 153 / .2)"],
    ["RV", "Revisora · tudo conferido", "Aprovar", "rgb(167 139 250 / .28)"],
  ]
  return <div className={styles.preview} aria-hidden="true">
    {rows.map(([initials, label, status, tone]) => <div key={label} className={styles.leadRow}><span className={styles.avatar}>{initials}</span>{label}<span className={styles.pill} style={{ background: tone }}>{status}</span></div>)}
  </div>
}
