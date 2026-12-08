/** Small interface sounds made on the fly (no files): a soft whoosh when Kiara flies, a tick on clicks, a chime on scenes. */
export class TourSound {
  private context: AudioContext | null = null
  private master: GainNode | null = null
  muted = false

  /** Must run inside the tap that starts the tour (browsers only allow sound after a gesture). */
  unlock(): AudioContext | null {
    if (typeof window === "undefined") return null
    if (!this.context) {
      const Context = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (!Context) return null
      this.context = new Context()
      this.master = this.context.createGain()
      this.master.gain.value = 0.22
      this.master.connect(this.context.destination)
    }
    void this.context.resume().catch(() => undefined)
    return this.context
  }

  get audio() { return this.context }

  private ready() { return !this.muted && this.context && this.master ? { context: this.context, master: this.master } : null }

  whoosh(strength = 1) {
    const ready = this.ready()
    if (!ready) return
    const { context, master } = ready
    const length = 0.55
    const buffer = context.createBuffer(1, Math.floor(context.sampleRate * length), context.sampleRate)
    const data = buffer.getChannelData(0)
    for (let index = 0; index < data.length; index += 1) data[index] = (Math.random() * 2 - 1) * Math.sin(Math.PI * index / data.length)
    const source = context.createBufferSource()
    source.buffer = buffer
    const filter = context.createBiquadFilter()
    filter.type = "bandpass"; filter.Q.value = 1.4
    filter.frequency.setValueAtTime(380, context.currentTime)
    filter.frequency.exponentialRampToValueAtTime(2600, context.currentTime + length * 0.7)
    const gain = context.createGain()
    gain.gain.value = 0.35 * strength
    source.connect(filter).connect(gain).connect(master)
    source.start()
  }

  tick() {
    const ready = this.ready()
    if (!ready) return
    const { context, master } = ready
    const oscillator = context.createOscillator()
    const gain = context.createGain()
    oscillator.type = "triangle"
    oscillator.frequency.setValueAtTime(1500, context.currentTime)
    oscillator.frequency.exponentialRampToValueAtTime(700, context.currentTime + 0.08)
    gain.gain.setValueAtTime(0.5, context.currentTime)
    gain.gain.exponentialRampToValueAtTime(0.001, context.currentTime + 0.12)
    oscillator.connect(gain).connect(master)
    oscillator.start(); oscillator.stop(context.currentTime + 0.13)
  }

  chime() {
    const ready = this.ready()
    if (!ready) return
    const { context, master } = ready
    ;[659.25, 987.77, 1318.5].forEach((frequency, index) => {
      const oscillator = context.createOscillator()
      const gain = context.createGain()
      const start = context.currentTime + index * 0.07
      oscillator.type = "sine"
      oscillator.frequency.value = frequency
      gain.gain.setValueAtTime(0.0001, start)
      gain.gain.exponentialRampToValueAtTime(0.22, start + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.9)
      oscillator.connect(gain).connect(master)
      oscillator.start(start); oscillator.stop(start + 0.95)
    })
  }
}
