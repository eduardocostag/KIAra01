/**
 * "Como funciona" guides, one per module, for someone opening the module for the first time.
 * Plain words for the client: what each area does, how to use it and where to click.
 */
export type GuideStep = {
  icon: string
  title: string
  text: string
  points: string[]
  action?: { label: string; href: string }
}
export type ModuleGuide = { id: string; module: string; title: string; intro: string; steps: GuideStep[]; start: { label: string; href: string } }

export const guides: Record<string, ModuleGuide> = {
  leads: {
    id: "leads", module: "KIARA Leads", title: "Como funciona o KIARA Leads",
    intro: "Aqui a Kiara encontra empresas que combinam com o seu negócio, confere os contatos e organiza tudo até virar cliente.",
    steps: [
      {
        icon: "Search", title: "1. Buscar leads", text: "Descreva quem você procura em palavras comuns. A Kiara pesquisa no Google Maps e na web e confere cada contato.",
        points: ["Ex.: \"dentistas em Lajeado\" ou \"academias em Estrela, Teutônia\" (várias cidades de uma vez).",
          "Use os filtros \"sem site\", \"com WhatsApp\" ou \"com site\" para achar quem precisa de você.",
          "Empresas que você já encontrou não se repetem nas próximas buscas."],
        action: { label: "Fazer uma busca", href: "/app/hunter" },
      },
      {
        icon: "ScanLine", title: "2. Presencial", text: "Conheceu alguém numa feira, visita ou loja? Fotografe o cartão, o crachá ou a fachada.",
        points: ["A Kiara lê os dados, confere a empresa no Google e cria o lead no CRM.",
          "Já sai com a primeira mensagem de WhatsApp pronta para você enviar."],
        action: { label: "Abrir o Presencial", href: "/app/presencial" },
      },
      {
        icon: "ListChecks", title: "3. Fila de hoje", text: "Todo dia a Kiara diz quem abordar primeiro e prepara a mensagem.",
        points: ["Toque em WhatsApp para abrir a conversa com a mensagem pronta.",
          "Depois de enviar, marque \"Enviei\": o contato avança no funil e o próximo follow-up já fica agendado."],
        action: { label: "Ver a fila de hoje", href: "/app/fila" },
      },
      {
        icon: "UsersRound", title: "4. Contatos e funil", text: "Todos os leads, do primeiro contato ao fechamento.",
        points: ["Arraste entre as etapas: Novo, Em contato, Qualificado, Oportunidade, Ganho.",
          "Abra um lead para ver dados da empresa, responsável, notas e histórico."],
        action: { label: "Abrir os contatos", href: "/app/pipeline" },
      },
      {
        icon: "Building2", title: "5. Minha empresa", text: "Conte o que você vende e como quer se apresentar. É assim que a Kiara escreve no seu tom.",
        points: ["Preencha o que você oferece, para quem e o seu nome nas mensagens.",
          "Quanto mais completo, melhores as abordagens."],
        action: { label: "Preencher minha empresa", href: "/app/empresa" },
      },
    ],
    start: { label: "Buscar meus primeiros leads", href: "/app/hunter" },
  },
  whatsapp: {
    id: "whatsapp", module: "KIARA WhatsApp", title: "Como funciona o KIARA WhatsApp",
    intro: "Conecte o WhatsApp oficial da Meta e a Kiara organiza as conversas, entende cada cliente e responde por você, gastando o mínimo com a Meta.",
    steps: [
      {
        icon: "Cable", title: "1. Conectar o WhatsApp oficial", text: "Pela API oficial da Meta, na sua própria conta: sem risco de bloqueio.",
        points: ["Abra Conexão: cada passo tem um botão que leva direto à página certa da Meta (app, número, pagamento e token).",
          "No fim, cole 4 dados e a Kiara liga o recebimento das mensagens e ativa o número sozinha.",
          "A Meta cobra direto de você, por mensagem. Em Custos da Meta você vê quanto pagou e quanto a Kiara economizou."],
      },
      {
        icon: "SlidersHorizontal", title: "2. Configurar atendimento", text: "Diga o seu ramo, serviços, preços, horários e quando chamar uma pessoa.",
        points: ["Escolha o seu nicho: a Kiara já sabe as perguntas certas e completa o que faltar.",
          "Tudo o que você escrever aqui vale para as respostas da IA."],
        action: { label: "Configurar atendimento", href: "/app/whatsapp/atendimento" },
      },
      {
        icon: "Workflow", title: "3. IA que responde", text: "Em Automação você liga a IA e escolhe como ela trabalha.",
        points: ["Modo aprovação: a IA prepara a resposta e você aprova antes de sair.",
          "Modo automático: a IA responde sozinha e chama você quando o cliente está pronto, pede uma pessoa ou pergunta algo que ela não sabe.",
          "Quem pede para parar nunca mais recebe mensagem."],
        action: { label: "Abrir Automação", href: "/app/whatsapp/automacao" },
      },
      {
        icon: "Inbox", title: "4. Conversas", text: "Todas as conversas num só lugar, com temperatura e próximo passo de cada cliente.",
        points: ["Responda por aqui ou pelo celular.",
          "\"Assumir conversa\" para a IA naquele cliente; \"Retomar IA\" devolve para ela."],
        action: { label: "Ver conversas", href: "/app/whatsapp" },
      },
    ],
    start: { label: "Configurar atendimento", href: "/app/whatsapp/atendimento" },
  },
  automation: {
    id: "automation", module: "KIARA Automation", title: "Como funciona o KIARA Automation",
    intro: "Atendimento automático no WhatsApp com menus, coleta de dados e IA, e rotinas que fazem o CRM andar sozinho.",
    steps: [
      {
        icon: "MessagesSquare", title: "1. Fluxos de atendimento", text: "Monte o caminho da conversa com blocos, como um mapa.",
        points: ["Comece por um modelo: Suporte N1 e N2, Clínica, Atendimento geral com IA ou Triagem por assunto.",
          "Clique em \"Adicionar bloco\" e ligue a bolinha da direita de um bloco ao próximo.",
          "Clique num bloco para editar o texto, as opções e as variáveis como {{contato.primeiro_nome}} e {{protocolo}}."],
        action: { label: "Ver os modelos", href: "/app/atendimento" },
      },
      {
        icon: "Blocks", title: "2. Os blocos", text: "Cada bloco faz uma coisa na conversa.",
        points: ["Menu: opções que viram botões ou lista para tocar no WhatsApp oficial.",
          "Coletar dado: pede nome, e-mail, telefone, CPF, data… e confere antes de seguir.",
          "IA responde: conversa usando o conhecimento da sua empresa e chama a equipe quando não souber.",
          "Transferir: manda para a fila certa (N1, N2, Financeiro, Recepção) com os dados já coletados."],
      },
      {
        icon: "Play", title: "3. Teste antes de ligar", text: "O botão Testar abre uma conversa de mentira: você faz o papel do cliente.",
        points: ["O bloco em que a conversa está fica destacado no mapa.",
          "Nada é enviado nem salvo. Quando estiver bom, ligue a chave Ativo."],
      },
      {
        icon: "Clock3", title: "4. Filas e horários", text: "Cadastre as filas da sua equipe e o horário de atendimento humano.",
        points: ["O bloco \"Horário de atendimento\" usa esse horário para separar o caminho de dentro e fora do expediente.",
          "A IA e os menus funcionam 24 horas."],
        action: { label: "Filas e horários", href: "/app/atendimento#filas" },
      },
      {
        icon: "Headset", title: "5. Quando transfere", text: "O fluxo para naquela conversa e a sua equipe assume.",
        points: ["A equipe recebe um aviso na Central de aprovações com protocolo e dados do cliente.",
          "A conversa aparece em Atendimentos e na Caixa de entrada do KIARA WhatsApp. \"Retomar IA\" devolve ao fluxo."],
        action: { label: "Ver atendimentos", href: "/app/atendimento#atendimentos" },
      },
      {
        icon: "ListChecks", title: "6. Rotinas do CRM", text: "Tarefas que rodam sozinhas no horário que você escolher.",
        points: ["Resumo diário do CRM, primeira mensagem para leads novos, follow-up de quem não respondeu e retomada de negociações paradas.",
          "Toda mensagem preparada vai para a Central de aprovações antes de sair."],
        action: { label: "Abrir Rotinas do CRM", href: "/app/automation" },
      },
    ],
    start: { label: "Criar meu primeiro fluxo", href: "/app/atendimento" },
  },
  marketing: {
    id: "marketing", module: "KIARA Marketing", title: "Como funciona o KIARA Marketing",
    intro: "Feito para agências: todos os clientes, o que você entrega para cada um e o que precisa de atenção hoje.",
    steps: [
      {
        icon: "Building2", title: "1. Carteira de clientes", text: "Cadastre cada cliente da agência com o valor mensal, o que você cuida e a data de renovação.",
        points: ["Marque o status: Implantação, Ativo, Em risco, Pausado ou Encerrado.",
          "A Kiara soma a receita mensal só dos clientes que você ainda atende e cobra.",
          "Clientes com renovação nos próximos 30 dias aparecem na visão geral."],
        action: { label: "Abrir clientes", href: "/app/marketing/clientes" },
      },
      {
        icon: "ListChecks", title: "2. Entregas", text: "Posts, reels, campanhas, anúncios e relatórios com prazo e responsável.",
        points: ["Cada entrega anda pelas etapas: A fazer, Produção, Aprovação do cliente, Aprovado e Publicado.",
          "O que passou do prazo fica em vermelho, e o cliente com atraso é marcado na carteira.",
          "Calendário com IA: escolha o cliente, o mês e quantos posts por semana; a Kiara escreve título, legenda e briefing de cada post para você revisar.",
          "Na etapa Aprovação do cliente, a peça aparece no link de aprovação do cliente (Clientes → Aprovação)."],
        action: { label: "Abrir entregas", href: "/app/marketing/entregas" },
      },
      {
        icon: "FileBarChart", title: "3. Relatório mensal", text: "Um relatório por cliente por mês, montado pela Kiara.",
        points: ["A Kiara junta as entregas do mês, os atrasos e as aprovações do cliente e escreve o resumo, os destaques e os próximos passos.",
          "Você preenche alcance, seguidores, leads e anúncios (a Kiara não inventa números) e revisa o texto.",
          "Publique para o cliente ver no link de aprovação, ou salve em PDF para enviar."],
        action: { label: "Abrir relatórios", href: "/app/marketing/relatorios" },
      },
      {
        icon: "Cable", title: "4. Integrações e publicação automática", text: "A Kiara posta no Instagram e no Facebook e acompanha o Google Ads de cada cliente.",
        points: ["Em Integrações, conecte uma vez a Meta da agência (token permanente de usuário do sistema) e o Google Ads (projeto Google Cloud da agência). O passo a passo está na própria tela.",
          "Em Clientes → Automação, escolha o Instagram, a Página e a conta de anúncios de cada cliente.",
          "Na entrega, envie a foto ou o vídeo, marque o dia e a hora e onde publicar. Se o cliente aprova antes, a peça só sai depois do OK no link de aprovação.",
          "Os anúncios são pagos pelo cliente direto ao Google. A Kiara mostra investimento e resultados, pausa campanhas e muda o orçamento diário."],
        action: { label: "Abrir integrações", href: "/app/marketing/integracoes" },
      },
      {
        icon: "Workflow", title: "5. Piloto automático e plano de marketing", text: "Tudo no automático, com você no controle.",
        points: ["Plano de marketing com IA para cada cliente: público, posicionamento, pilares, canais, metas e verba sugerida.",
          "Ligado o piloto automático, todo mês a Kiara monta o calendário seguindo o plano, escreve as legendas, cria as artes, manda para aprovação e publica no horário.",
          "No dia 1º, ela deixa pronto o rascunho do relatório do mês anterior, já com os números do Google Ads.",
          "Opcional: conecte a Meta AI (Muse) em Integrações para os textos serem escritos por ela."],
        action: { label: "Abrir clientes", href: "/app/marketing/clientes" },
      },
      {
        icon: "Sparkles", title: "6. Visão geral", text: "O resumo do dia da agência.",
        points: ["Receita mensal, ticket médio, clientes em risco e renovações próximas.",
          "Entregas atrasadas, da semana e esperando aprovação do cliente."],
        action: { label: "Ver a visão geral", href: "/app/marketing" },
      },
    ],
    start: { label: "Cadastrar o primeiro cliente", href: "/app/marketing/clientes" },
  },
  chat: {
    id: "chat", module: "KIARA Chat", title: "Como funciona o KIARA Chat",
    intro: "Converse com a Kiara para planejar, escrever, analisar arquivos e criar imagens e vídeos.",
    steps: [
      {
        icon: "MessageCircle", title: "1. Converse", text: "Peça em palavras comuns, como faria com uma pessoa.",
        points: ["Anexe planilhas, PDFs ou contratos para a Kiara ler e resumir.", "Use o microfone para falar em vez de digitar."],
      },
      {
        icon: "Sparkles", title: "2. Crie", text: "Imagens, vídeos curtos narrados e textos para redes sociais.",
        points: ["Escolha o modo no seletor acima da caixa de mensagem.", "Vídeos levam alguns minutos e ficam salvos na conversa."],
      },
    ],
    start: { label: "Começar uma conversa", href: "/app/chat" },
  },
}

/** Which guide belongs to a page (Atendimento pages are part of KIARA Automation). */
export function guideForPath(pathname: string): ModuleGuide | null {
  const under = (path: string) => pathname === `/app/${path}` || pathname.startsWith(`/app/${path}/`)
  if (under("chat")) return guides.chat
  if (under("automation") || under("atendimento")) return guides.automation
  if (under("whatsapp") || under("inbox")) return guides.whatsapp
  if (under("marketing")) return guides.marketing
  return ["leads", "hunter", "pipeline", "fila", "presencial", "empresa", "followups"].some(under) ? guides.leads : null
}
