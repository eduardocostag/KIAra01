"use client"

import { useEffect, useState } from "react"
import { Check, Copy, Download, FolderOpen, MonitorSmartphone, RefreshCw, ToggleRight } from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

export const EXTENSION_ZIP = "/downloads/kiara-ads-extension.zip"
const EXTENSIONS_PAGE = "chrome://extensions"

/** The Kiara Ads extension marks every Kiara page it runs on (data-kiara-ads = its version). */
export function useKiaraAds(): { installed: boolean; version: string; browserOk: boolean; ready: boolean } {
  const [state, setState] = useState({ installed: false, version: "", browserOk: true, ready: false })
  useEffect(() => {
    const read = () => {
      const version = document.documentElement.dataset.kiaraAds || ""
      const agent = navigator.userAgent
      const mobile = /Android|iPhone|iPad|Mobile/i.test(agent)
      const chromium = /Chrome\//.test(agent) && !/OPR\/|SamsungBrowser/.test(agent)
      setState({ installed: !!version, version, browserOk: chromium && !mobile, ready: true })
    }
    const first = setTimeout(read, 50)
    window.addEventListener("focus", read)
    return () => { clearTimeout(first); window.removeEventListener("focus", read) }
  }, [])
  return state
}

/** "Pronto, começar": the page reloads so the extension wakes up on it, and the waiting montagem starts by itself. */
export function reloadAndStart() {
  const url = new URL(window.location.href)
  url.searchParams.set("comecar", "1")
  window.location.href = url.toString()
}

function Step({ n, title, done, children }: { n: number; title: string; done?: boolean; children: React.ReactNode }) {
  return <li className="flex gap-3">
    <span className={cn("mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold",
      done ? "border-emerald-400/50 bg-emerald-400/10 text-emerald-500" : "border-primary/40 bg-primary/10 text-primary")}>
      {done ? <Check className="size-3.5" /> : n}</span>
    <div className="min-w-0 flex-1 space-y-2 pb-1"><p className="font-medium">{title}</p>{children}</div>
  </li>
}

/** A small picture of Chrome's extensions page, with what to click highlighted. */
function ChromeMock({ highlight }: { highlight: "toggle" | "load" }) {
  return <div className="overflow-hidden rounded-xl border bg-background text-[11px] shadow-sm">
    <div className="flex items-center gap-2 border-b bg-muted/40 px-3 py-1.5 text-muted-foreground">
      <span className="flex gap-1"><i className="size-2 rounded-full bg-red-400" /><i className="size-2 rounded-full bg-amber-400" /><i className="size-2 rounded-full bg-emerald-400" /></span>
      <span className="truncate rounded bg-background px-2 py-0.5">chrome://extensions</span>
    </div>
    <div className="flex items-center justify-between px-3 py-2">
      <span className="font-semibold">Extensões</span>
      <span className={cn("flex items-center gap-1.5 rounded-lg px-2 py-1", highlight === "toggle" && "bg-primary/15 ring-2 ring-primary")}>
        Modo do desenvolvedor <ToggleRight className={cn("size-5", highlight === "toggle" ? "text-primary" : "text-sky-500")} /></span>
    </div>
    <div className="flex gap-2 px-3 pb-3">
      <span className={cn("rounded-md border px-2 py-1", highlight === "load" && "border-primary bg-primary/15 font-semibold ring-2 ring-primary")}>Carregar sem compactação</span>
      <span className="rounded-md border px-2 py-1 text-muted-foreground">Compactar extensão</span>
      <span className="rounded-md border px-2 py-1 text-muted-foreground">Atualizar</span>
    </div>
  </div>
}

/** Guia rápido: install Kiara Ads once (about one minute), then every campaign is filled live in a window next to Kiara. */
export function ChromeAdsGuide({ compact = false }: { compact?: boolean }) {
  const { installed, version, browserOk, ready } = useKiaraAds()
  const [downloaded, setDownloaded] = useState(false)
  const [copied, setCopied] = useState(false)

  if (!ready) return null
  if (installed) return <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-emerald-400/30 bg-emerald-400/5 p-4 text-sm">
    <Check className="size-5 text-emerald-500" />
    <div className="min-w-0 flex-1"><p className="font-medium">Kiara Ads ativa neste Chrome</p>
      <p className="text-xs text-muted-foreground">Versão {version}. Ao aprovar uma campanha com anúncios, clique em Montar e acompanhe na janela ao lado.</p></div>
  </div>
  if (!browserOk) return <div className="flex gap-3 rounded-2xl border border-amber-400/30 bg-amber-400/5 p-4 text-sm">
    <MonitorSmartphone className="size-5 shrink-0 text-amber-500" />
    <p>Os anúncios são montados no computador, no <b>Google Chrome</b> (ou Edge). Abra a Kiara por lá para ativar. Pelo celular você continua aprovando as campanhas.</p>
  </div>

  async function copy() {
    try { await navigator.clipboard.writeText(EXTENSIONS_PAGE); setCopied(true); setTimeout(() => setCopied(false), 2500) } catch { setCopied(false) }
  }

  return <section className={cn("space-y-4 rounded-2xl border bg-card/60 text-sm", compact ? "p-4" : "p-5")}>
    <div>
      <h2 className="text-base font-semibold">Ative a Kiara Ads no seu Chrome</h2>
      <p className="text-muted-foreground">Uma vez só, leva cerca de 1 minuto. Depois, cada campanha é montada ao vivo numa janela ao lado da Kiara e você só clica em Publicar.</p>
    </div>
    <ol className="space-y-4">
      <Step n={1} title="Baixe a extensão" done={downloaded}>
        <Button asChild size="sm"><a href={EXTENSION_ZIP} download onClick={() => setDownloaded(true)}><Download />Baixar Kiara Ads</a></Button>
      </Step>
      <Step n={2} title="Extraia o arquivo">
        <p className="text-muted-foreground">Na pasta Downloads, clique com o botão direito em <b>kiara-ads-extension.zip</b> e escolha <b>Extrair tudo</b>.
          Deixe a pasta onde está: o Chrome usa ela.</p>
      </Step>
      <Step n={3} title="Abra as extensões do Chrome e ligue o Modo do desenvolvedor">
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" onClick={() => void copy()}>{copied ? <Check /> : <Copy />}{copied ? "Copiado" : "Copiar chrome://extensions"}</Button>
          <span className="text-xs text-muted-foreground">Cole numa aba nova e aperte Enter.</span>
        </div>
        {!compact ? <ChromeMock highlight="toggle" /> : null}
      </Step>
      <Step n={4} title="Clique em Carregar sem compactação e escolha a pasta kiara-ads-extension">
        {!compact ? <ChromeMock highlight="load" /> : null}
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><FolderOpen className="size-3.5" />Atalho: arraste a pasta extraída para a página de extensões.</p>
      </Step>
      <Step n={5} title="Volte aqui e comece">
        <Button size="sm" onClick={reloadAndStart}><RefreshCw />Pronto, verificar e começar</Button>
        <p className="text-xs text-muted-foreground">Entre no Google Ads e no Facebook neste mesmo Chrome. A Kiara nunca publica nem mexe em pagamento.</p>
      </Step>
    </ol>
  </section>
}
