"use client"

import { useEffect } from "react"
import { MapPin, MessageCircle, Phone, Star } from "lucide-react"
import { DEMO_THEMES, type DemoSite } from "@/lib/demo-site"

/** The preview a seller sends to a lead: one clean page in the lead's colors, clearly marked as a preview. */
export function DemoSitePage({ site, token }: { site: DemoSite; token?: string }) {
  const [accent, soft, deep] = DEMO_THEMES[site.theme] ?? DEMO_THEMES.geral
  const whatsapp = site.whatsapp ? `https://wa.me/${site.whatsapp}` : ""
  const phone = site.phone ? `tel:${site.phone.replace(/[^\d+]/g, "")}` : ""
  const contact = whatsapp || phone

  // Counted by the page itself: link previews (WhatsApp, Instagram) never run scripts, so they never count as the lead.
  useEffect(() => {
    if (!token) return
    const timer = setTimeout(() => { void fetch(`/api/public/demo/${token}/seen`, { method: "POST" }).catch(() => null) }, 2500)
    return () => clearTimeout(timer)
  }, [token])

  return <div className="min-h-dvh bg-white text-[15px] leading-relaxed" style={{ color: deep }}>
    <div className="px-4 py-2 text-center text-xs" style={{ background: deep, color: "#fff" }}>
      Prévia ilustrativa{site.seller ? ` feita por ${site.seller}` : ""} para {site.business}. Ainda não é o site oficial.
    </div>
    <header className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-5 py-5">
      <span className="text-lg font-bold tracking-tight">{site.business}</span>
      {contact ? <a href={contact} className="hidden rounded-full px-4 py-2 text-sm font-semibold text-white sm:inline-flex" style={{ background: accent }}>{site.cta}</a> : null}
    </header>

    <section style={{ background: soft }}>
      <div className="mx-auto max-w-5xl px-5 py-16 sm:py-24">
        {site.rating ? <p className="mb-4 inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1 text-sm font-medium shadow-sm">
          <Star className="size-4" style={{ color: "#f5b301", fill: "#f5b301" }} aria-hidden="true" />{site.rating.toLocaleString("pt-BR")} no Google{site.reviews ? ` · ${site.reviews} avaliações` : ""}
        </p> : null}
        <h1 className="max-w-3xl text-4xl font-extrabold leading-[1.1] tracking-tight sm:text-5xl">{site.headline}</h1>
        {site.subheadline ? <p className="mt-5 max-w-2xl text-lg opacity-80">{site.subheadline}</p> : null}
        {contact ? <a href={contact} className="mt-8 inline-flex items-center gap-2 rounded-full px-6 py-3 text-base font-semibold text-white shadow-lg" style={{ background: accent }}>
          {whatsapp ? <MessageCircle className="size-5" aria-hidden="true" /> : <Phone className="size-5" aria-hidden="true" />}{site.cta}
        </a> : null}
      </div>
    </section>

    {site.about ? <section className="mx-auto max-w-5xl px-5 py-14">
      <h2 className="text-2xl font-bold">Sobre nós</h2>
      <p className="mt-3 max-w-3xl text-base opacity-85">{site.about}</p>
      {site.highlights.length ? <ul className="mt-6 flex flex-wrap gap-2">
        {site.highlights.map((item) => <li key={item} className="rounded-full px-3 py-1.5 text-sm font-medium" style={{ background: soft }}>{item}</li>)}
      </ul> : null}
    </section> : null}

    {site.services.length ? <section className="mx-auto max-w-5xl px-5 pb-14">
      <h2 className="text-2xl font-bold">O que fazemos</h2>
      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {site.services.map((service) => <article key={service.name} className="rounded-2xl border p-5" style={{ borderColor: `${accent}33` }}>
          <span className="mb-3 block h-1.5 w-10 rounded-full" style={{ background: accent }} />
          <h3 className="font-semibold">{service.name}</h3>
          {service.description ? <p className="mt-1 text-sm opacity-75">{service.description}</p> : null}
        </article>)}
      </div>
    </section> : null}

    <section style={{ background: deep, color: "#fff" }}>
      <div className="mx-auto flex max-w-5xl flex-col gap-6 px-5 py-14 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-bold">Fale com a gente</h2>
          {site.address || site.city ? <p className="mt-2 flex items-start gap-1.5 text-sm opacity-80"><MapPin className="mt-0.5 size-4 shrink-0" aria-hidden="true" />{site.address || site.city}</p> : null}
          {site.phone ? <p className="mt-1 flex items-center gap-1.5 text-sm opacity-80"><Phone className="size-4 shrink-0" aria-hidden="true" />{site.phone}</p> : null}
        </div>
        {contact ? <a href={contact} className="inline-flex w-fit items-center gap-2 rounded-full bg-white px-6 py-3 font-semibold" style={{ color: deep }}>
          <MessageCircle className="size-5" aria-hidden="true" />{site.cta}
        </a> : null}
      </div>
    </section>
    <footer className="px-5 py-6 text-center text-xs opacity-60">Prévia criada com a Kiara</footer>
    {whatsapp ? <a href={whatsapp} aria-label="WhatsApp" className="fixed bottom-5 right-5 grid size-14 place-items-center rounded-full text-white shadow-xl" style={{ background: "#25d366" }}>
      <MessageCircle className="size-7" aria-hidden="true" />
    </a> : null}
  </div>
}
