"use client"

import { useEffect, useState, type ReactNode } from "react"
import { useRouter } from "next/navigation"
import type { User } from "@supabase/supabase-js"
import { CheckCircle2, Store, Database, KeyRound, LoaderCircle, LogOut, Mail, Save, ShieldCheck, Trash2, UserRound } from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { InstallAppCard } from "@/components/app-shell/install-app"
import { salesRequest, type SalesProfile } from "@/lib/api/sales"
import { createClient } from "@/lib/supabase/browser"
import { CompanyWorkspace } from "@/components/app-shell/company-workspace"
import { ServiceSetupWorkspace } from "@/components/app-shell/service-setup"

type Section = "company" | "account" | "data"
const sections = {
  company: { label: "Minha empresa", description: "Negócio, nicho e preços", icon: Store },
  account: { label: "Minha conta", description: "Perfil, senha e app no celular", icon: UserRound },
  data: { label: "Dados", description: "Reiniciar dados de Leads", icon: Database },
} satisfies Record<Section, { label: string; description: string; icon: typeof Store }>

type ResetResponse = {
  status: "reset"
  deleted: { leads: number; pipeline_entries: number; searches: number; conversations: number; activities: number }
}

function authErrorMessage(error: unknown) {
  if (error && typeof error === "object" && "message" in error && typeof error.message === "string" && error.message.trim()) {
    return error.message
  }
  return error instanceof Error ? error.message : "Não foi possível concluir a operação."
}

/** `fullAccess`: system administrators (extra options in the service setup). */
export function SettingsForm({ fullAccess = false, hasWhatsApp = false }: { fullAccess?: boolean; hasWhatsApp?: boolean }) {
  const router = useRouter()
  const [supabase] = useState(createClient)
  const [user, setUser] = useState<User | null>(null)
  const [userLoaded, setUserLoaded] = useState(false)
  const [profile, setProfile] = useState<SalesProfile | null>(null)
  const [section, setSection] = useState<Section>("company")
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ ok: boolean; text: string; title?: string } | null>(null)
  const [resetOpen, setResetOpen] = useState(false)
  const [resetConfirmation, setResetConfirmation] = useState("")
  const [resetBusy, setResetBusy] = useState(false)
  const [accountFirstName, setAccountFirstName] = useState<string | null>(null)
  const [accountLastName, setAccountLastName] = useState<string | null>(null)
  const [newPassword, setNewPassword] = useState("")
  const [confirmPassword, setConfirmPassword] = useState("")
  const [accountBusy, setAccountBusy] = useState<"profile" | "password" | "logout" | null>(null)
  const [accountMessage, setAccountMessage] = useState<{ ok: boolean; text: string } | null>(null)
  useEffect(() => {
    void salesRequest<SalesProfile>("/api/sales/profile").then(setProfile).catch((error) => setMessage({ ok: false, text: error instanceof Error ? error.message : "Falha ao carregar." }))
    void supabase.auth.getUser().then(({ data, error }) => {
      if (error) setAccountMessage({ ok: false, text: "Não foi possível carregar os dados da conta." })
      setUser(data.user)
      setUserLoaded(true)
    })
  }, [supabase])
  const resolvedFirstName = accountFirstName ?? (typeof user?.user_metadata?.first_name === "string" ? user.user_metadata.first_name : "")
  const resolvedLastName = accountLastName ?? (typeof user?.user_metadata?.last_name === "string" ? user.user_metadata.last_name : "")

  async function save() {
    if (!profile) return
    setBusy(true); setMessage(null)
    try {
      const update = {
        business_name: profile.business_name,
        sender_name: profile.sender_name,
        offer: profile.offer,
        tone: profile.tone,
        follow_up_hours: profile.follow_up_hours,
        contact_start: profile.contact_start,
        contact_end: profile.contact_end,
        templates: profile.templates,
      }
      const saved = await salesRequest<SalesProfile>("/api/sales/profile", { method: "PUT", body: JSON.stringify(update) })
      setProfile(saved); setMessage({ ok: true, text: "Alterações salvas neste workspace." })
    } catch (error) { setMessage({ ok: false, text: error instanceof Error ? error.message : "Falha ao salvar." }) }
    finally { setBusy(false) }
  }

  async function resetWorkspace() {
    if (resetConfirmation !== "ZERAR") return
    setResetBusy(true); setMessage(null)
    try {
      const result = await salesRequest<ResetResponse>("/api/workspace/commercial-data", {
        method: "DELETE",
        body: JSON.stringify({ confirmation: resetConfirmation }),
      })
      setResetOpen(false); setResetConfirmation("")
      setMessage({
        ok: true,
        title: "Dados de Leads zerados",
        text: `${result.deleted.leads} lead${result.deleted.leads === 1 ? "" : "s"} e ${result.deleted.pipeline_entries} registro${result.deleted.pipeline_entries === 1 ? "" : "s"} de acompanhamento foram removidos.`,
      })
    } catch (error) {
      setMessage({ ok: false, title: "Não foi possível zerar os dados", text: error instanceof Error ? error.message : "Falha ao reiniciar o workspace." })
    } finally {
      setResetBusy(false)
    }
  }

  async function saveAccountProfile() {
    if (!user) return
    setAccountBusy("profile"); setAccountMessage(null)
    try {
      const firstName = resolvedFirstName.trim()
      const lastName = resolvedLastName.trim()
      const { data, error } = await supabase.auth.updateUser({
        data: { ...user.user_metadata, first_name: firstName, last_name: lastName, full_name: `${firstName} ${lastName}`.trim() },
      })
      if (error) throw error
      setUser(data.user)
      setAccountMessage({ ok: true, text: "Nome atualizado com segurança." })
    } catch (error) {
      setAccountMessage({ ok: false, text: authErrorMessage(error) })
    } finally {
      setAccountBusy(null)
    }
  }

  async function changePassword() {
    if (!user) return
    if (newPassword.length < 8) { setAccountMessage({ ok: false, text: "A nova senha deve ter pelo menos 8 caracteres." }); return }
    if (newPassword !== confirmPassword) { setAccountMessage({ ok: false, text: "A confirmação não corresponde à nova senha." }); return }
    setAccountBusy("password"); setAccountMessage(null)
    try {
      const { error } = await supabase.auth.updateUser({ password: newPassword })
      if (error) throw error
      setNewPassword(""); setConfirmPassword("")
      setAccountMessage({ ok: true, text: "Senha atualizada com segurança." })
    } catch (error) {
      setAccountMessage({ ok: false, text: authErrorMessage(error) })
    } finally {
      setAccountBusy(null)
    }
  }

  async function logout() {
    setAccountBusy("logout"); setAccountMessage(null)
    try {
      const { error } = await supabase.auth.signOut({ scope: "local" })
      if (error) throw error
      router.replace("/sign-in")
      router.refresh()
    } catch (error) {
      setAccountBusy(null)
      setAccountMessage({ ok: false, text: authErrorMessage(error) })
    }
  }

  if (!profile) return <Card className="overflow-hidden"><CardContent className="flex min-h-64 items-center justify-center text-sm text-muted-foreground"><LoaderCircle className="size-5 animate-spin" /><span className="ml-3">Carregando configurações…</span></CardContent></Card>

  return <div className="space-y-5">
    {message ? <Alert variant={message.ok ? "default" : "destructive"} className={message.ok ? "border-emerald-500/20 bg-emerald-500/5" : undefined}>{message.ok ? <CheckCircle2 /> : <ShieldCheck />}<AlertTitle>{message.title || (message.ok ? "Configurações atualizadas" : "Não foi possível salvar")}</AlertTitle><AlertDescription>{message.text}</AlertDescription></Alert> : null}
    <Tabs value={section} onValueChange={(value) => { const next = value as Section; if (next === "account" && user) { setAccountFirstName(typeof user.user_metadata?.first_name === "string" ? user.user_metadata.first_name : ""); setAccountLastName(typeof user.user_metadata?.last_name === "string" ? user.user_metadata.last_name : ""); setAccountMessage(null) } setSection(next); setMessage(null) }} orientation="vertical" className="grid items-start gap-5 lg:grid-cols-[250px_minmax(0,1fr)]">
      <aside className="lg:sticky lg:top-7"><Card className="gap-0 overflow-hidden py-0"><CardHeader className="border-b p-5"><CardTitle className="text-sm">Áreas de configuração</CardTitle><CardDescription className="text-xs leading-5">Escolha uma seção para editar.</CardDescription></CardHeader><CardContent className="p-2">
        <TabsList className="grid h-auto w-full gap-1 bg-transparent p-0">{(Object.entries(sections) as [Section, typeof sections[Section]][]).map(([value, item]) => { const Icon = item.icon; return <TabsTrigger key={value} value={value} className="h-auto w-full justify-start gap-3 rounded-xl px-3 py-3.5 text-left data-active:bg-primary/12 data-active:text-foreground"><span className="grid size-9 shrink-0 place-items-center rounded-lg border bg-background text-primary"><Icon className="size-4" /></span><span className="min-w-0"><strong className="block text-sm font-semibold">{item.label}</strong><small className="mt-0.5 block truncate text-[11px] font-normal text-muted-foreground">{item.description}</small></span></TabsTrigger> })}</TabsList>
      </CardContent></Card></aside>

      <div className="min-w-0 space-y-4">
        <TabsContent value="company"><div className="space-y-6">
          <Card data-tour="company-identity" className="gap-0 py-0"><CardContent className="grid gap-3 p-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
            <div className="grid gap-1.5"><Label htmlFor="business-name">Nome da empresa</Label><Input id="business-name" value={profile.business_name} onChange={(e) => setProfile({ ...profile, business_name: e.target.value })} maxLength={160} placeholder="Ex.: Clínica Sorriso" /></div>
            <div className="grid gap-1.5"><Label htmlFor="sender-name">Quem assina as mensagens</Label><Input id="sender-name" value={profile.sender_name} onChange={(e) => setProfile({ ...profile, sender_name: e.target.value })} maxLength={160} placeholder="Ex.: Ana" /></div>
            <Button type="button" onClick={() => void save()} disabled={busy}>{busy ? <LoaderCircle className="animate-spin" /> : <Save />}Salvar</Button>
          </CardContent></Card>
          <CompanyWorkspace />
          {hasWhatsApp ? <section className="space-y-3"><h2 className="text-lg font-semibold">Atendimento no WhatsApp</h2><ServiceSetupWorkspace isAdmin={fullAccess} /></section> : null}
        </div></TabsContent>

        <TabsContent value="account"><div className="space-y-4">
          <InstallAppCard />
          {accountMessage ? <Alert variant={accountMessage.ok ? "default" : "destructive"} className={accountMessage.ok ? "border-emerald-500/20 bg-emerald-500/5" : undefined}>{accountMessage.ok ? <CheckCircle2 /> : <ShieldCheck />}<AlertTitle>{accountMessage.ok ? "Conta atualizada" : "Não foi possível atualizar a conta"}</AlertTitle><AlertDescription>{accountMessage.text}</AlertDescription></Alert> : null}
          <Card className="gap-0 overflow-hidden py-0"><CardHeader className="border-b p-5 sm:p-6"><CardTitle>Perfil do usuário</CardTitle><CardDescription>Dados pessoais vinculados à sua conta de acesso.</CardDescription></CardHeader><CardContent className="grid gap-5 p-5 sm:p-6 md:grid-cols-2">
            <Field id="account-first-name" label="Nome" help="Como você será identificado na Kiara."><Input id="account-first-name" value={resolvedFirstName} onChange={(event) => setAccountFirstName(event.target.value)} disabled={!userLoaded || !user || accountBusy !== null} maxLength={100} autoComplete="given-name" /></Field>
            <Field id="account-last-name" label="Sobrenome" help="Complemento do seu nome de usuário."><Input id="account-last-name" value={resolvedLastName} onChange={(event) => setAccountLastName(event.target.value)} disabled={!userLoaded || !user || accountBusy !== null} maxLength={100} autoComplete="family-name" /></Field>
            <Field id="account-email" label="E-mail" help="Endereço usado para entrar na sua conta." wide><div className="relative"><Mail className="pointer-events-none absolute left-3 top-3 size-4 text-muted-foreground" /><Input id="account-email" value={user?.email ?? ""} readOnly className="pl-10 text-muted-foreground" /></div></Field>
            <div className="flex justify-end md:col-span-2"><Button type="button" onClick={() => void saveAccountProfile()} disabled={!userLoaded || !user || accountBusy !== null || !resolvedFirstName.trim()}>{accountBusy === "profile" ? <LoaderCircle className="animate-spin" /> : <Save />}Salvar perfil</Button></div>
          </CardContent></Card>

          <Card className="gap-0 overflow-hidden py-0"><CardHeader className="border-b p-5 sm:p-6"><CardTitle>Senha</CardTitle><CardDescription>Defina uma nova senha para sua conta.</CardDescription></CardHeader><CardContent className="grid gap-5 p-5 sm:p-6 md:grid-cols-2">
            <Field id="new-password" label="Nova senha" help="Use pelo menos 8 caracteres."><Input id="new-password" type="password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} disabled={accountBusy !== null} autoComplete="new-password" minLength={8} /></Field>
            <Field id="confirm-password" label="Confirmar senha" help="Digite novamente a nova senha."><Input id="confirm-password" type="password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} disabled={accountBusy !== null} autoComplete="new-password" minLength={8} /></Field>
            <div className="flex justify-end md:col-span-2"><Button type="button" variant="outline" onClick={() => void changePassword()} disabled={!user || accountBusy !== null || !newPassword || !confirmPassword}>{accountBusy === "password" ? <LoaderCircle className="animate-spin" /> : <KeyRound />}Alterar senha</Button></div>
          </CardContent></Card>

          <Card className="gap-0 overflow-hidden py-0"><CardContent className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6"><div><h3 className="font-semibold">Encerrar sessão</h3><p className="mt-1 text-sm text-muted-foreground">Saia com segurança desta conta neste dispositivo.</p></div><Button type="button" variant="outline" className="shrink-0" disabled={accountBusy !== null} onClick={() => void logout()}>{accountBusy === "logout" ? <LoaderCircle className="animate-spin" /> : <LogOut />}Fazer logoff</Button></CardContent></Card>
        </div></TabsContent>

        <TabsContent value="data"><Card className="gap-0 overflow-hidden border-destructive/25 py-0"><CardHeader className="border-b border-destructive/15 p-5 sm:p-6"><CardTitle>Reiniciar dados comerciais</CardTitle><CardDescription>Comece do zero sem apagar sua empresa ou integrações.</CardDescription></CardHeader><CardContent className="p-5 sm:p-6"><div className="flex flex-col gap-5 rounded-xl border border-destructive/20 bg-destructive/[.04] p-5 sm:flex-row sm:items-center sm:justify-between"><div className="max-w-2xl"><h3 className="font-semibold">Zerar dados de Leads</h3><p className="mt-2 text-sm leading-6 text-muted-foreground">Remove todos os leads, etapas de acompanhamento, atividades, conversas e pesquisas deste workspace. Esta ação não pode ser desfeita.</p></div><Button type="button" variant="destructive" className="shrink-0" onClick={() => { setResetConfirmation(""); setResetOpen(true) }}><Trash2 />Zerar dados</Button></div></CardContent></Card></TabsContent>

      </div>
    </Tabs>
    <Dialog open={resetOpen} onOpenChange={(open) => { if (!resetBusy) { setResetOpen(open); if (!open) setResetConfirmation("") } }}>
      <DialogContent className="sm:max-w-lg"><DialogHeader><DialogTitle>Zerar dados de Leads?</DialogTitle><DialogDescription>Todos os dados comerciais deste workspace serão removidos definitivamente. Configurações e integrações serão preservadas.</DialogDescription></DialogHeader><div className="grid gap-2 py-2"><Label htmlFor="reset-confirmation">Digite ZERAR para confirmar</Label><Input id="reset-confirmation" value={resetConfirmation} onChange={(event) => setResetConfirmation(event.target.value.toUpperCase())} autoComplete="off" disabled={resetBusy} placeholder="ZERAR" /></div><DialogFooter><Button type="button" variant="outline" disabled={resetBusy} onClick={() => setResetOpen(false)}>Cancelar</Button><Button type="button" variant="destructive" disabled={resetBusy || resetConfirmation !== "ZERAR"} onClick={() => void resetWorkspace()}>{resetBusy ? <LoaderCircle className="animate-spin" /> : <Trash2 />}Zerar definitivamente</Button></DialogFooter></DialogContent>
    </Dialog>
  </div>
}

function Field({ id, label, help, wide, action, children }: { id: string; label: string; help: string; wide?: boolean; action?: ReactNode; children: ReactNode }) {
  return <div className={`grid content-start gap-2 rounded-xl border bg-background/35 p-4 ${wide ? "md:col-span-2" : ""}`}><div className="flex items-start justify-between gap-3"><div><Label htmlFor={id} className="text-sm font-semibold">{label}</Label><p id={`${id}-help`} className="mt-1 text-xs leading-5 text-muted-foreground">{help}</p></div>{action}</div>{children}</div>
}
