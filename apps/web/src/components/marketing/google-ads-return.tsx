"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useRef, useState } from "react"
import { LoaderCircle, TriangleAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { marketingCall } from "@/components/marketing/reports-workspace"

const PROVIDERS = {
  google: { name: "Google Ads", site: "Google", callback: "/ads/google/callback" },
  tiktok: { name: "TikTok", site: "TikTok", callback: "/tiktok/callback" },
}

/** Exchanges the one-time code (Google or TikTok login) for the company's lasting access, then goes back to Integrações. */
export function OAuthReturn({ provider, code, state, error }: { provider: keyof typeof PROVIDERS; code: string; state: string; error: string }) {
  const info = PROVIDERS[provider]
  const router = useRouter()
  const started = useRef(false)
  const [problem, setProblem] = useState(error ? (error === "access_denied" ? `Você cancelou a autorização no ${info.site}.` : `O ${info.site} não autorizou a conexão.`) : !code || !state ? "Endereço de retorno incompleto." : "")

  useEffect(() => {
    if (problem || started.current) return
    started.current = true
    marketingCall(info.callback, { method: "POST", body: JSON.stringify({ code, state }) })
      .then(() => router.replace(`/app/marketing/integracoes?conectado=${provider}`))
      .catch((failure) => setProblem(failure instanceof Error ? failure.message : `Não foi possível conectar o ${info.name}.`))
  }, [code, state, problem, router, info, provider])

  return <div className="mx-auto flex max-w-md flex-col items-center gap-4 py-16 text-center">
    {problem ? <>
      <TriangleAlert className="size-8 text-amber-400" aria-hidden="true" />
      <p role="alert" className="text-sm">{problem}</p>
      <Button asChild><Link href="/app/marketing/integracoes">Voltar para Integrações</Link></Button>
    </> : <>
      <LoaderCircle className="size-8 animate-spin text-primary" aria-hidden="true" />
      <p className="text-sm text-muted-foreground">Conectando o {info.name}…</p>
    </>}
  </div>
}

export const GoogleAdsReturn = (props: { code: string; state: string; error: string }) => <OAuthReturn provider="google" {...props} />
