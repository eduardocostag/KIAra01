"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type ReactNode } from "react"
import { ArrowRight, Pause, Play, RotateCcw, SkipBack, SkipForward, Subtitles, Volume2, VolumeX, X } from "lucide-react"
import { AppShell, ShellPathProvider } from "@/components/app-shell/app-shell"
import { LeadsDashboard } from "@/components/app-shell/leads-dashboard"
import { TodayQueue } from "@/components/app-shell/today-queue"
import { InboxHub } from "@/components/app-shell/inbox-hub"
import { PageHeader } from "@/components/app-shell/page-header"
import { Routines } from "@/components/automation/routines"
import { HunterClient } from "@/app/(app)/app/(leads-module)/hunter/hunter-client"
import { WhatsAppInbox } from "@/components/app-shell/whatsapp-inbox"
import { AttendanceHome } from "@/components/attendance/attendance-home"
import { FlowEditor } from "@/components/attendance/flow-editor"
import { MarketingWorkspace } from "@/components/marketing/marketing-workspace"
import { SettingsForm } from "@/components/app-shell/settings-form"
import { KiaraParticles, type KiaraMood } from "@/components/brand/kiara-particles"
import { burst } from "@/components/fx/fx"
import { DemoGates, demoEntries, demoInbox, installDemoApi, resetDemo } from "./demo-api"
import { TourSound } from "./tour-sound"
import leadsTour from "./tours/leads.json"
import whatsappTour from "./tours/whatsapp.json"
import marketingTour from "./tours/marketing.json"
import settingsTour from "./tours/settings.json"
import "./tour.css"

type Step = {
  id: string; scene: string; chapter: string; say: string
  target?: string; within?: string; text?: string
  action?: "spot" | "click" | "type" | "release"; value?: string; at?: "start" | "end"
  go?: string; wait?: string; gate?: string; close?: boolean
  /** Opens this tab first (screens split into sections, like Configurações), without a spoken line of its own. */
  tab?: string
}
type Tour = {
  id: string; title: string; module: string; finish: { label: string; href: string }; steps: Step[]
  /** Opening card: the person's first name goes before `headline`. */
  opening?: { headline: string; sub: string }
}
type Voice = Record<string, { src: string; duration: number; words: { w: string; s: number; e: number }[] }>
type Rect = { x: number; y: number; w: number; h: number }

const TOURS: Record<string, Tour> = { leads: leadsTour as Tour, whatsapp: whatsappTour as Tour, marketing: marketingTour as Tour, settings: settingsTour as Tour }
const SCENE_PATH: Record<string, string> = { intro: "/app/leads", dashboard: "/app/leads", hunter: "/app/hunter", fila: "/app/fila", contatos: "/app/pipeline", rotinas: "/app/automation", outro: "/app/leads" }
const CINEMA = new Set(["intro", "outro"])
/** Tours that stay on one screen the whole time (the intro and outro blur it). */
const TOUR_PATH: Record<string, string> = { marketing: "/app/marketing", settings: "/app/settings" }

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** KIARA WhatsApp screens: they bring their own full-height shell; the conversations follow the demo store. */
function WhatsAppScene({ name }: { name: string }) {
  const conversations = useSyncExternalStore(demoInbox.subscribe, demoInbox.get, demoInbox.get)
  if (name === "flows") return <AttendanceHome />
  if (name === "editor") return <FlowEditor flowId="demo-flow-clinic" />
  // Before connecting: no conversations yet, and the way to the official Meta API.
  if (name === "connect") return <WhatsAppInbox conversations={[]} />
  return <WhatsAppInbox conversations={conversations} canSend official />
}

function Scene({ name }: { name: string }) {
  if (name === "marketing") return <MarketingWorkspace view="posts" />
  if (name === "settings") return <div className="mx-auto w-full max-w-7xl space-y-5">
    <header><h1 className="text-3xl font-medium tracking-tight">Configurações</h1><p className="mt-1 text-sm text-muted-foreground">Sua conta, sua operação e as integrações da Kiara.</p></header>
    <SettingsForm hasWhatsApp />
  </div>
  if (name === "hunter") return <HunterClient />
  if (name === "fila") return <div className="mx-auto w-full max-w-6xl space-y-6">
    <header><h1 className="text-3xl font-medium tracking-tight">Fila de hoje</h1><p className="mt-1 text-sm text-muted-foreground">Um lead por vez: a Kiara escreve, você revisa e envia pelo seu WhatsApp com um toque.</p></header>
    <TodayQueue entries={demoEntries} />
  </div>
  if (name === "contatos") return <div className="space-y-4"><PageHeader compact mobileMinimal title="Contatos" description="Acompanhe cada lead até o fechamento." />
    <InboxHub entries={demoEntries} prospectError="" initialView="contacts" initialContactId="" /></div>
  if (name === "rotinas") return <div className="mx-auto w-full max-w-5xl space-y-6">
    <header><h1 className="text-3xl font-medium tracking-tight">Rotinas</h1><p className="mt-1 text-sm text-muted-foreground">A Kiara prepara, você só aperta enviar.</p></header>
    <Routines entries={demoEntries} hasWhatsApp preview={{ flows: [], ready: [] }} />
  </div>
  return <LeadsDashboard pipeline={{ entries: demoEntries, available: true }} />
}

/** The element a step points at: the first visible match (optionally inside `within`, optionally by its text). */
function findTarget(step: Step): HTMLElement | null {
  if (!step.target) return null
  const root: ParentNode = step.within ? document.querySelector(step.within) ?? document : document
  const candidates = [...root.querySelectorAll<HTMLElement>(step.target)]
  const text = step.text?.toLowerCase()
  const visible = candidates.filter((element) => {
    if (element.closest("[data-tour-ui]")) return false
    if (text && !element.textContent?.toLowerCase().includes(text)) return false
    const rect = element.getBoundingClientRect()
    return rect.width > 0 && rect.height > 0
  })
  // A button labelled exactly with the text wins over one that only mentions it ("Proposta" vs "Retornar com proposta").
  return (text ? visible.find((element) => element.textContent?.trim().toLowerCase() === text) : null) ?? visible[0] ?? null
}

async function waitFor<T>(probe: () => T | null, ms: number, alive: () => boolean): Promise<T | null> {
  const until = Date.now() + ms
  while (Date.now() < until && alive()) {
    const found = probe()
    if (found) return found
    await wait(120)
  }
  return null
}

/** Types into a React-controlled field the way a person would. */
async function typeInto(element: HTMLElement, value: string, alive: () => boolean) {
  const input = element as HTMLInputElement | HTMLTextAreaElement
  const proto = input instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set
  input.focus({ preventScroll: true })
  for (let index = 1; index <= value.length && alive(); index += 1) {
    setter?.call(input, value.slice(0, index))
    input.dispatchEvent(new Event("input", { bubbles: true }))
    await wait(55 + Math.random() * 45)
  }
}

const rectOf = (element: HTMLElement): Rect => { const box = element.getBoundingClientRect(); return { x: box.left, y: box.top, w: box.width, h: box.height } }

/**
 * KIARA live tour: the real screens, with demonstration data, while Kiara flies over them, points, clicks, types
 * and explains with her own voice. Nothing touches the person's account (see demo-api).
 */
export function LiveTour({ tourId, firstName }: { tourId: string; firstName: string }) {
  const tour = TOURS[tourId] ?? TOURS.leads
  const router = useRouter()
  const gates = useMemo(() => new DemoGates(), [])
  const soundRef = useRef<TourSound | null>(null)
  const sound = useCallback(() => (soundRef.current ??= new TourSound()), [])
  const [installed, setInstalled] = useState(false)
  const [phase, setPhase] = useState<"ready" | "playing" | "paused" | "done">("ready")
  const [index, setIndex] = useState(0)
  const [scene, setScene] = useState("intro")
  const [voice, setVoice] = useState<Voice>({})
  const [muted, setMuted] = useState(false)
  const [captions, setCaptions] = useState(true)
  const [spot, setSpot] = useState<Rect | null>(null)
  const [pointer, setPointer] = useState<{ x: number; y: number; visible: boolean }>({ x: 0, y: 0, visible: false })
  const [kiara, setKiara] = useState<{ x: number; y: number; size: number }>({ x: 0, y: 0, size: 240 })
  const [mood, setMood] = useState<KiaraMood>("idle")
  const [spoken, setSpoken] = useState(0)
  const [flash, setFlash] = useState(0)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const kiaraRef = useRef<HTMLDivElement>(null)
  const pointerRef = useRef<HTMLDivElement>(null)
  const runRef = useRef(0)
  const pausedRef = useRef(false)
  // The tap that starts the tour unlocks the voice player; the first line waits for it, or the unlock's
  // pause() would land on that line and the tour would sit silent until pause and play.
  const unlockRef = useRef<Promise<void>>(Promise.resolve())
  const targetRef = useRef<HTMLElement | null>(null)
  const step = tour.steps[index]
  const cinema = CINEMA.has(scene)

  // Demonstration API first, then the screens (their first requests already go to the demo).
  useEffect(() => {
    const undo = installDemoApi(gates, tour.id)
    // eslint-disable-next-line react-hooks/set-state-in-effect -- mount the screens only after the demo answers their requests
    setInstalled(true)
    fetch(`/tour/${tour.id}/voice.json`).then((response) => response.json()).then(setVoice).catch(() => setVoice({}))
    return undo
  }, [gates, tour.id])

  // Links inside the demo never navigate: the tour decides where to go.
  useEffect(() => {
    const block = (event: MouseEvent) => {
      const link = (event.target as HTMLElement | null)?.closest?.("a[href]")
      if (link && !link.closest("[data-tour-ui]")) event.preventDefault()
    }
    document.addEventListener("click", block, true)
    return () => document.removeEventListener("click", block, true)
  }, [])

  // Kiara rests in the middle for the opening and the end, then flies to a corner near what she shows.
  const place = useCallback((rect: Rect | null, big = false) => {
    const width = window.innerWidth, height = window.innerHeight
    const mobile = width < 768
    if (big) { const size = Math.min(mobile ? 200 : 300, width * 0.6); setKiara({ x: width / 2 - size / 2, y: height * (mobile ? 0.2 : 0.24) - size / 2 + (mobile ? 40 : 60), size }); return }
    const size = mobile ? 76 : 118
    if (!rect || mobile) { setKiara({ x: width - size - (mobile ? 14 : 36), y: mobile ? 84 : 96, size }); return }
    // Try the spots around the element and keep the one that covers the least of the screen's text and controls.
    const gap = 22, top = 80, bottom = height - size - 200
    const clampY = (y: number) => Math.min(bottom, Math.max(top, y))
    const clampX = (x: number) => Math.min(width - size - 16, Math.max(16, x))
    const middleY = clampY(rect.y + rect.h / 2 - size / 2)
    const candidates = [
      { x: rect.x + rect.w + gap, y: middleY },
      { x: clampX(rect.x + rect.w - size * 0.8), y: rect.y + rect.h + gap },
      { x: clampX(rect.x + rect.w - size * 0.8), y: rect.y - size - gap },
      { x: rect.x - size - gap, y: middleY },
      { x: clampX(rect.x + rect.w / 2 - size / 2), y: rect.y + rect.h + gap },
    ].filter((spot) => spot.x >= 12 && spot.x + size <= width - 12 && spot.y >= top - 10 && spot.y <= bottom + 10)
    const stage = document.querySelector(".kt-stage")
    const range = document.createRange()
    // Text blocks count only where their letters are (a paragraph's box spans the whole card, its words do not).
    const onText = (element: Element, px: number, py: number) => {
      range.selectNodeContents(element)
      return Array.from(range.getClientRects()).some((box) => px >= box.left && px <= box.right && py >= box.top && py <= box.bottom)
    }
    const busy = (spot: { x: number; y: number }) => {
      if (!stage) return 0
      let hits = 0
      for (const fx of [0.2, 0.5, 0.8]) for (const fy of [0.2, 0.5, 0.8]) {
        const px = spot.x + size * fx, py = spot.y + size * fy
        const found = document.elementsFromPoint(px, py).find((element) => stage.contains(element) && (
          element.matches("input, textarea, select, button, a, svg, canvas, img, [role=button]")
          || (element.matches("h1, h2, h3, h4, p, li, label, span, td, dd, dt") && onText(element, px, py))))
        if (found) hits += 1
      }
      return hits
    }
    const best = candidates.map((spot, order) => ({ spot, score: busy(spot) * 10 + order })).sort((a, b) => a.score - b.score)[0]
    if (best) { setKiara({ ...best.spot, size }); return }
    setKiara({ x: width - size - 36, y: 96, size })
  }, [])

  // Keep the spotlight glued to its element (layout moves while the screens load).
  useEffect(() => {
    let raf = 0
    const follow = () => {
      const element = targetRef.current
      if (element?.isConnected) {
        const next = rectOf(element)
        setSpot((current) => current && Math.abs(current.x - next.x) + Math.abs(current.y - next.y) + Math.abs(current.w - next.w) + Math.abs(current.h - next.h) > 1 ? next : current)
      }
      raf = requestAnimationFrame(follow)
    }
    raf = requestAnimationFrame(follow)
    return () => cancelAnimationFrame(raf)
  }, [])

  // The voice level drives Kiara's particles (and her mouth of light).
  useEffect(() => {
    const audio = new Audio()
    audio.preload = "auto"
    audioRef.current = audio
    let analyser: AnalyserNode | null = null
    let raf = 0
    const data = new Uint8Array(256)
    const connect = () => {
      const context = sound().audio
      if (!context || analyser) return
      try {
        const source = context.createMediaElementSource(audio)
        analyser = context.createAnalyser(); analyser.fftSize = 512
        source.connect(analyser); analyser.connect(context.destination)
      } catch { /* level stays simulated */ }
    }
    const meter = () => {
      connect()
      if (analyser && kiaraRef.current) {
        analyser.getByteTimeDomainData(data)
        let sum = 0
        for (const value of data) sum += ((value - 128) / 128) ** 2
        kiaraRef.current.style.setProperty("--level", Math.min(1, Math.sqrt(sum / data.length) * 4.2).toFixed(3))
      }
      setSpoken(audio.currentTime)
      raf = requestAnimationFrame(meter)
    }
    raf = requestAnimationFrame(meter)
    return () => { cancelAnimationFrame(raf); audio.pause(); audioRef.current = null }
  }, [sound])

  const mutedRef = useRef(muted)
  useEffect(() => { mutedRef.current = muted; if (audioRef.current) audioRef.current.muted = muted; sound().muted = muted }, [muted, sound])

  /** Plays one line of Kiara's voice; resolves when it ends (or after its length when muted or unavailable). */
  const say = useCallback(async (id: string, alive: () => boolean) => {
    const line = voice[id]
    const audio = audioRef.current
    if (!line || !audio) return
    await unlockRef.current
    if (!alive()) return
    audio.muted = mutedRef.current
    audio.src = line.src
    audio.currentTime = 0
    setMood("speaking")
    const ended = new Promise<void>((resolve) => {
      const done = () => { audio.removeEventListener("ended", done); resolve() }
      audio.addEventListener("ended", done)
      setTimeout(done, (line.duration + 6) * 1000)
    })
    await audio.play().catch(() => wait(line.duration * 1000))
    await Promise.race([ended, (async () => { while (alive()) await wait(150) })()])
    setMood("idle")
  }, [voice])

  // Pause-aware sleep for the sequence.
  const hold = useCallback(async (ms: number, alive: () => boolean) => {
    const until = Date.now() + ms
    while (alive() && (Date.now() < until || pausedRef.current)) await wait(60)
  }, [])

  const click = useCallback((element: HTMLElement) => {
    sound().tick()
    burst(pointerRef.current, "#b794ff", 16)
    setMood("acting")
    // Tabs switch on the mouse press, not on the click.
    if (element.getAttribute("role") === "tab") element.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }))
    element.click()
  }, [sound])

  // The sequence: one step at a time; changing `index` (next, back) cancels the step in progress.
  useEffect(() => {
    if (phase !== "playing" || !installed) return
    const run = ++runRef.current
    const alive = () => runRef.current === run
    const current = tour.steps[index]
    let typing: Promise<void> | null = null
    void (async () => {
      if (current.close) document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }))
      if (current.scene !== scene) {
        setScene(current.scene); setFlash((value) => value + 1); sound().chime()
        window.scrollTo({ top: 0 })
        await wait(650)
      }
      if (!alive()) return
      if (CINEMA.has(current.scene)) {
        targetRef.current = null; setSpot(null); setPointer((value) => ({ ...value, visible: false })); place(null, true)
      } else {
        setMood("thinking")
        if (current.tab) {
          const tab = [...document.querySelectorAll<HTMLElement>("[role=tab]")].find((item) => !item.closest("[data-tour-ui]")
            && item.textContent?.trim().toLowerCase() === current.tab!.toLowerCase())
          if (tab && tab.getAttribute("aria-selected") !== "true") { click(tab); await hold(450, alive); if (!alive()) return }
        }
        const element = await waitFor(() => findTarget(current), current.target ? 6_000 : 0, alive)
        if (!alive()) return
        if (element) {
          const box = element.getBoundingClientRect()
          if (box.top < 70 || box.bottom > window.innerHeight - 190) { element.scrollIntoView({ behavior: "smooth", block: "center" }); await wait(550) }
          targetRef.current = element
          const rect = rectOf(element)
          setSpot(rect); place(rect)
          setPointer({ x: rect.x + Math.min(rect.w / 2, 140), y: rect.y + rect.h / 2, visible: current.action === "click" || current.action === "type" })
        } else { targetRef.current = null; setSpot(null); place(null); setPointer((value) => ({ ...value, visible: false })) }
        sound().whoosh(0.8)
        await hold(700, alive)
        if (!alive()) return
        if (element && current.action === "type" && current.value) typing = typeInto(element, current.value, alive)
        if (current.action === "release" && current.gate) gates.release(current.gate)
        if (element && current.action === "click" && current.at === "start") click(element)
        // The click opens a window (e.g. the proposal): the spotlight moves onto it.
        if (current.wait) {
          const opened = await waitFor(() => document.querySelector<HTMLElement>(current.wait!), 8_000, alive)
          const panel = opened?.closest<HTMLElement>("[role=dialog]") ?? opened
          if (panel && alive()) {
            await wait(300)
            targetRef.current = panel
            const rect = rectOf(panel)
            setSpot(rect); place(rect); setPointer((value) => ({ ...value, visible: false })); sound().whoosh(0.6)
          }
        }
      }
      await say(current.id, alive)
      // The next step may press a button that only works once the text is complete.
      if (typing) await typing
      await hold(current.say ? 0 : 600, alive)
      if (!alive()) return
      const element = targetRef.current
      if (element && current.action === "click" && current.at !== "start") { click(element); await hold(350, alive) }
      if (current.go) { setScene(current.go); setFlash((value) => value + 1); sound().chime(); window.scrollTo({ top: 0 }) }
      await hold(current.go ? 900 : 450, alive)
      if (!alive()) return
      if (index + 1 < tour.steps.length) setIndex(index + 1)
      else { setPhase("done"); try { localStorage.setItem(`kiara-tour:${tour.id}:done`, "1") } catch { /* optional */ } }
    })()
  }, [phase, index, installed]) // eslint-disable-line react-hooks/exhaustive-deps

  const start = () => {
    const context = sound().unlock()
    void context
    // Unlock the voice player inside the tap (phones block sound that starts later).
    const audio = audioRef.current
    if (audio) {
      audio.muted = true
      const before = audio.src
      // Only the unlock itself is paused: never a line that started in the meantime.
      const unlocked = audio.play().catch(() => undefined).finally(() => { if (audio.src === before) { audio.pause(); audio.muted = mutedRef.current } })
      unlockRef.current = Promise.race([unlocked, wait(1500)]).then(() => undefined)
    }
    gates.reset(); resetDemo(tour.id); setIndex(0); setScene("intro"); place(null, true); setPhase("playing")
  }
  const togglePause = useCallback(() => {
    if (phase === "playing") { pausedRef.current = true; audioRef.current?.pause(); setPhase("paused") }
    else if (phase === "paused") { pausedRef.current = false; void audioRef.current?.play().catch(() => undefined); setPhase("playing") }
  }, [phase])
  const jump = useCallback((to: number) => {
    const next = Math.max(0, Math.min(tour.steps.length - 1, to))
    audioRef.current?.pause()
    pausedRef.current = false
    runRef.current += 1
    if (tour.steps[next].scene !== "hunter") gates.reset()
    setIndex(next); setPhase("playing")
  }, [gates, tour.steps])
  const exit = useCallback(() => { audioRef.current?.pause(); router.push(tour.module) }, [router, tour.module])

  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if (phase === "ready" || phase === "done") return
      if (event.key === " ") { event.preventDefault(); togglePause() }
      else if (event.key === "ArrowRight") jump(index + 1)
      else if (event.key === "ArrowLeft") jump(index - 1)
      else if (event.key === "Escape" && event.isTrusted) exit()
    }
    window.addEventListener("keydown", keys)
    return () => window.removeEventListener("keydown", keys)
  }, [phase, index, togglePause, jump, exit])

  useEffect(() => {
    // Opening position, and again whenever the window changes size.
    const again = () => { if (phase === "ready" || CINEMA.has(scene)) place(null, true) }
    const first = requestAnimationFrame(again)
    window.addEventListener("resize", again)
    return () => { cancelAnimationFrame(first); window.removeEventListener("resize", again) }
  }, [phase, scene, place])

  const line = voice[step?.id ?? ""]
  const words = (step?.say ?? "").split(/\s+/).filter(Boolean)
  const lit = line ? (() => {
    const done = line.words.filter((word) => word.s <= spoken).length
    return Math.round(done / Math.max(1, line.words.length) * words.length)
  })() : 0
  const chapters = [...new Set(tour.steps.map((item) => item.chapter))]

  return <ShellPathProvider value={TOUR_PATH[tour.id] ?? SCENE_PATH[scene] ?? "/app/leads"}>
    <div className={`kt-root ${cinema || phase === "ready" ? "kt-cinema" : ""}`}>
      <div className="kt-stage" aria-hidden="true">
        {installed ? tour.id === "whatsapp" ? <div key={scene} className="kt-scene"><WhatsAppScene name={scene} /></div>
          : <AppShell previewModule={tour.module}><div key={scene} className="kt-scene pb-56"><Scene name={TOUR_PATH[tour.id] ? tour.id : scene} /></div></AppShell> : null}
      </div>

      {/* Everything below belongs to the tour itself. */}
      <div data-tour-ui className="kt-ui">
        <div className="kt-shield" onClick={() => (phase === "playing" || phase === "paused") && togglePause()} />
        <div className="kt-veil" />
        <div key={flash} className="kt-flash" />
        {spot && !cinema ? <div className="kt-spot" style={{ left: spot.x - 10, top: spot.y - 10, width: spot.w + 20, height: spot.h + 20 } as CSSProperties}>
          <span className="kt-corner kt-tl" /><span className="kt-corner kt-tr" /><span className="kt-corner kt-bl" /><span className="kt-corner kt-br" /><span className="kt-scan" />
        </div> : null}
        {pointer.visible && !cinema ? <svg className="kt-beam" aria-hidden="true"><defs><linearGradient id="kt-beam" x1="0" x2="1"><stop offset="0" stopColor="#b794ff" stopOpacity=".9" /><stop offset="1" stopColor="#7cf3ff" stopOpacity=".15" /></linearGradient></defs>
          <line x1={kiara.x + kiara.size / 2} y1={kiara.y + kiara.size / 2} x2={pointer.x} y2={pointer.y} stroke="url(#kt-beam)" strokeWidth="2" strokeDasharray="6 8" /></svg> : null}
        <div ref={pointerRef} className={`kt-pointer ${pointer.visible && !cinema ? "kt-on" : ""}`} style={{ transform: `translate(${pointer.x}px, ${pointer.y}px)` }}><span /></div>

        <div ref={kiaraRef} data-kiara-voice className={`kt-kiara ${cinema || phase === "ready" ? "kt-big" : ""}`}
          style={{ transform: `translate(${kiara.x}px, ${kiara.y}px)`, width: kiara.size, height: kiara.size } as CSSProperties}>
          <span className="kt-halo" />
          <KiaraParticles mood={phase === "ready" ? "idle" : mood} density={kiara.size > 160 ? 1 : 0.7} />
        </div>

        {phase === "ready" ? <section className="kt-opening" aria-labelledby="kt-title">
          <p className="kt-eyebrow">Ao vivo · 2 minutos · com voz</p>
          <h1 id="kt-title">{tour.opening ? (firstName ? `${firstName}, ${tour.opening.headline}` : tour.opening.headline.replace(/^./, (letter) => letter.toUpperCase())) : firstName ? `${firstName}, conheça a Kiara` : "Conheça a Kiara"}</h1>
          <p className="kt-sub">{tour.opening?.sub ?? "Eu mesma vou te mostrar, nas telas de verdade, como encontro clientes e cuido de cada um até o fechamento."}</p>
          <div className="kt-actions">
            <button type="button" className="kt-primary" onClick={start}><Play className="size-5" aria-hidden="true" />Começar</button>
            <button type="button" className="kt-ghost" onClick={() => { setMuted(true); start() }}><VolumeX className="size-4" aria-hidden="true" />Sem som</button>
          </div>
          <Link href={tour.module} className="kt-skip">Agora não</Link>
        </section> : null}

        {phase === "done" ? <section className="kt-opening kt-end" aria-labelledby="kt-end">
          <p className="kt-eyebrow">Pronto para começar</p>
          <h1 id="kt-end">Agora é a sua vez</h1>
          <div className="kt-actions">
            <button type="button" className="kt-primary" onClick={() => router.push(tour.finish.href)}>{tour.finish.label}<ArrowRight className="size-5" aria-hidden="true" /></button>
            <button type="button" className="kt-ghost" onClick={start}><RotateCcw className="size-4" aria-hidden="true" />Ver de novo</button>
          </div>
          <Link href={tour.module} className="kt-skip">Ir para a Kiara</Link>
        </section> : null}

        {phase === "playing" || phase === "paused" ? <div className="kt-dock">
          {captions && step?.say ? <p key={step.id} className="kt-caption" aria-live="polite">
            <span className="kt-chapter">{step.chapter}</span>
            {words.map((word, at) => <span key={at} className={at < lit ? "kt-w kt-lit" : "kt-w"}>{word} </span>)}
          </p> : null}
          <div className="kt-controls">
            <div className="kt-progress" aria-hidden="true">{chapters.map((chapter) => {
              const steps = tour.steps.filter((item) => item.chapter === chapter)
              const first = tour.steps.indexOf(steps[0]), last = tour.steps.indexOf(steps[steps.length - 1])
              const fill = index > last ? 1 : index < first ? 0 : (index - first + 0.5) / steps.length
              return <span key={chapter} title={chapter} onClick={() => jump(first)}><i style={{ width: `${fill * 100}%` }} /></span>
            })}</div>
            <Control label="Voltar" onClick={() => jump(index - 1)}><SkipBack /></Control>
            <Control label={phase === "paused" ? "Continuar" : "Pausar"} onClick={togglePause} big>{phase === "paused" ? <Play /> : <Pause />}</Control>
            <Control label="Avançar" onClick={() => jump(index + 1)}><SkipForward /></Control>
            <Control label={muted ? "Ligar o som" : "Tirar o som"} onClick={() => setMuted((value) => !value)}>{muted ? <VolumeX /> : <Volume2 />}</Control>
            <Control label={captions ? "Esconder legenda" : "Mostrar legenda"} onClick={() => setCaptions((value) => !value)} active={captions}><Subtitles /></Control>
            <Control label="Sair do tour" onClick={exit}><X /></Control>
          </div>
        </div> : null}
        {phase === "paused" ? <div className="kt-paused" onClick={togglePause}><Play className="size-8" aria-hidden="true" /><span>Pausado</span></div> : null}
      </div>
    </div>
  </ShellPathProvider>
}

function Control({ label, onClick, children, big = false, active = false }: { label: string; onClick: () => void; children: ReactNode; big?: boolean; active?: boolean }) {
  return <button type="button" aria-label={label} title={label} onClick={onClick} className={`kt-control ${big ? "kt-control-big" : ""} ${active ? "kt-active" : ""}`}>{children}</button>
}
