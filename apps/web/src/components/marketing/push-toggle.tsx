"use client"

import { useEffect, useState } from "react"
import { Bell, BellOff, BellRing, LoaderCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { marketingCall } from "@/components/marketing/reports-workspace"

type State = "loading" | "unsupported" | "ios-install" | "off" | "on" | "blocked" | "server-off"

function keyBytes(base64: string) {
  const raw = atob(base64.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - base64.length % 4) % 4))
  return Uint8Array.from(raw, (char) => char.charCodeAt(0))
}

function isIos() { return /iphone|ipad|ipod/i.test(navigator.userAgent) }
function standalone() { return window.matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true }

/** "Avisar no celular": this phone gets a notification when a post is ready to post (or failed). */
export function PushToggle() {
  const [state, setState] = useState<State>("loading")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    let alive = true
    async function check() {
      if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) return isIos() && !standalone() ? "ios-install" : "unsupported"
      if (Notification.permission === "denied") return "blocked"
      const info = await marketingCall<{ enabled: boolean }>("/push").catch(() => ({ enabled: false }))
      if (!info.enabled) return "server-off"
      const registration = await navigator.serviceWorker.getRegistration("/")
      const current = await registration?.pushManager.getSubscription()
      return current ? "on" : "off"
    }
    check().then((value) => { if (alive) setState(value as State) }).catch(() => { if (alive) setState("unsupported") })
    return () => { alive = false }
  }, [])

  async function turnOn() {
    setBusy(true); setError("")
    try {
      const permission = await Notification.requestPermission()
      if (permission !== "granted") { setState(permission === "denied" ? "blocked" : "off"); return }
      const info = await marketingCall<{ public_key: string }>("/push")
      const registration = await navigator.serviceWorker.register("/sw.js", { scope: "/" })
      await navigator.serviceWorker.ready
      const subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(info.public_key) })
      const json = subscription.toJSON()
      await marketingCall("/push/subscribe", { method: "POST", body: JSON.stringify({ endpoint: json.endpoint, p256dh: json.keys?.p256dh, auth: json.keys?.auth }) })
      setState("on")
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível ativar os avisos.") } finally { setBusy(false) }
  }

  async function turnOff() {
    setBusy(true); setError("")
    try {
      const registration = await navigator.serviceWorker.getRegistration("/")
      const subscription = await registration?.pushManager.getSubscription()
      if (subscription) {
        await marketingCall("/push/unsubscribe", { method: "POST", body: JSON.stringify({ endpoint: subscription.endpoint }) }).catch(() => undefined)
        await subscription.unsubscribe()
      }
      setState("off")
    } catch (problem) { setError(problem instanceof Error ? problem.message : "Não foi possível desativar.") } finally { setBusy(false) }
  }

  if (state === "loading" || state === "server-off" || state === "unsupported") return null
  return <div className="flex flex-col gap-2 rounded-2xl border p-3 sm:flex-row sm:items-center">
    <span className="flex min-w-0 flex-1 items-start gap-2 text-sm">
      {state === "on" ? <BellRing className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" /> : <Bell className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />}
      <span>{state === "on" ? "Este aparelho recebe um aviso quando um post fica pronto para postar ou falha."
        : state === "blocked" ? "Os avisos estão bloqueados neste aparelho. Libere as notificações da Kiara nas configurações do navegador."
        : state === "ios-install" ? "No iPhone, os avisos funcionam com a Kiara instalada: toque em Compartilhar → Adicionar à Tela de Início e abra por lá."
        : "Receba um aviso no celular na hora de postar."}</span>
    </span>
    {state === "off" ? <Button type="button" size="sm" onClick={() => void turnOn()} disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : <BellRing />}Avisar neste celular</Button> : null}
    {state === "on" ? <Button type="button" size="sm" variant="ghost" onClick={() => void turnOff()} disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : <BellOff />}Desativar</Button> : null}
    {error ? <p role="alert" className="text-xs text-destructive sm:basis-full">{error}</p> : null}
  </div>
}
