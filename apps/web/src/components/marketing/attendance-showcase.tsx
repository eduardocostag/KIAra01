"use client"

import { useEffect, useRef, useState, type CSSProperties } from "react"
import { Headset, ListOrdered, MessageCircle, Sparkles, TextCursorInput, Zap, type LucideIcon } from "lucide-react"
import { cn } from "@/lib/utils"
import styles from "./landing.module.css"

type Line = { kind: "in" | "out" | "event"; text: string; buttons?: string[]; step: number; wait: number }

// A fictitious support conversation, played in order; `step` lights the block of the flow on the side.
const SCRIPT: Line[] = [
  { kind: "in", text: "Oi, o sistema não abre desde cedo", step: 0, wait: 900 },
  { kind: "out", text: "Olá, Carla! Sou a assistente virtual da Pulso Sistemas. Seu protocolo é 20261204-4821.", step: 1, wait: 1400 },
  { kind: "out", text: "Como posso ajudar?", buttons: ["Suporte técnico", "Financeiro", "Falar com atendente"], step: 1, wait: 900 },
  { kind: "in", text: "Suporte técnico", step: 1, wait: 1600 },
  { kind: "out", text: "Para começar, qual o seu nome completo?", step: 2, wait: 1200 },
  { kind: "in", text: "Carla Mendes", step: 2, wait: 1500 },
  { kind: "out", text: "Obrigada, Carla! Tente limpar o cache: Configurações › Armazenamento › Limpar. Funcionou?", step: 3, wait: 1800 },
  { kind: "in", text: "Não, continua travando", step: 3, wait: 1700 },
  { kind: "out", text: "Vou passar você para o suporte técnico N2, Carla. Protocolo 20261204-4821.", step: 4, wait: 1500 },
  { kind: "event", text: "Fila Suporte N2 · nome, protocolo e resumo enviados para a equipe", step: 4, wait: 900 },
]

const BLOCKS: { icon: LucideIcon; title: string; text: string; tone: string }[] = [
  { icon: Zap, title: "Início", text: "Qualquer mensagem, ou só com palavras-chave", tone: "#f5a524" },
  { icon: ListOrdered, title: "Menu", text: "Botões no WhatsApp oficial, lista numerada no QR Code", tone: "#34d399" },
  { icon: TextCursorInput, title: "Coletar dado", text: "Nome, e-mail, telefone, CPF, CNPJ ou data, com validação", tone: "#2dd4bf" },
  { icon: Sparkles, title: "IA responde", text: "Usa o conhecimento da empresa e não inventa preço nem prazo", tone: "#a78bfa" },
  { icon: Headset, title: "Transferir para a fila", text: "N1, N2, Financeiro, Recepção… com os dados já coletados", tone: "#38bdf8" },
]

/** WhatsApp conversation on the left, the flow that drives it on the right; plays when it scrolls into view. */
export function AttendanceShowcase() {
  const ref = useRef<HTMLDivElement>(null)
  const [shown, setShown] = useState(0)
  const [visible, setVisible] = useState(false)
  const [still, setStill] = useState(false)  // reduced motion: the whole conversation at once, no loop

  useEffect(() => {
    const element = ref.current
    if (!element) return
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)
    if (reduced) {
      const frame = requestAnimationFrame(() => { setStill(true); setShown(SCRIPT.length) })
      return () => cancelAnimationFrame(frame)
    }
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), { threshold: .3 })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!visible || still) return
    // The end pauses a little, then the conversation plays again.
    const delay = shown >= SCRIPT.length ? 4200 : shown === 0 ? 500 : SCRIPT[shown - 1].wait
    const timer = setTimeout(() => setShown((current) => (current >= SCRIPT.length ? 0 : current + 1)), delay)
    return () => clearTimeout(timer)
  }, [visible, still, shown])

  const typing = visible && !still && shown < SCRIPT.length && SCRIPT[shown].kind === "out"

  const lines = SCRIPT.slice(0, shown)
  const active = lines.length ? lines[lines.length - 1].step : -1

  return <div ref={ref} className={styles.showcase}>
    <div className={styles.waPhone} role="img" aria-label="Conversa de exemplo no WhatsApp: menu, coleta do nome, resposta da IA e transferência para o suporte N2">
      <div className={styles.waTop}><span className={styles.waAvatar}>PS</span><span><b>Pulso Sistemas</b><small>{typing ? "digitando…" : "online"}</small></span><MessageCircle className="ml-auto size-4 text-emerald-300" aria-hidden="true" /></div>
      <div className={styles.waBody} aria-hidden="true">
        {lines.slice(-7).map((line, index) => line.kind === "event"
          ? <span key={`${shown}-${index}`} className={styles.waEvent}>{line.text}</span>
          : <span key={`${line.text}-${index}`} className={cn(styles.waMsg, line.kind === "in" ? styles.waIn : styles.waOut)}>
            {line.text}
            {line.buttons ? <span className={styles.waButtons}>{line.buttons.map((button) => <span key={button}>{button}</span>)}</span> : null}
          </span>)}
        {typing ? <span className={styles.waTyping}><i /><i /><i /></span> : null}
      </div>
    </div>
    <div className={styles.flowBoard}>
      <ol className={styles.flowSteps} aria-label="Blocos do fluxo de atendimento">
        {BLOCKS.map(({ icon: Icon, title, text, tone }, index) => <li key={title} style={{ "--tone": tone } as CSSProperties}
          className={cn(styles.flowStep, index === active && styles.flowStepActive, index < active && styles.flowStepDone)}>
          <span className={styles.flowStepIcon}><Icon aria-hidden="true" /></span>
          <div><h3>{title}</h3><p>{text}</p></div>
        </li>)}
      </ol>
      <p className={styles.flowLegend}>Você monta o caminho arrastando blocos, testa num simulador como se fosse o cliente e ativa. Demonstração com dados fictícios.</p>
    </div>
  </div>
}
