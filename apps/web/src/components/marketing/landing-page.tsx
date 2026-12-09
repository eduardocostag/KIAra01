import Link from "next/link"
import Image from "next/image"
import { ArrowRight, BellRing, Building2, CalendarClock, Check, CheckCheck, GraduationCap, Hand, Headset, LayoutGrid, LifeBuoy, ListChecks, Megaphone, MessageCircle, Plug, ScanLine, Search, ShieldCheck, SlidersHorizontal, Sparkles, Stethoscope, Store, UserCheck } from "lucide-react"
import { KiaraBrand } from "@/components/brand/kiara-brand"
import { Button } from "@/components/ui/button"
import { CommandOrb, CtaOrb, HeroScene, MobileStickyCta, Reveal, SwipeRail, TiltCard, WordRotator } from "./landing-interactive"
import { CampaignPreview, FlowPreview, LeadsPreview, PipelinePreview, PresencialPreview, WhatsAppPreview } from "./module-previews"
import { AttendanceShowcase } from "./attendance-showcase"
import styles from "./landing.module.css"

const channels = ["Busca por nicho e cidade", "Auditoria do site do lead", "Site demonstração", "Cartão de visita", "CRM com funil", "Follow-ups", "WhatsApp oficial", "Áudio e fotos", "Agendamentos e pedidos", "Campanha completa", "Anúncios", "Peça em uma frase"]

const modules = [
  { icon: Search, tone: "#38bdf8", eyebrow: "Caça de leads", title: "Encontre clientes na internet.", copy: "Diga o nicho e as cidades. A Kiara encontra os negócios, confere telefone e responsável e ainda analisa o site de cada um para você chegar com o argumento certo.", bullets: ["Várias cidades numa busca, sem repetir empresas", "Auditoria do site: celular, Google e velocidade", "Site demonstração com a marca do lead, e aviso quando ele abre"], preview: LeadsPreview },
  { icon: ScanLine, tone: "#f472b6", eyebrow: "Presencial", title: "Cartão de visita vira venda.", copy: "Numa feira, visita ou reunião, fotografe o cartão, o crachá ou a fachada. A Kiara lê os dados, encontra a empresa e prepara a primeira mensagem citando o encontro.", bullets: ["Leitura do cartão em segundos", "Empresa, CNPJ e sócios encontrados sozinhos", "Mensagem pronta no seu WhatsApp com um toque"], preview: PresencialPreview },
  { icon: LayoutGrid, tone: "#facc15", eyebrow: "CRM", title: "Nenhum lead esquecido.", copy: "Todo contato entra no funil com a próxima ação. A fila de hoje mostra quem abordar, quem acompanhar e quais negociações estão paradas.", bullets: ["Funil com etapas e prioridade de cada lead", "Proposta pronta com seus serviços e preços", "Rotina diária: prioridades e follow-ups para você aprovar"], preview: PipelinePreview },
  { icon: MessageCircle, tone: "#34d399", eyebrow: "WhatsApp", title: "A Kiara continua a conversa.", copy: "Ela entende texto, áudio e fotos, espera o cliente terminar de escrever e responde uma vez só, no tom da sua empresa. Quando a venda esquenta, chama você.", bullets: ["Agenda horários, anota pedidos e abre chamados com protocolo", "Caixa de entrada com sem resposta, adiadas e resolvidas", "Aviso na hora se a conexão com a Meta cair"], preview: WhatsAppPreview },
  { icon: Headset, tone: "#7dd3fc", eyebrow: "Atendimento automático", title: "Seu WhatsApp atende 24 horas.", copy: "Monte o atendimento com blocos: menu, coleta de dados, respostas da IA com o conhecimento da sua empresa e transferência para a fila certa da equipe.", bullets: ["Modelos prontos: suporte N1 e N2, clínicas, triagem por IA", "Protocolo, dados validados e horário de atendimento", "Teste num simulador antes de ligar"], preview: FlowPreview },
  { icon: Megaphone, tone: "#fb923c", eyebrow: "Marketing", title: "Uma frase vira campanha.", copy: "Escreva o que quer divulgar. A equipe da Kiara monta estratégia, legendas, artes e anúncio, confere tudo com as regras do seu negócio e entrega para você aprovar uma vez só.", bullets: ["Posts no calendário, publicados no Instagram e Facebook", "Anúncios que levam ao WhatsApp, com custo acompanhado", "Pausa sozinha o que ficou caro; o resto você aprova"], preview: CampaignPreview },
]

const useCases = [
  { icon: LifeBuoy, title: "Suporte N1 e N2", copy: "A IA resolve as dúvidas simples com a sua base de conhecimento e passa para o N2 o que precisa de técnico, com protocolo e resumo." },
  { icon: Stethoscope, title: "Clínicas e consultórios", copy: "Horário marcado com nome, serviço e dia, com protocolo; valores e convênios respondidos na hora; a recepção só confirma." },
  { icon: Store, title: "Comércio e serviços", copy: "Pedidos anotados com produtos, quantidade e entrega; preços e endereço respondidos em segundos; fora do expediente, o cliente é avisado." },
  { icon: GraduationCap, title: "Escolas e cursos", copy: "Matrículas, turmas e valores com triagem por assunto: secretaria, financeiro ou coordenação, sem menu longo." },
]

const capabilities = [
  { icon: Search, tone: "#38bdf8", title: "Encontrar clientes", items: ["Busca por nicho e várias cidades de uma vez", "Nunca repete empresas que você já encontrou", "Auditoria do site: celular, Google, velocidade e HTTPS", "Site demonstração para mandar na abordagem"] },
  { icon: ScanLine, tone: "#f472b6", title: "Captar pessoalmente", items: ["Foto do cartão, do crachá ou da fachada", "Empresa conferida no Google e na Receita", "Lead no CRM com a primeira mensagem pronta"] },
  { icon: ListChecks, tone: "#facc15", title: "Organizar e vender", items: ["Fila de hoje com quem abordar primeiro", "Funil com etapas, notas e histórico", "Proposta com seus serviços e preços", "Follow-ups agendados sozinhos"] },
  { icon: MessageCircle, tone: "#34d399", title: "Atender no WhatsApp", items: ["Entende texto, áudio e fotos", "Agenda, anota pedidos e abre chamados com protocolo", "Fluxos com menus, filas N1 e N2 e simulador", "Caixa de entrada organizada e busca nas mensagens"] },
  { icon: Megaphone, tone: "#fb923c", title: "Divulgar a empresa", items: ["Campanha completa a partir de uma frase", "Posts com arte, legenda e calendário", "Anúncios no Instagram e Facebook que levam ao WhatsApp", "Relatório do mês com o que funcionou"] },
  { icon: Sparkles, tone: "#c4b5fd", title: "Trabalhar por você", items: ["Peça em uma frase e ela faz no sistema", "Só faz o que você ligou em Configurações", "WhatsApp, Instagram e Google Ads conectados em um clique", "API oficial da Meta, sem risco de bloqueio"] },
]

const demo = [
  ["Fotografe o cartão", "Ou o crachá do evento. A Kiara lê nome, cargo, empresa, telefones, e-mail e redes."],
  ["Confira em segundos", "Celular com WhatsApp primeiro, empresa e sócios já preenchidos."],
  ["Envie a mensagem pronta", "A Kiara escreve citando onde vocês se conheceram. Um toque abre o seu WhatsApp."],
  ["Acompanhe no CRM", "O contato entra no funil com follow-up agendado. Quando ele responde, a Kiara continua."],
]

const steps = [
  ["Encontre.", "Busque por nicho e cidade, fotografe o cartão de quem você conheceu ou atraia com campanhas e anúncios."],
  ["Atenda.", "A Kiara escreve a mensagem certa, atende no WhatsApp com fluxos e IA e registra agendamentos e pedidos."],
  ["Venda.", "O CRM organiza o funil, os follow-ups e as prioridades do dia. Você pede em uma frase e ela faz."],
]

const asks = ["Quais leads devo chamar hoje?", "Cria um site demo para a Clínica Sorriso", "O que está sem resposta no WhatsApp?", "Monta uma campanha de Natal", "Passa a Pizzaria Bella para negociação"]

const control = [
  { icon: SlidersHorizontal, label: "Você define o que ela pode fazer" },
  { icon: Hand, label: "Você confirma o que sai para fora" },
  { icon: ShieldCheck, label: "API oficial da Meta" },
  { icon: UserCheck, label: "Dados de fontes públicas" },
]

const segments = ["agências", "clínicas", "suporte técnico", "imobiliárias", "escolas", "representantes", "lojas", "consultorias"]

const questions = [
  ["Preciso instalar alguma coisa?", "Não. A Kiara funciona no navegador do computador e do celular. WhatsApp, Instagram, Facebook e Google Ads se conectam com um clique: a janela oficial abre, você escolhe a conta e a Kiara faz o resto."],
  ["O que é o Peça para a Kiara?", "Um botão em todas as telas. Você escreve o que quer, como \"quais leads devo chamar hoje?\" ou \"cria um site demo para esse lead\", e ela consulta e faz no sistema. O que envia algo a alguém de fora espera um toque seu em Confirmar."],
  ["O que a Kiara pode fazer sozinha?", "O que você deixar. Em Configurações você liga ou desliga cada ação, como agendar horário, anotar pedido e abrir chamado. O seu nicho já vem com o que costuma servir, e ela nunca confirma algo que só a sua equipe pode garantir."],
  ["De onde vêm os dados dos leads?", "De informações públicas das próprias empresas, conferidas pela Kiara antes de chegar até você. A análise do site usa só o que qualquer visitante vê."],
  ["Como funciona o Presencial?", "Você fotografa o cartão de visita ou o crachá. A Kiara lê os dados, encontra a empresa, salva no CRM e escreve a primeira mensagem. Você revisa e envia do seu WhatsApp."],
  ["A Kiara envia mensagens sozinha?", "A primeira mensagem para um lead sai sempre do seu WhatsApp, com a sua revisão. Depois que o cliente responde, a Kiara só responde sozinha se você ativar, dentro dos horários e limites que definir."],
  ["Como funciona a campanha completa?", "Você escreve o que quer divulgar. A estrategista, a redatora, a designer, o gestor de tráfego e a revisora da Kiara montam a campanha, e você aprova tudo de uma vez. As peças entram no calendário nos dias marcados."],
  ["Quanto custa a Meta?", "A Meta cobra direto de você, no seu cartão, por mensagem, e dá 1.000 respostas grátis por mês. A Kiara responde dentro da janela grátis de 24 horas, junta mensagens, faz o follow-up antes de a janela fechar e evita modelos de marketing, que são cerca de 9 vezes mais caros."],
  ["A IA pode inventar uma resposta?", "Ela responde só com o que você cadastrou sobre a sua empresa e não inventa preço, prazo nem desconto. Quando a resposta não está lá, ou o cliente pede uma pessoa, ela transfere para a sua equipe."],
]

export function LandingPage() {
  return (
    <div className="marketing-shell min-h-svh overflow-hidden bg-background text-foreground">
      <a href="#conteudo" className="skip-link">Pular para o conteúdo</a>
      <div className="marketing-backdrop-effects" aria-hidden="true"><i className="backdrop-orbit orbit-a" /><i className="backdrop-orbit orbit-b" /><i className="backdrop-glow glow-a" /><i className="backdrop-glow glow-b" /></div>
      <header className="marketing-header sticky top-0 z-40 border-b border-white/8 bg-[#0d0c16]/78 backdrop-blur-2xl">
        <nav aria-label="Navegação principal" className="mx-auto flex h-[70px] max-w-[1320px] items-center gap-6 px-5 sm:px-8">
          <Link href="/" className="rounded-xl focus-visible:outline-offset-4" aria-label="Kiara, início"><KiaraBrand inverse /></Link>
          <div className="ml-auto hidden items-center gap-7 md:flex">
            <Link href="#modulos" className="marketing-nav-link">Plataforma</Link><Link href="#peca" className="marketing-nav-link">Peça para a Kiara</Link><Link href="#atendimento" className="marketing-nav-link">Atendimento</Link><Link href="#demonstracao" className="marketing-nav-link">Demonstração</Link><Link href="#como-funciona" className="marketing-nav-link">Como funciona</Link><Link href="#duvidas" className="marketing-nav-link">Dúvidas</Link>
          </div>
          <div className="ml-auto flex items-center gap-1.5 md:ml-3">
            <Button asChild variant="ghost" className="h-10 px-3 text-white/72 hover:bg-white/8 hover:text-white"><Link href="/sign-in">Entrar</Link></Button>
            <Button asChild className="h-10 rounded-[10px] px-4 shadow-[0_8px_28px_rgb(111_76_255/.18)]"><Link href="/sign-up">Criar conta <ArrowRight aria-hidden="true" /></Link></Button>
          </div>
        </nav>
      </header>

      <main id="conteudo">
        <section className="marketing-reference-hero relative mx-auto grid max-w-[1440px] items-center gap-10 overflow-hidden gap-y-2 px-5 pb-12 pt-6 sm:px-8 sm:pt-16 md:gap-y-10 lg:grid-cols-[.9fr_1.1fr] lg:pb-20">
          <Image src="/images/kiara-hero-ai.png" alt="" fill priority sizes="100vw" className="marketing-hero-art" />
          <div className="marketing-hero-shade" aria-hidden="true" />
          <div className="relative z-10 max-w-[560px]">
            <p className="eyebrow marketing-hero-eyebrow"><span className="marketing-live-dot" aria-hidden="true" /><span className="hidden md:inline">Prospecção, atendimento, CRM e marketing com IA</span><span className="md:hidden">Leads · WhatsApp · CRM · marketing</span></p>
            <h1 className="hero-display mt-5 text-balance text-white">A IA que encontra clientes e <span className="marketing-hero-accent">transforma em vendas.</span></h1>
            <p className="mt-6 max-w-[520px] text-pretty text-base leading-7 text-white/60">A Kiara encontra leads, atende no WhatsApp 24 horas, agenda e anota pedidos, divulga sua empresa e acompanha cada negociação até a venda. Você pede em uma frase, ela faz.</p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row"><Button asChild size="lg" className="marketing-shine h-12 rounded-xl px-6 shadow-[0_16px_45px_rgb(91_54_199/.3)]"><Link href="/sign-up">Começar agora <ArrowRight aria-hidden="true" /></Link></Button><Button asChild size="lg" variant="outline" className="h-12 rounded-xl border-white/12 bg-white/[.025] px-6 text-white hover:bg-white/7 hover:text-white"><Link href="#modulos">Conhecer a plataforma</Link></Button></div>
            <div className="mt-7 grid max-w-[460px] grid-cols-2 gap-x-5 gap-y-2 text-xs text-white/50">{["Leads com site analisado", "Atendimento 24h com protocolo", "Campanha completa em uma frase", "Conexões em um clique"].map((item) => <span key={item} className="flex items-center gap-1.5"><Check className="size-3.5 text-primary" />{item}</span>)}</div>
          </div>
          <div className="relative z-10 order-first md:order-none"><HeroScene /></div>
        </section>

        <div className="border-y border-white/8 bg-white/[.015] py-5"><div className={styles.marquee}><div className={styles.marqueeTrack}>{[...channels, ...channels].map((item, index) => <span key={`${item}-${index}`} aria-hidden={index >= channels.length}>{item}</span>)}</div></div></div>

        <section id="peca" className="mx-auto max-w-[1100px] px-5 pt-14 sm:px-8 sm:pt-24">
          <Reveal className="mx-auto mb-10 max-w-2xl text-center"><p className="eyebrow">Peça para a Kiara</p><h2 className="mt-3 text-balance text-4xl font-semibold leading-[1.05] tracking-[-.045em] text-white sm:text-5xl">Você pede em uma frase. Ela faz.</h2><p className="mt-4 text-sm leading-6 text-white/50 sm:text-base">De qualquer tela, um toque na esfera. A Kiara consulta seus leads, conversas e campanhas, executa e conta o que fez. O que sai para fora espera a sua confirmação.</p></Reveal>
          <Reveal delay={120}><div className={styles.command} role="img" aria-label="Exemplo: a Kiara recebe um pedido, consulta o CRM, cria o site demonstração e pede confirmação para enviar">
            <div className={styles.commandAsk}><CommandOrb />Cria um site demo para a Clínica Sorriso e manda para ela<kbd>Enter</kbd></div>
            <ul className={styles.commandSteps}>
              <li className={styles.commandStep}><Check aria-hidden="true" />Encontrou a Clínica Sorriso no CRM</li>
              <li className={styles.commandStep}><Check aria-hidden="true" />Montou o site demonstração com a marca dela</li>
              <li className={styles.commandStep}><Check aria-hidden="true" />Escreveu a mensagem citando o site atual lento no celular</li>
            </ul>
            <div className={styles.commandSay}>Pronto! O site demo está no ar e a mensagem está escrita. Envio para o WhatsApp da clínica?<br /><span className={styles.commandConfirm}>Confirmar envio</span></div>
          </div></Reveal>
          <Reveal delay={200} className="mt-8 text-center"><div className={styles.chips}>{asks.map((ask) => <span key={ask} className={styles.chip}><Sparkles aria-hidden="true" />{ask}</span>)}</div></Reveal>
        </section>

        <section id="modulos" className="mx-auto max-w-[1320px] px-5 pb-4 pt-14 sm:px-8 sm:py-24">
          <Reveal className="mx-auto max-w-2xl text-center"><p className="eyebrow">Do primeiro contato à venda</p><h2 className="mt-3 text-balance text-4xl font-semibold leading-[1.05] tracking-[-.045em] text-white sm:text-5xl">Todo cliente, de qualquer lugar, no mesmo funil.</h2><p className="mt-4 text-sm leading-6 text-white/50 sm:text-base">Leads da internet, contatos feitos pessoalmente e quem chega pelas suas campanhas caem no mesmo CRM, com a mesma inteligência cuidando de cada conversa.</p><p className="mt-3 text-xs font-medium text-primary md:hidden">Deslize para ver tudo →</p></Reveal>
          <div className="mt-9 sm:mt-12"><SwipeRail labels={modules.map((module) => module.eyebrow)}>{modules.map(({ icon: Icon, tone, eyebrow, title, copy, bullets, preview: Preview }, index) => <Reveal key={eyebrow} delay={(index % 2) * 120} className="h-full">
            <TiltCard>
              <Preview />
              <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[.14em]" style={{ color: tone }}><Icon className="size-4" aria-hidden="true" />{eyebrow}</p>
              <h3 className="mt-3 text-2xl font-semibold tracking-[-.03em] text-white">{title}</h3>
              <p className="mt-3 text-sm leading-6 text-white/52">{copy}</p>
              <ul className="mt-4 space-y-2">{bullets.map((item) => <li key={item} className="flex items-start gap-2 text-sm text-white/72"><Check className="mt-0.5 size-4 shrink-0" style={{ color: tone }} />{item}</li>)}</ul>
            </TiltCard>
          </Reveal>)}</SwipeRail></div>
        </section>

        <section id="atendimento" className="mx-auto max-w-[1200px] px-5 py-14 sm:px-8 sm:py-24">
          <Reveal className="mx-auto mb-10 max-w-2xl text-center sm:mb-14"><p className="eyebrow">Atendimento automático</p><h2 className="mt-3 text-balance text-4xl font-semibold leading-[1.05] tracking-[-.045em] text-white sm:text-5xl">Seu cliente atendido na hora, até de madrugada.</h2><p className="mt-4 text-sm leading-6 text-white/50 sm:text-base">Você desenha o caminho da conversa. A Kiara segue o fluxo, entende o que o cliente precisa e só chama sua equipe quando faz sentido, com tudo anotado.</p></Reveal>
          <Reveal><AttendanceShowcase /></Reveal>
          <Reveal delay={120} className="mt-12"><div className={styles.useCases}>{useCases.map(({ icon: Icon, title, copy }) => <article key={title} className={styles.useCase}><Icon aria-hidden="true" /><h3>{title}</h3><p>{copy}</p></article>)}</div></Reveal>
          <Reveal delay={200} className="mt-8 text-center"><div className={styles.chips}>{[{ icon: CheckCheck, label: "Protocolo em cada atendimento" }, { icon: BellRing, label: "Equipe avisada com os dados" }, { icon: Building2, label: "Responde com o conhecimento da sua empresa" }, { icon: CalendarClock, label: "Agenda e anota pedidos" }, { icon: Plug, label: "Conecta em um clique" }].map(({ icon: Icon, label }) => <span key={label} className={styles.chip}><Icon aria-hidden="true" />{label}</span>)}</div></Reveal>
        </section>

        <section id="recursos" className="mx-auto max-w-[1320px] px-5 py-14 sm:px-8 sm:py-24">
          <Reveal className="mx-auto mb-10 max-w-2xl text-center"><p className="eyebrow">Tudo o que a Kiara faz</p><h2 className="mt-3 text-balance text-4xl font-semibold leading-[1.05] tracking-[-.045em] text-white sm:text-5xl">Uma equipe comercial e de marketing, num só lugar.</h2></Reveal>
          <div className={styles.features}>{capabilities.map(({ icon: Icon, tone, title, items }, index) => <Reveal key={title} delay={(index % 3) * 100} className="h-full"><article className={`${styles.featureGroup} h-full`} style={{ "--tone": tone } as React.CSSProperties}>
            <header><span><Icon aria-hidden="true" /></span><h3>{title}</h3></header>
            <ul>{items.map((item) => <li key={item}><Check aria-hidden="true" />{item}</li>)}</ul>
          </article></Reveal>)}</div>
        </section>

        <section id="demonstracao" className="mx-auto max-w-[1100px] px-5 py-14 sm:px-8 sm:py-24">
          <Reveal className="mx-auto mb-10 max-w-2xl text-center sm:mb-14"><p className="eyebrow">Veja funcionando</p><h2 className="mt-3 text-balance text-4xl font-semibold leading-[1.05] tracking-[-.045em] text-white sm:text-5xl">Conheceu alguém? Em 1 minuto vira conversa.</h2><p className="mt-4 text-sm leading-6 text-white/50 sm:text-base">O cartão que ia para a gaveta vira contato no CRM e mensagem no WhatsApp, ali mesmo na feira.</p></Reveal>
          <div className={styles.demo}>
            <Reveal><div className={styles.phone}><video poster="/videos/kiara-presencial-demo.jpg" autoPlay muted loop playsInline preload="metadata" aria-label="Demonstração: um cartão de visita fotografado vira contato no CRM e mensagem pronta no WhatsApp"><source src="/videos/kiara-presencial-demo.webm" type="video/webm" /><source src="/videos/kiara-presencial-demo.mp4" type="video/mp4" /></video></div><p className="mt-3 text-center text-xs text-white/35">Demonstração com dados fictícios</p></Reveal>
            <Reveal delay={150}><ol className={styles.demoSteps}>{demo.map(([title, copy], index) => <li key={title} className={styles.demoStep}><b>{index + 1}</b><div><h3>{title}</h3><p>{copy}</p></div></li>)}</ol>
              <Button asChild size="lg" className="mt-8 h-12 rounded-xl px-6"><Link href="/sign-up">Quero testar <ArrowRight aria-hidden="true" /></Link></Button></Reveal>
          </div>
        </section>

        <section id="como-funciona" className="mx-auto max-w-[1100px] px-5 py-14 sm:px-8 sm:py-28">
          <Reveal className="relative">
            <p className="eyebrow mb-7 md:hidden">Como funciona</p>
            <div className={styles.timeline}>
              <span className={styles.timelineTrack} aria-hidden="true"><span className={styles.timelineFill} /></span>
              {steps.map(([title, copy], index) => <div key={title} className={styles.timelineStep}><span className={styles.timelineDot}>{index + 1}</span><h3>{title}</h3><p>{copy}</p></div>)}
            </div>
          </Reveal>
        </section>

        <section className="border-y border-white/8 bg-white/[.015] px-5 py-14 text-center sm:px-8 sm:py-28">
          <Reveal><h2 className={`${styles.statement} text-white`}>Você aprova.<br /><span>A Kiara executa.</span></h2></Reveal>
          <Reveal delay={150} className="mt-8 sm:mt-10"><div className={styles.chips}>{control.map(({ icon: Icon, label }) => <span key={label} className={styles.chip}><Icon aria-hidden="true" />{label}</span>)}</div></Reveal>
        </section>

        <section id="segmentos" className="px-5 py-14 text-center sm:px-8 sm:py-28">
          <Reveal><h2 className="text-balance text-4xl font-semibold tracking-[-.045em] text-white sm:text-6xl">Feita para <WordRotator words={segments} /></h2><p className="mx-auto mt-5 max-w-md text-sm leading-6 text-white/45 sm:text-base">A mesma Kiara, ajustada à sua oferta e ao seu público.</p></Reveal>
        </section>

        <section id="duvidas" className="mx-auto max-w-[760px] px-5 pb-14 sm:px-8 sm:pb-28">
          <Reveal><h2 className="mb-6 text-center text-2xl font-semibold tracking-[-.03em] text-white">Dúvidas frequentes</h2><div className={styles.faq}>{questions.map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}</div></Reveal>
        </section>

        <section id="cta-final" className={styles.cta}>
          <Reveal className="relative">
            <CtaOrb />
            <h2 className="mx-auto max-w-2xl text-balance text-4xl font-semibold tracking-[-.045em] text-white sm:text-6xl">Coloque a Kiara para trabalhar com você.</h2>
            <Button asChild size="lg" className="mt-9 h-12 rounded-xl px-7 shadow-[0_16px_45px_rgb(91_54_199/.35)]"><Link href="/sign-up">Criar minha conta <ArrowRight /></Link></Button>
          </Reveal>
        </section>
      </main>

      <MobileStickyCta>
        <span className="min-w-0 flex-1 text-[13px] leading-tight text-white/75"><strong className="block text-sm text-white">Teste a Kiara</strong>Comece em poucos minutos</span>
        <Button asChild className="marketing-shine h-11 shrink-0 rounded-xl px-4"><Link href="/sign-up">Criar conta <ArrowRight aria-hidden="true" /></Link></Button>
      </MobileStickyCta>

      <footer className="border-t border-white/8"><div className="mx-auto flex max-w-[1320px] items-center gap-4 px-5 pb-24 pt-6 md:py-6 text-xs text-white/35 sm:px-8"><KiaraBrand inverse /><Link href="/privacidade" className="-my-2 ml-auto px-2 py-2 hover:text-white">Privacidade</Link><Link href="/termos" className="-my-2 px-2 py-2 hover:text-white">Termos</Link><Link href="/sign-in" className="-my-2 px-2 py-2 hover:text-white">Entrar</Link></div></footer>
    </div>
  )
}
