import { KiaraStart } from "@/components/app-shell/kiara-start"
import { WhatsAppWebWorkspace } from "@/components/app-shell/whatsapp-web-workspace"
import { KiaraOrb } from "@/components/brand/kiara-orb"
import { WhatsAppInbox, WhatsAppSectionShell } from "@/components/app-shell/whatsapp-inbox"
import { AppShell } from "@/components/app-shell/app-shell"
import { InboxHub } from "@/components/app-shell/inbox-hub"
import { notFound } from "next/navigation"
import { Routines } from "@/components/automation/routines"
import type { ServerFlow } from "@/lib/automation/server"
import type { PipelineEntry } from "@/lib/api/pipeline"
import { ApprovalPortal } from "@/components/marketing/approval-portal"
import { MarketingWorkspace } from "@/components/marketing/marketing-workspace"
import { ReportEditor } from "@/components/marketing/report-editor"
import { ReportsWorkspace } from "@/components/marketing/reports-workspace"
import { IntegrationsWorkspace } from "@/components/marketing/integrations-workspace"
import { WhatsAppCostsPanel } from "@/components/app-shell/whatsapp-costs"
import { WhatsAppOfficialPanel } from "@/components/app-shell/whatsapp-official"
import { ComingSoon } from "@/components/early-access/coming-soon"
import { LaunchBadge } from "@/components/early-access/launch-badge"
import { ChatWorkspace } from "@/components/chat/chat-workspace"
import ModuleSelectorPage from "@/app/(app)/app/page"
import { ModuleChoice } from "@/components/app-shell/module-choice"
import { MODULES } from "@/lib/modules"
import { LeadsDashboard } from "@/components/app-shell/leads-dashboard"
import { LeadDetail } from "@/components/app-shell/lead-detail"
import { WelcomeTour } from "@/components/app-shell/welcome-tour"
import { PageSkeleton } from "@/components/app-shell/page-skeleton"
import { TodayQueue } from "@/components/app-shell/today-queue"
import { CompanyWorkspace } from "@/components/app-shell/company-workspace"
import { TeamWorkspace, PlanWorkspace } from "@/components/app-shell/team-plan"
import { ResultsPanel } from "@/components/app-shell/results-panel"
import { AutomationWorkspace } from "@/components/automation/automation-workspace"
import { AttendanceHome } from "@/components/attendance/attendance-home"
import { FlowEditor } from "@/components/attendance/flow-editor"
import { ModuleGuide } from "@/components/app-shell/module-guide"
import { HunterClient } from "@/app/(app)/app/(leads-module)/hunter/hunter-client"
import { previewConversations, previewEntries } from "./leads-fixtures"
import { ApprovalCenter, type ActionRequest } from "@/components/approvals/approval-center"
import { LeadCompanyPanel } from "@/components/app-shell/lead-company-panel"
import "../(app)/app/(leads-module)/leads/[leadId]/lead-detail.css"
// Same stylesheets as the real app layout, so previews match production.
import "@/components/fx/effects.css"
import "../(app)/app/reference-surfaces.css"
import "../(app)/app/orbit-dashboard.css"
import { AdsPreview } from "./ads-preview"
import { CampaignPreview } from "./campaign-preview"
import { TrainingPreview } from "./training-preview"
import { BroadcastsPreview } from "./broadcasts-preview"
import { ProposalPage } from "@/components/closer/proposal-page"
import { FxPreview } from "./fx-preview"
import { LiveTour } from "@/components/tour/live-tour"
import { AdminConsole } from "@/components/app-shell/admin-console"
import { SdrSimulator } from "@/components/app-shell/sdr-simulator"
import { PresencialCapture } from "@/components/app-shell/presencial-capture"
import { ServiceSetupWorkspace } from "@/components/app-shell/service-setup"
import { RequestsTitle, ServiceRequests, type ServiceRequest } from "@/components/app-shell/service-requests"
import { DemoSitePage } from "@/components/demo/demo-site-page"
import { KiaraCommand } from "@/components/app-shell/kiara-command"
import { EMPTY_SETUP, type Niche } from "@/lib/service-setup"

const previewApprovals: ActionRequest[] = [
  { id: "a1", kind: "whatsapp", title: "Enviar WhatsApp: (51) 99999-0000", payload: { to: "(51) 99999-0000", text: "Olá, Dra. Ana! Vi que a Clínica Sorriso tem ótimas avaliações no Google. Posso mostrar como um site pode trazer ainda mais pacientes?", entrada: "" }, status: "pending", note: null, version: 1, flow_name: "Boas-vindas no WhatsApp", created_at: "2026-11-13T12:10:00Z", decided_at: null },
  { id: "a2", kind: "social.instagram", title: "Post no Instagram", payload: { caption: "Seu paciente procura você no Google antes de marcar. #odontologia #marketingdigital", media: "https://exemplo.com/post.jpg", entrada: "" }, status: "pending", note: null, version: 1, flow_name: "Post semanal no Instagram", created_at: "2026-11-13T10:00:00Z", decided_at: null },
  { id: "a3", kind: "notice", title: "Prioridades de hoje", payload: { text: "1. Ligar para a Clínica Sorriso (nota A).\n2. Retomar proposta com Odonto Prime.\n3. Responder Dental Bianco." }, status: "pending", note: null, version: 1, flow_name: "Resumo diário do CRM", created_at: "2026-11-13T11:00:00Z", decided_at: null },
  { id: "a4", kind: "ads.google", title: "Anúncio Google", payload: { objective: "traffic", daily: 30, days: 7, keywords: "site para clínica" }, status: "pending", note: null, version: 1, flow_name: "Campanha Meta + Google", created_at: "2026-11-13T09:00:00Z", decided_at: null },
]

export default async function Page({ searchParams }: { searchParams: Promise<{ workspace?: string; view?: string }> }) {
  if (process.env.NODE_ENV !== "development") notFound()
  const { workspace, view } = await searchParams
  // Conversation modules own their full-height shell, like in the real routes.
  if (workspace === "chat") return <ChatWorkspace isAdmin />
  if (workspace === "tour") return <LiveTour tourId={view ?? "leads"} firstName="Eduardo" />
  if (workspace === "kiara-moods") return <div className="grid min-h-dvh grid-cols-2 gap-10 bg-[#0a0418] p-10 text-white sm:grid-cols-4">{(["idle", "listening", "thinking", "searching", "speaking", "acting"] as const).map((mood) => <div key={mood} className="grid place-items-center gap-6"><KiaraOrb size="lg" mood={mood} /><span className="text-sm">{mood}</span></div>)}<div className="grid place-items-center gap-6"><KiaraOrb size="md" /><KiaraOrb size="sm" /><span className="text-sm">md / sm</span></div></div>
  if (workspace === "admin") return <AppShell previewModule="/app/leads"><div className="mx-auto w-full max-w-7xl"><AdminConsole initialSnapshot={{ generatedAt: new Date().toISOString(), services: [], auditEvents: [], notices: [], users: [
    { id: "11111111-1111-4111-8111-111111111111", email: "eduardocgonsalves@hotmail.com", name: "Eduardo", provider: "E-mail e senha", createdAt: "2026-09-01T10:00:00Z", lastSignInAt: "2026-11-17T20:00:00Z", isAdmin: true, blocked: false, modules: ["leads", "whatsapp", "chat"] },
    { id: "22222222-2222-4222-8222-222222222222", email: "kiara01@kiara.local", name: "Kiara01", provider: "E-mail e senha", createdAt: "2026-11-17T21:00:00Z", lastSignInAt: null, isAdmin: false, blocked: false, modules: ["leads", "chat"] },
    { id: "33333333-3333-4333-8333-333333333333", email: "cliente@empresa.com", name: "Ana Julia", provider: "Google", createdAt: "2026-10-02T10:00:00Z", lastSignInAt: "2026-11-10T09:00:00Z", isAdmin: false, blocked: true, modules: [] },
  ] }} /></div></AppShell>
  if (workspace === "leads") return <AppShell previewModule="/app/leads"><LeadsDashboard pipeline={{ entries: previewEntries, available: true }} /></AppShell>
  if (workspace === "lead") return <AppShell previewModule="/app/leads"><LeadDetail entry={previewEntries[0]} /></AppShell>
  if (workspace === "pipeline") return <AppShell previewModule="/app/leads"><div className="space-y-4"><InboxHub entries={previewEntries} prospectError="" initialView="contacts" initialContactId="" /></div></AppShell>
  if (workspace === "modules") return <ModuleSelectorPage />
  if (workspace === "module-choice") {
    // ?view=0..6: the selector with that many modules (beyond the four real ones, sample modules show the grid scaling).
    const extra = [{ key: "voz", label: "KIARA Voz", description: "Atendimento por telefone.", href: "/app/voz" }, { key: "video", label: "KIARA Vídeo", description: "Vídeos narrados.", href: "/app/video" }]
    const items = [...MODULES, ...extra].slice(0, Math.max(0, Math.min(6, Number(view) || 0)))
    return <div className="relative flex min-h-dvh flex-col items-center justify-center bg-[#07060d] p-4 sm:p-8"><ModuleChoice modules={items} /></div>
  }
  if (workspace === "fila") return <AppShell previewModule="/app/leads"><div className="mx-auto w-full max-w-6xl"><TodayQueue entries={previewEntries} /></div></AppShell>
  if (workspace === "empresa") return <AppShell previewModule="/app/leads"><div className="mx-auto w-full max-w-4xl"><CompanyWorkspace /></div></AppShell>
  if (workspace === "equipe") return <AppShell previewModule="/app/leads"><div className="mx-auto w-full max-w-4xl"><TeamWorkspace /></div></AppShell>
  if (workspace === "plano") return <AppShell previewModule="/app/leads"><div className="mx-auto w-full max-w-5xl"><PlanWorkspace /></div></AppShell>
  if (workspace === "resultados") return <AppShell previewModule="/app/leads"><div className="mx-auto w-full max-w-6xl"><ResultsPanel /></div></AppShell>
  if (workspace === "welcome") return <div className="min-h-dvh"><WelcomeTour userId={`preview-${view ?? "x"}`} modules={view === "client" ? ["leads"] : ["leads", "chat"]} /></div>
  if (workspace === "skeleton") return <AppShell previewModule="/app/leads"><PageSkeleton variant={(view as "list" | "board" | "detail" | "inbox" | "cards") ?? "list"} /></AppShell>
  if (workspace === "automation-flow") return <AutomationWorkspace />
  // KIARA Marketing screens; the browser check intercepts /api/marketing with sample data.
  if (workspace === "proposal") return <ProposalPage token={"x".repeat(32)} proposal={{ title: "Clareamento dental completo", lead: "Ana Paula", company: "Clínica Sorriso", sender: "Dra. Marina", intro: "Ana, como conversamos, montei a proposta para o clareamento antes do casamento em março. Inclui a avaliação e o acompanhamento até o resultado final.", items: [{ name: "Avaliação e limpeza", description: "Consulta inicial com profilaxia", price: "R$ 150,00" }, { name: "Clareamento a laser", description: "3 sessões de 1 hora", price: "R$ 900,00" }], conditions: "Em até 3x sem juros no cartão. Garantia de 30 dias.", closing: "Posso reservar sua primeira sessão para esta semana?" }} />
  if (workspace === "marketing-ads") return <AppShell previewModule="/app/marketing"><AdsPreview /></AppShell>
  if (workspace === "campaign") return <AppShell previewModule="/app/marketing"><CampaignPreview /></AppShell>
  if (workspace === "training") return <AppShell previewModule="/app/admin"><TrainingPreview /></AppShell>
  if (workspace === "broadcasts") return <AppShell previewModule="/app/whatsapp"><BroadcastsPreview /></AppShell>
  if (workspace === "marketing") return <AppShell previewModule="/app/marketing"><MarketingWorkspace view={view === "automation" ? "automation" : "posts"} /></AppShell>
  if (workspace === "marketing-integrations") return <AppShell previewModule="/app/marketing"><IntegrationsWorkspace /></AppShell>
  if (workspace === "marketing-reports") return <AppShell previewModule="/app/marketing">{view ? <ReportEditor reportId={view} /> : <ReportsWorkspace />}</AppShell>
  if (workspace === "marketing-approval") return <main className="min-h-dvh bg-background px-4 pt-8 sm:px-8"><div className="mx-auto max-w-3xl"><ApprovalPortal token={"x".repeat(43)} reports={[{ id: "r1", month: "2026-11" }]} initial={{ agency: "Agência Norte", client: "Padaria Sol", pending: view === "empty" ? [] : [
    { id: "00000000-0000-4000-8000-000000000001", title: "Carrossel promoção de Natal", kind: "post", channel: "Instagram", due_date: "2026-12-12", preview_url: "https://placehold.co/1080x1080.png", caption: "Natal é na Padaria Sol 🎄\nPanetone artesanal com 20% de desconto até dia 24.\nEncomende pelo WhatsApp!" },
    { id: "00000000-0000-4000-8000-000000000002", title: "Reels bastidores da fornada", kind: "reels", channel: "Instagram", due_date: "2026-12-15", preview_url: "https://drive.google.com/file/d/abc/view", caption: "Às 5h da manhã o forno já está quente." }],
    answered: [{ id: "f1", deliverable_id: "d0", decision: "changes", comment: "Trocar a foto por uma da fachada", author: "Marina", created_at: "2026-12-03T14:00:00Z", title: "Post horário de fim de ano", kind: "post" }] }} /></div></main>
  if (workspace === "guide") return <div className="min-h-dvh"><ModuleGuide userId="preview" previewPath={view ?? "/app/leads"} /></div>
  if (workspace === "attendance-home") return <AttendanceHome hasWhatsApp={view !== "no-whatsapp"} />
  if (workspace === "attendance-flow" && view) return <FlowEditor flowId={view} />
  if (workspace === "fx") return <FxPreview view={view} />
  if (workspace === "approvals") return <AppShell><ApprovalCenter preview={previewApprovals} /></AppShell>
  if (workspace === "lead-company") return <div className="kiara-lead-detail p-6"><LeadCompanyPanel leadId="preview" initialCompany={{ cnpj: "11222333000181", cnpj_formatted: "11.222.333/0001-81", legal_name: "CLINICA SORRISO ODONTOLOGIA LTDA", trade_name: "Clínica Sorriso", status: "ATIVA", active: true, opened_at: "2015-03-10", size: "DEMAIS", legal_nature: "Sociedade Empresária Limitada", main_activity: "Atividade odontológica", capital: 50000, city: "PORTO ALEGRE", state: "RS", simples: true, mei: false, partners: [{ name: "ANA SOUZA", role: "Sócio-Administrador" }], source: "brasilapi", cnpj_source: "website", fetched_at: "2026-11-13T12:00:00Z" }} initialFit={{ score: 82, grade: "A", label: "Prioridade alta", has_company_data: true, reasons: [{ points: 18, text: "WhatsApp público encontrado" }, { points: 16, text: "Sem site próprio: oportunidade clara" }, { points: 14, text: "230 avaliações no Google: negócio movimentado" }, { points: 10, text: "Empresa com 11 anos: negócio estabelecido" }, { points: 8, text: "Nota 4.8 no Google: clientes satisfeitos" }, { points: 8, text: "CNPJ ativo na Receita Federal" }] }} /></div>
  if (workspace === "launch-badge") return <div className="grid min-h-dvh place-items-center bg-[#07060d] p-8"><div className="flex w-64 flex-col items-center rounded-3xl border border-white/10 bg-black/40 p-8 text-center"><h2 className="mb-2 text-xl font-semibold">KIARA Chat</h2><p className="mb-8 text-sm text-muted-foreground">Conversa, voz e criação com IA.</p><LaunchBadge /><span className="text-sm">Ver novidade</span></div></div>
  if (workspace === "soon-whatsapp" || workspace === "soon-chat") return <ComingSoon module={workspace.slice(5) as "whatsapp" | "chat"} />
  if (workspace === "comecar") {
    const niches: Niche[] = ["Odontologia", "Estética e beleza", "Clínica e saúde", "Imobiliária e corretores", "Advocacia", "Contabilidade", "Academia e estúdio", "Oficina e autopeças", "Cursos e escolas", "Serviços para empresas", "Loja e varejo"].map((label, index) => ({ id: index ? `n${index}` : "odontologia", label, goal: index ? "quote" as const : "schedule" as const, payment_label: "", discover: [], handoff: "", care: "", examples: index ? [] : [["Avaliação", "R$ 100"], ["Limpeza", "R$ 180"], ["Clareamento", "a partir de R$ 900"]] as [string, string][] }))
    return <KiaraStart modules={["leads", "whatsapp", "marketing"]} preview={{ step: Number(view) || 1, niches, setup: Number(view) > 1 ? { niche: "odontologia" } : undefined, done: view === "done", calendar: { available: true, connected: false, email: "", connected_at: "" } }} />
  }
  if (workspace === "atendimento") {
    const niches: Niche[] = [
      { id: "odontologia", label: "Odontologia", goal: "schedule", payment_label: "Convênios e formas de pagamento", discover: ["Qual tratamento procura ou o que está incomodando", "Se tem dor ou é urgente", "Convênio ou particular", "Melhor dia e horário"], handoff: "Dor forte ou urgência, pedido de orçamento de tratamento completo, reclamação ou dúvida clínica.", care: "Siga o código de ética odontológico: não anuncie promoções nem descontos e não dê diagnóstico ou indique tratamento pelo WhatsApp; o caminho é a avaliação com o dentista.", examples: [["Avaliação", "R$ 100"], ["Limpeza", "R$ 180"], ["Clareamento", "a partir de R$ 900"]], actions: ["schedule"] },
      { id: "imobiliaria", label: "Imobiliária e corretores", goal: "visit", payment_label: "Financiamento, permuta e condições", discover: ["Comprar ou alugar", "Bairro ou região", "Faixa de preço"], handoff: "Pedido de proposta ou negociação.", care: "Valores são referência.", examples: [["Apartamento 2 quartos", "R$ 420 mil"]] },
      ...["Estética e beleza", "Clínica e saúde", "Advocacia", "Contabilidade", "Academia e estúdio", "Oficina e autopeças", "Cursos e escolas", "Serviços para empresas", "Loja e varejo"].map((label, index) => ({ id: `n${index}`, label, goal: "quote" as const, payment_label: "Formas de pagamento", discover: [], handoff: "", care: "", examples: [] as [string, string][] })),
    ]
    const setup = view === "empty" ? EMPTY_SETUP : { ...EMPTY_SETUP, niche: "odontologia", services: [{ name: "Avaliação", price: "R$ 100" }, { name: "Clareamento", price: "a partir de R$ 900" }, { name: "Implante", price: "" }], hours: "Seg. a sex., 8h às 18h" }
    const calendar = view === "agenda" ? { available: true, connected: true, email: "clinica.sorriso@gmail.com", connected_at: "2026-12-11T10:00:00Z" } : undefined
    return <WhatsAppSectionShell title="Seu negócio e preços" isAdmin><ServiceSetupWorkspace isAdmin preview={{ setup, niches, calendar }} /></WhatsAppSectionShell>
  }
  if (workspace === "kiara-command") return <AppShell><div className="p-8 text-sm text-muted-foreground">Tela de exemplo</div><KiaraCommand /></AppShell>
  if (workspace === "demo-site") return <DemoSitePage site={{ business: "Clínica Sorriso", headline: "Seu sorriso cuidado com atenção e carinho", subheadline: "Odontologia para toda a família no centro de Porto Alegre", about: "A Clínica Sorriso atende Porto Alegre com consultas de rotina, prevenção e tratamentos estéticos. Aqui você é recebido com calma e sai sabendo exatamente o que fazer.", services: [{ name: "Avaliação", description: "Consulta completa para entender o que seu sorriso precisa." }, { name: "Limpeza", description: "Remoção de tártaro e orientação de cuidados em casa." }, { name: "Clareamento", description: "Dentes mais brancos com acompanhamento profissional." }, { name: "Restaurações", description: "Correção de cáries com material da cor do dente." }], highlights: ["Atendimento com hora marcada", "Nota 4,8 no Google", "No centro da cidade"], cta: "Agendar avaliação", whatsapp: "5551988887777", phone: "(51) 98888-7777", address: "Rua dos Andradas, 1200 - Centro, Porto Alegre", city: "Porto Alegre - RS", rating: 4.8, reviews: 230, theme: "saude", seller: "Agência Boa Ideia" }} />
  if (workspace === "registros") {
    const at = new Date().toISOString()
    const items: ServiceRequest[] = view === "empty" || view === "none" ? [] : [
      { id: "r1", protocol: "A-48213", kind: "schedule", label: "Agendar horário", status: "open", thread_id: "c1", customer: "Joana Prado", summary: "", data: { service: "Limpeza", when: "quinta, 15h", name: "Joana Prado" }, created_at: at },
      { id: "r2", protocol: "P-20931", kind: "order", label: "Anotar pedido", status: "open", thread_id: "c2", customer: "Rui Campos", summary: "", data: { items: "2 pizzas grandes (calabresa e marguerita)", delivery: "entrega", address: "Rua das Flores, 120", name: "Rui Campos" }, created_at: at },
      { id: "r3", protocol: "C-77310", kind: "ticket", label: "Abrir chamado", status: "open", thread_id: "", customer: "Marta Silva", summary: "", data: { problem: "O aparelho parou de ligar dois dias depois do conserto", name: "Marta Silva" }, created_at: at },
    ]
    return <WhatsAppSectionShell title={<RequestsTitle preview={view === "none" ? [] : ["schedule", "order", "ticket"]} />} isAdmin><ServiceRequests preview={items} enabledPreview={view === "none" ? [] : ["schedule", "order", "ticket"]} /></WhatsAppSectionShell>
  }
  if (workspace === "rotinas") {
    const now = new Date().toISOString()
    const leadsFlow: ServerFlow = { id: "rotina-new-leads", name: "Leads novos", enabled: view !== "empty", version: 1, next_run_at: null, updatedAt: 0, edges: [],
      nodes: [{ id: "start", type: "trigger.schedule", x: 0, y: 0, config: { weekday: "1", time: "07:00" } }, { id: "hunt", type: "hunter.search", x: 0, y: 0, config: { query: "dentistas", location: "Campinas, SP", limit: 20 } }] }
    const flow = (kind: string, time: string): ServerFlow => ({ id: `rotina-${kind}`, name: kind, enabled: true, version: 1, next_run_at: null, updatedAt: 0, edges: [],
      nodes: [{ id: "start", type: "trigger.schedule", x: 0, y: 0, config: { time } }, { id: "drafts", type: "crm.drafts", x: 0, y: 0, config: { limit: 10 } }] })
    const ask = (id: string, lead: string, motivo: string, text: string, to: string) => ({ id, kind: "whatsapp", title: lead, status: "pending" as const, note: null, version: 1, flow_name: null,
      created_at: now, decided_at: null, payload: { lead, motivo, text, to } })
    const lead = (id: string, name: string, temperature: "hot" | "warm" | "cold", recommendation: string) => ({ id, stage: "contacted", next_action: null, version: 1, updated_at: now,
      qualification: { score: 70, temperature, recommendation }, consumer: { id, display_name: name, instagram_username: null } }) as unknown as PipelineEntry
    const entries = view === "empty" ? [] : [lead("1", "Sublime Pizzaria", "hot", "Pediu orçamento: responder hoje com valores."), lead("2", "Clínica Sorriso", "warm", "Quer saber prazos, mande um exemplo."), lead("3", "Auto Center Sul", "cold", "Disse que agora não é o momento.")]
    const ready = view === "empty" ? [] : [ask("a", "Padaria Pão Quente", "Follow-up", "Oi! A ideia para a Padaria Pão Quente leva um minuto para ler e não tem compromisso. Se não for o momento, me avisa que eu não insisto.", "51991530226"),
      ask("b", "Studio Bella", "Primeira mensagem", "Oi, tudo bem? Vi o Studio Bella no Google Maps com nota 4,9 e reparei que não aparece um site de vocês. Quer que eu te mostre como ficaria? Aqui é Eduardo.", "51998887766"),
      ask("c", "Contabilidade Alfa", "Retomar negociação", "Oi! Conseguiram olhar a proposta? Posso ajustar o que precisar.", "5132764240")]
    return <AppShell previewModule="/app/leads"><div className="mx-auto w-full max-w-5xl space-y-6"><header><h1 className="text-3xl font-medium tracking-tight">Rotinas</h1><p className="mt-1 text-sm text-muted-foreground">A Kiara prepara, você só aperta enviar.</p></header>
      <Routines entries={entries} hasWhatsApp preview={{ flows: view === "empty" ? [] : [leadsFlow, flow("follow-up", "09:00"), flow("first-contact", "11:00")], ready }} /></div></AppShell>
  }
  if (workspace === "simulador") return <SdrSimulator />
  if (workspace === "wa-official") return <div className="mx-auto w-full max-w-lg p-6"><WhatsAppOfficialPanel /></div>
  if (workspace === "wa-costs") return <div className="mx-auto w-full max-w-4xl p-6"><WhatsAppCostsPanel /></div>
  if (workspace === "presencial") return <AppShell previewModule="/app/leads"><div className="mx-auto w-full max-w-4xl space-y-6"><header className="mx-auto max-w-xl"><h1 className="text-3xl font-medium tracking-tight">Contato presencial</h1><p className="mt-1 text-sm text-muted-foreground">Conheceu alguém numa feira, visita ou reunião? Fotografe o cartão: a Kiara salva o contato e prepara a mensagem no WhatsApp.</p></header><PresencialCapture /></div></AppShell>
  if (workspace === "whatsapp") return <WhatsAppInbox conversations={view === "empty" ? [] : previewConversations} canSend isAdmin={view !== "client"} />
  if (workspace === "automation") return <WhatsAppSectionShell title="Follow-ups"><WhatsAppWebWorkspace entries={previewEntries} /></WhatsAppSectionShell>
  const content = workspace === "hunter" ? <HunterClient />
    : workspace === "contacts" ? <InboxHub entries={previewEntries} prospectError="" initialView={view ?? "contacts"} initialContactId="" />
      : <WhatsAppWebWorkspace entries={[]} />
  return <AppShell previewModule={workspace === "hunter" || workspace === "contacts" ? "/app/leads" : undefined}>{content}</AppShell>
}
