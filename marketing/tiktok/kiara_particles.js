// Kiara as a sphere of particles (same look as the site's KiaraParticles), drawn as a pure function of time so every
// video frame is reproducible. Exposes window.drawKiara(canvas, t, level, look, happy).
(function () {
  const PALETTE = [[38, 8, 111], [75, 18, 207], [113, 54, 233], [159, 108, 255], [215, 184, 255], [244, 232, 255]]
  const BUCKETS = 14, GOLDEN = Math.PI * (3 - Math.sqrt(5)), COUNT = 3400
  const shade = (t, a) => { const x = Math.min(.999, Math.max(0, t)) * (PALETTE.length - 1), i = Math.floor(x), f = x - i, p = PALETTE[i], q = PALETTE[i + 1]; return `rgba(${Math.round(p[0] + (q[0] - p[0]) * f)},${Math.round(p[1] + (q[1] - p[1]) * f)},${Math.round(p[2] + (q[2] - p[2]) * f)},${a})` }
  const COLORS = Array.from({ length: BUCKETS }, (_, i) => shade(.25 + i / (BUCKETS - 1) * .75, .75 + .25 * (i / (BUCKETS - 1))))
  const DIM = Array.from({ length: BUCKETS }, (_, i) => shade(.2 + i / (BUCKETS - 1) * .5, .3 + .2 * (i / (BUCKETS - 1))))
  const base = new Float32Array(COUNT * 3), seed = new Float32Array(COUNT)
  let s = 7; const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647
  for (let i = 0; i < COUNT; i++) { const y = 1 - (i / (COUNT - 1)) * 2, r = Math.sqrt(1 - y * y), th = i * GOLDEN; base[i * 3] = Math.cos(th) * r; base[i * 3 + 1] = y; base[i * 3 + 2] = Math.sin(th) * r; seed[i] = rnd() }

  window.drawKiara = function (canvas, t, level, look, happy) {
    const ctx = canvas.getContext("2d"), W = canvas.width, C = W / 2
    const R = W * .36 * (1 + Math.sin(t * .72) * .012 + level * .07)
    const dot = Math.max(1.4, W / 190)
    ctx.clearRect(0, 0, W, W)
    const halo = ctx.createRadialGradient(C, C, R * .2, C, C, R * 1.38)
    halo.addColorStop(0, `rgba(190,150,255,${.45 + level * .4})`); halo.addColorStop(.62, "rgba(120,60,235,.22)"); halo.addColorStop(1, "rgba(80,30,180,0)")
    ctx.fillStyle = halo; ctx.fillRect(0, 0, W, W)
    const inner = ctx.createRadialGradient(C - R * .1, C - R * .05, R * .05, C, C, R)
    inner.addColorStop(0, `rgba(226,200,255,${.5 + level * .3})`); inner.addColorStop(.55, "rgba(150,95,245,.32)"); inner.addColorStop(1, "rgba(90,35,200,.12)")
    ctx.fillStyle = inner; ctx.beginPath(); ctx.arc(C, C, R * .98, 0, Math.PI * 2); ctx.fill()
    const angle = t * (.32 + level * .25), cy = Math.cos(angle), sy = Math.sin(angle), tilt = -.22 + look[1] * .12, cx = Math.cos(tilt), sx = Math.sin(tilt)
    const front = Array.from({ length: BUCKETS }, () => []), back = Array.from({ length: BUCKETS }, () => [])
    const wave = .015 + level * .07
    // A ripple every 4.5 s and a scan line every 7 s, both at fixed times so frames are deterministic.
    const rippleAge = t % 4.5, scanAge = (t + 2) % 7
    for (let i = 0; i < COUNT; i++) {
      let x = base[i * 3], y = base[i * 3 + 1], z = base[i * 3 + 2]
      let r = 1 + wave * Math.sin(y * 9 + t * 6 + Math.cos(Math.atan2(z, x) * 3) * 1.5) * Math.sqrt(1 - y * y) * .5
      const px = x * cy - z * sy; let pz = x * sy + z * cy
      const py = y * cx - pz * sx; pz = y * sx + pz * cx
      x = px * r; y = py * r; z = pz * r
      let bright = 0
      const near = x * .3 + y * .2 + z * .93, fr = 1 - rippleAge * 1.1, d = Math.abs(near - fr)
      if (d < .12 && rippleAge < 2.2) { const k = (1 - d / .12) * (1 - rippleAge / 2.2); x *= 1 + k * .07; y *= 1 + k * .07; z *= 1 + k * .07; bright += k * .5 }
      if (scanAge < 2.2) { const line = 1.2 - scanAge * 1.1, e = Math.abs(y - line); if (e < .06) bright += (1 - e / .06) * .7 }
      if (seed[i] > .985) bright += Math.max(0, Math.sin(t * 2 + seed[i] * 90)) * .6
      const light = Math.max(0, -x * .45 + y * .55 + z * .7)
      const tone = Math.min(1, .12 + light * .9 + bright + level * .15)
      const persp = 1 + z * .12
      ;(z > -.05 ? front : back)[Math.min(BUCKETS - 1, Math.floor(tone * BUCKETS))].push(C + x * R * persp, C - y * R * persp)
    }
    for (let b = 0; b < BUCKETS; b++) { const l = back[b]; if (!l.length) continue; ctx.fillStyle = DIM[b]; const q = dot * .8; for (let k = 0; k < l.length; k += 2) ctx.fillRect(l[k] - q / 2, l[k + 1] - q / 2, q, q) }
    ctx.globalCompositeOperation = "lighter"
    for (let b = 0; b < BUCKETS; b++) { const l = front[b]; if (!l.length) continue; ctx.fillStyle = COLORS[b]; const q = dot * (1 + b / BUCKETS * .5); for (let k = 0; k < l.length; k += 2) ctx.fillRect(l[k] - q / 2, l[k + 1] - q / 2, q, q) }
    ctx.globalCompositeOperation = "source-over"
    // Eyes: glowing LEDs that blink, squint while speaking and become arcs when happy.
    const cyc = t % 3.7, blink = cyc > 3.58 ? Math.max(.08, Math.abs((cyc - 3.64) / .06)) : 1
    const ex = look[0] * R * .16, ey = look[1] * R * .12 + R * .04
    for (const side of [-1, 1]) {
      const x = C + side * R * .2 + ex, y = C + ey, w = R * .085, h = R * .15 * blink * (level > .08 ? .85 : 1)
      const glow = ctx.createRadialGradient(x, y, 0, x, y, R * .3)
      glow.addColorStop(0, `rgba(255,245,255,${.55 + level * .3})`); glow.addColorStop(.35, "rgba(214,170,255,.28)"); glow.addColorStop(1, "rgba(160,100,255,0)")
      ctx.fillStyle = glow; ctx.fillRect(x - R * .3, y - R * .3, R * .6, R * .6)
      ctx.fillStyle = "#fff8ff"
      if (happy) { ctx.strokeStyle = "#fff8ff"; ctx.lineWidth = R * .05; ctx.lineCap = "round"; ctx.beginPath(); ctx.arc(x, y + R * .04, w * 1.1, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke() }
      else { ctx.beginPath(); ctx.ellipse(x, y, w, Math.max(1, h), 0, 0, Math.PI * 2); ctx.fill() }
    }
  }
})()
