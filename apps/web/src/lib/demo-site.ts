/** Site demonstração: what the API returns for one preview page (kiara_api/demo_site.py). */
export type DemoService = { name: string; description: string }
export type DemoSite = {
  business: string; headline: string; subheadline: string; about: string; services: DemoService[]; highlights: string[]
  cta: string; whatsapp: string; phone: string; address: string; city: string; rating: number | null; reviews: number | null
  theme: string; seller: string
}

/** Colors per trade: [accent, soft background, deep text]. */
export const DEMO_THEMES: Record<string, [string, string, string]> = {
  saude: ["#0f9d8a", "#ecfbf8", "#0b3b36"],
  beleza: ["#d4537e", "#fdf0f5", "#4a1830"],
  comida: ["#e0662b", "#fff5ec", "#4a2210"],
  fitness: ["#4d9e1f", "#f2fbe9", "#1d3a0c"],
  auto: ["#d23b2f", "#fdf1f0", "#3d1411"],
  pet: ["#d9901a", "#fff8ea", "#45300a"],
  profissional: ["#24508f", "#eef3fb", "#132a4a"],
  geral: ["#6d4fd8", "#f4f1fe", "#261a52"],
}

export function demoWhatsappText(name: string, url: string): string {
  return `Oi! Montei uma prévia de como poderia ficar o site da ${name}: ${url}\nDá uma olhada e me diz o que achou.`
}
