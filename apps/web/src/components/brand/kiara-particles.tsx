"use client"

import { useEffect, useRef } from "react"

/** What Kiara is doing; each state has its own motion. */
export type KiaraMood = "idle" | "listening" | "thinking" | "searching" | "speaking" | "acting" | "error"

// Brand palette, dark to light: the same colors as the old glossy orb.
const PALETTE = [[38, 8, 111], [75, 18, 207], [113, 54, 233], [159, 108, 255], [215, 184, 255], [244, 232, 255]]
const BUCKETS = 14
const GOLDEN = Math.PI * (3 - Math.sqrt(5))

function shade(t: number, alpha: number) {
  const x = Math.min(.999, Math.max(0, t)) * (PALETTE.length - 1), i = Math.floor(x), f = x - i, a = PALETTE[i], b = PALETTE[i + 1]
  return `rgba(${Math.round(a[0] + (b[0] - a[0]) * f)},${Math.round(a[1] + (b[1] - a[1]) * f)},${Math.round(a[2] + (b[2] - a[2]) * f)},${alpha})`
}
const COLORS = Array.from({ length: BUCKETS }, (_, i) => shade(.25 + i / (BUCKETS - 1) * .75, .75 + .25 * (i / (BUCKETS - 1))))
const DIM = Array.from({ length: BUCKETS }, (_, i) => shade(.2 + i / (BUCKETS - 1) * .5, .3 + .2 * (i / (BUCKETS - 1))))

type Event = { kind: "ripple" | "scatter" | "scan" | "glance"; start: number; x: number; y: number; z: number }

/**
 * Kiara as a living sphere of particles, drawn on a 2D canvas with no library.
 * Idle she breathes, blinks, follows the pointer and now and then shows a small variation (a ripple, particles that
 * scatter and return, a scan). Listening and speaking deform the surface with the voice level; searching sweeps
 * scan lines and swirls; acting sends sparks in orbit. The voice level comes from the `--level` CSS variable on the
 * nearest `[data-kiara-voice]` ancestor (the voice stage writes it every frame), or is simulated.
 */
export function KiaraParticles({ mood = "idle", className, eyes = true, density = 1 }: { mood?: KiaraMood; className?: string; eyes?: boolean; density?: number }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const moodRef = useRef<KiaraMood>(mood)
  const redrawRef = useRef<() => void>(() => {})
  useEffect(() => { moodRef.current = mood; redrawRef.current() }, [mood])

  useEffect(() => {
    const canvas = canvasRef.current, ctx = canvas?.getContext("2d")
    if (!canvas || !ctx) return
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)")
    const stage = canvas.closest<HTMLElement>("[data-kiara-voice]")
    let width = 0, count = 0, frame = 0, visible = true
    let base = new Float32Array(0), seed = new Float32Array(0)
    const look = { x: 0, y: 0, tx: 0, ty: 0 }
    const events: Event[] = []
    let nextEvent = performance.now() + 2500 + Math.random() * 3000, blinkAt = performance.now() + 1800, level = 0, energy = 0, swirl = 0
    let last = performance.now(), angle = Math.random() * 6

    function layout() {
      const size = canvas!.clientWidth
      if (!size) return false
      const dpr = Math.min(2, window.devicePixelRatio || 1), px = Math.round(size * dpr)
      if (canvas!.width !== px) { canvas!.width = px; canvas!.height = px }
      width = px
      const wanted = Math.round(Math.min(5200, Math.max(320, size * 15)) * density)
      if (wanted !== count) {
        count = wanted; base = new Float32Array(count * 3); seed = new Float32Array(count)
        for (let i = 0; i < count; i++) {
          const y = 1 - (i / (count - 1)) * 2, r = Math.sqrt(1 - y * y), th = i * GOLDEN
          base[i * 3] = Math.cos(th) * r; base[i * 3 + 1] = y; base[i * 3 + 2] = Math.sin(th) * r; seed[i] = Math.random()
        }
      }
      return true
    }

    function pointer(event: PointerEvent) {
      if (event.pointerType === "touch") return
      const box = canvas!.getBoundingClientRect(), dx = event.clientX - (box.left + box.width / 2), dy = event.clientY - (box.top + box.height / 2)
      const d = Math.max(1, Math.hypot(dx, dy)), k = Math.min(1, d / Math.max(140, box.width * 1.6))
      look.tx = dx / d * k; look.ty = dy / d * k
    }

    function draw(now: number) {
      frame = 0
      if (!layout()) { schedule(); return }
      const dt = Math.min(.05, (now - last) / 1000); last = now
      const current = moodRef.current, still = reduced.matches
      const stageLevel = stage ? Number(stage.style.getPropertyValue("--level")) : NaN
      const simulated = current === "speaking" ? .35 + Math.sin(now / 130) * .18 + Math.sin(now / 47) * .08 : current === "listening" ? .12 + Math.sin(now / 380) * .06 : 0
      level += ((Number.isFinite(stageLevel) && stage ? stageLevel : simulated) - level) * .22
      const busy = current === "thinking" || current === "searching" || current === "acting"
      energy += ((busy ? 1 : current === "speaking" ? .6 : 0) - energy) * .05
      swirl += dt * (current === "searching" ? 2.4 : busy ? 1.4 : .35)
      angle += still ? 0 : dt * (.18 + energy * .5)

      if (!still && now > nextEvent) {
        const kinds: Event["kind"][] = current === "idle" ? ["ripple", "scatter", "scan", "glance"] : busy ? ["ripple", "scan"] : ["ripple"]
        const d = [Math.random() - .5, Math.random() - .5, .6 + Math.random() * .4], m = Math.hypot(d[0], d[1], d[2])
        events.push({ kind: kinds[Math.floor(Math.random() * kinds.length)], start: now, x: d[0] / m, y: d[1] / m, z: d[2] / m })
        nextEvent = now + (busy ? 1400 : 5200) + Math.random() * (busy ? 1200 : 4500)
      }
      while (events.length && now - events[0].start > 2600) events.shift()
      const glance = events.find((e) => e.kind === "glance")
      const searchLook = current === "searching" ? Math.sin(now / 520) * .8 : 0
      look.x += ((glance ? Math.sin((now - glance.start) / 400) * .9 : searchLook || look.tx) - look.x) * .08
      look.y += ((glance || searchLook ? -.1 : look.ty) - look.y) * .08

      const W = width, C = W / 2, R = W * (eyes ? .4 : .42) * (1 + Math.sin(now / 1400) * .012 * (still ? 0 : 1) + level * .06)
      const dot = Math.max(1.2, W / 200) * (W < 120 ? 1.15 : 1)
      ctx!.clearRect(0, 0, W, W)
      const halo = ctx!.createRadialGradient(C, C, R * .2, C, C, R * 1.3)
      halo.addColorStop(0, `rgba(190,150,255,${.42 + level * .35 + energy * .1})`); halo.addColorStop(.62, "rgba(120,60,235,.2)"); halo.addColorStop(1, "rgba(80,30,180,0)")
      ctx!.fillStyle = halo; ctx!.fillRect(0, 0, W, W)
      // Soft light inside the sphere, brightest near the eyes, like the reference render.
      const inner = ctx!.createRadialGradient(C - R * .1, C - R * .05, R * .05, C, C, R)
      inner.addColorStop(0, `rgba(226,200,255,${.5 + level * .3})`); inner.addColorStop(.55, "rgba(150,95,245,.32)"); inner.addColorStop(1, "rgba(90,35,200,.12)")
      ctx!.fillStyle = inner; ctx!.beginPath(); ctx!.arc(C, C, R * .98, 0, Math.PI * 2); ctx!.fill()

      const cy = Math.cos(angle), sy = Math.sin(angle), tilt = -.22 + look.y * .12, cx = Math.cos(tilt), sx = Math.sin(tilt)
      const front: number[][] = Array.from({ length: BUCKETS }, () => []), back: number[][] = Array.from({ length: BUCKETS }, () => [])
      const wave = current === "speaking" || current === "listening" ? .05 + level * .2 : 0
      const t = now / 1000
      for (let i = 0; i < count; i++) {
        let x = base[i * 3], y = base[i * 3 + 1], z = base[i * 3 + 2]
        // Surface shape in sphere space (moves with the rotation).
        let r = 1
        if (wave) r += wave * Math.sin(y * 9 + t * 6 + Math.cos(Math.atan2(z, x) * 3) * 1.5) * Math.sqrt(1 - y * y) * .5
        if (energy > .01) r += energy * .025 * Math.sin(t * 3 + seed[i] * 40)
        // Rotate around Y, then tilt around X.
        const px = x * cy - z * sy; let pz = x * sy + z * cy
        const py = y * cx - pz * sx; pz = y * sx + pz * cx
        x = px * r; y = py * r; z = pz * r
        let bright = 0
        for (const e of events) {
          const age = (now - e.start) / 1000, near = x * e.x + y * e.y + z * e.z
          if (e.kind === "ripple") { const front_ = 1 - age * 1.1, d = Math.abs(near - front_); if (d < .12) { const k = (1 - d / .12) * Math.max(0, 1 - age / 2.2); x *= 1 + k * .07; y *= 1 + k * .07; z *= 1 + k * .07; bright += k * .5 } }
          else if (e.kind === "scatter" && near > .55) { const k = Math.sin(Math.min(1, age / 2.2) * Math.PI) * (near - .55) * 2.2 * (.4 + seed[i]); x *= 1 + k * .6; y *= 1 + k * .6 + k * .1; z *= 1 + k * .6 }
          else if (e.kind === "scan") { const line = 1.2 - age * 1.1, d = Math.abs(y - line); if (d < .06) bright += (1 - d / .06) * .7 }
        }
        if (current === "searching" || current === "thinking") {
          const band = Math.sin(y * 14 - swirl * 3), d = Math.abs(y - Math.sin(swirl * .9) * .9)
          if (d < .08) bright += (1 - d / .08) * .8
          if (current === "searching" && band > .92) bright += .25
        }
        if (!still && seed[i] > .985) bright += Math.max(0, Math.sin(t * 2 + seed[i] * 90)) * .6
        // Light from the upper left, like the reference render.
        const light = Math.max(0, -x * .45 + y * .55 + z * .7)
        const tone = Math.min(1, .12 + light * .9 + bright + level * .15)
        const persp = 1 + z * .12, sxp = C + x * R * persp, syp = C - y * R * persp
        ;(z > -.05 ? front : back)[Math.min(BUCKETS - 1, Math.floor(tone * BUCKETS))].push(sxp, syp)
      }
      for (let b = 0; b < BUCKETS; b++) {
        const list = back[b]; if (!list.length) continue
        ctx!.fillStyle = DIM[b]; const s = dot * .8
        for (let k = 0; k < list.length; k += 2) ctx!.fillRect(list[k] - s / 2, list[k + 1] - s / 2, s, s)
      }
      ctx!.globalCompositeOperation = "lighter"
      for (let b = 0; b < BUCKETS; b++) {
        const list = front[b]; if (!list.length) continue
        ctx!.fillStyle = COLORS[b]; const s = dot * (1 + b / BUCKETS * .5)
        for (let k = 0; k < list.length; k += 2) ctx!.fillRect(list[k] - s / 2, list[k + 1] - s / 2, s, s)
      }

      ctx!.globalCompositeOperation = "source-over"

      // Acting: sparks in orbit with dotted trails.
      if (current === "acting" || current === "searching") {
        for (let o = 0; o < 3; o++) {
          const inc = [1.2, .5, -.7][o], rot = [.2, 1.3, -1][o], spd = [1.3, -1, .8][o] * (current === "acting" ? 1.6 : 1)
          for (let k = 0; k < 26; k++) {
            const a = t * spd - k * .07, ox = Math.cos(a) * 1.22, oz = Math.sin(a) * 1.22
            const y1 = oz * Math.sin(inc), z1 = oz * Math.cos(inc), x2 = ox * Math.cos(rot) - y1 * Math.sin(rot), y2 = ox * Math.sin(rot) + y1 * Math.cos(rot)
            if (z1 < -.2 && Math.hypot(x2, y2) < 1) continue
            const fade = 1 - k / 26, s = dot * (k ? 1.1 : 2.6)
            ctx!.fillStyle = `rgba(240,225,255,${fade * (k ? .55 : 1)})`
            ctx!.fillRect(C + x2 * R - s / 2, C - y2 * R - s / 2, s, s)
          }
        }
      }

      if (eyes) {
        if (now > blinkAt + 160) blinkAt = now + 2200 + Math.random() * 3800
        const blink = now > blinkAt ? Math.max(.08, Math.abs((now - blinkAt) / 80 - 1)) : 1
        const squint = current === "speaking" ? .85 : current === "listening" ? 1.12 : 1
        const ex = look.x * R * .16, ey = look.y * R * .12 + R * .04
        for (const side of [-1, 1]) {
          const x = C + side * R * .2 + ex, y = C + ey, w = R * .085, h = R * .15 * blink * squint
          const glow = ctx!.createRadialGradient(x, y, 0, x, y, R * .3)
          glow.addColorStop(0, `rgba(255,245,255,${.55 + level * .3})`); glow.addColorStop(.35, "rgba(214,170,255,.28)"); glow.addColorStop(1, "rgba(160,100,255,0)")
          ctx!.fillStyle = glow; ctx!.fillRect(x - R * .3, y - R * .3, R * .6, R * .6)
          ctx!.fillStyle = "#fff8ff"; ctx!.beginPath(); ctx!.ellipse(x, y, w, Math.max(1, h), 0, 0, Math.PI * 2); ctx!.fill()
        }
      }
      if (!still) schedule()
    }
    function schedule() { if (!frame && visible && !document.hidden) frame = requestAnimationFrame(draw) }

    const observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; if (visible) { last = performance.now(); schedule() } })
    observer.observe(canvas)
    const resize = new ResizeObserver(() => { if (!frame) frame = requestAnimationFrame(draw) })
    resize.observe(canvas)
    const wake = () => { last = performance.now(); schedule() }
    document.addEventListener("visibilitychange", wake)
    reduced.addEventListener("change", wake)
    window.addEventListener("pointermove", pointer, { passive: true })
    redrawRef.current = () => { if (!frame) frame = requestAnimationFrame(draw) }
    frame = requestAnimationFrame(draw)
    return () => {
      if (frame) cancelAnimationFrame(frame)
      observer.disconnect(); resize.disconnect()
      document.removeEventListener("visibilitychange", wake)
      reduced.removeEventListener("change", wake)
      window.removeEventListener("pointermove", pointer)
    }
  }, [eyes, density])

  return <canvas ref={canvasRef} className={className} aria-hidden="true" />
}
