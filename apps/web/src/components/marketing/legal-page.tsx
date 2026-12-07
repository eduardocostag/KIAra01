import Link from "next/link"
import type { ReactNode } from "react"
import { KiaraBrand } from "@/components/brand/kiara-brand"

/** Contact for privacy and legal questions; set NEXT_PUBLIC_KIARA_CONTACT_EMAIL to show an address. */
export const CONTACT_EMAIL = (process.env.NEXT_PUBLIC_KIARA_CONTACT_EMAIL || "").trim()

export function Contact() {
  return CONTACT_EMAIL ? <a href={`mailto:${CONTACT_EMAIL}`} className="text-primary underline underline-offset-2">{CONTACT_EMAIL}</a>
    : <>o suporte dentro da plataforma</>
}

export function LegalPage({ title, updated, children }: { title: string; updated: string; children: ReactNode }) {
  return <div className="dark min-h-dvh bg-[#07040f] text-white">
    <header className="border-b border-white/8"><div className="mx-auto flex max-w-3xl items-center justify-between px-5 py-5">
      <Link href="/" aria-label="Kiara, página inicial"><KiaraBrand inverse /></Link>
      <Link href="/sign-in" className="text-sm text-white/70 hover:text-white">Entrar</Link>
    </div></header>
    <main className="mx-auto max-w-3xl px-5 py-10">
      <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-2 text-sm text-white/50">Última atualização: {updated}</p>
      <div className="mt-8 space-y-6 text-[15px] leading-7 text-white/80 [&_h2]:mt-10 [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-white [&_li]:ml-5 [&_li]:list-disc [&_ul]:space-y-1">{children}</div>
    </main>
    <footer className="border-t border-white/8"><div className="mx-auto flex max-w-3xl gap-4 px-5 py-6 text-xs text-white/40">
      <Link href="/privacidade" className="hover:text-white">Privacidade</Link><Link href="/termos" className="hover:text-white">Termos de Uso</Link>
    </div></footer>
  </div>
}
