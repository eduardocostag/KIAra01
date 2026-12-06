"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useRef, useState } from "react"
import { LoaderCircle, TriangleAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { marketingCall } from "@/components/marketing/reports-workspace"

/** Exchanges Google's one-time code for the agency's permanent access, then goes back to Integrações. */
export function GoogleAdsReturn({ code, state, error }: { code: string; state: string; error: string }) {
  const router = useRouter()
  const started = useRef(false)
  const [problem, setProblem] = useState(error ? (error === "access_denied" ? "Você cancelou a autorização no Google." : "O Google não autorizou a conexão.") : !code || !state ? "Endereço de retorno incompleto." : "")

  useEffect(() => {
    if (problem || started.current) return
    started.current = true
    marketingCall("/ads/google/callback", { method: "POST", body: JSON.stringify({ code, state }) })
      .then(() => router.replace("/app/marketing/integracoes?conectado=google"))
      .catch((failure) => setProblem(failure instanceof Error ? failure.message : "Não foi possível conectar o Google Ads."))
  }, [code, state, problem, router])

  return <div className="mx-auto flex max-w-md flex-col items-center gap-4 py-16 text-center">
    {problem ? <>
      <TriangleAlert className="size-8 text-amber-400" aria-hidden="true" />
      <p role="alert" className="text-sm">{problem}</p>
      <Button asChild><Link href="/app/marketing/integracoes">Voltar para Integrações</Link></Button>
    </> : <>
      <LoaderCircle className="size-8 animate-spin text-primary" aria-hidden="true" />
      <p className="text-sm text-muted-foreground">Conectando o Google Ads da agência…</p>
    </>}
  </div>
}
