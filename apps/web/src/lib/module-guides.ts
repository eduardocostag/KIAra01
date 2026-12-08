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
        points: ["Toque em Conectar WhatsApp: cada passo tem um botão que leva direto à página certa da Meta (app, número, pagamento e token).",
          "No fim, cole 4 dados e a Kiara liga o recebimento das mensagens e ativa o número sozinha.",
          "A Meta cobra direto de você, por mensagem. Na tela de conexão, em Quanto a Meta cobra, você vê quanto pagou e quanto a Kiara economizou."],
      },
      {
        icon: "SlidersHorizontal", title: "2. Seu negócio", text: "Diga o seu ramo, serviços, preços, horários e quando chamar uma pessoa.",
        points: ["Escolha o seu nicho: a Kiara já sabe as perguntas certas e completa o que faltar.",
          "Tudo o que você escrever aqui vale para as respostas da IA."],
        action: { label: "Seu negócio", href: "/app/whatsapp/atendimento" },
      },
      {
        icon: "Workflow", title: "3. IA que responde", text: "Em Follow-ups você liga a IA e escolhe como ela trabalha.",
        points: ["Modo aprovação: a IA prepara a resposta e você aprova antes de sair.",
          "Modo automático: a IA responde sozinha e chama você quando o cliente está pronto, pede uma pessoa ou pergunta algo que ela não sabe.",
          "Quem pede para parar nunca mais recebe mensagem."],
        action: { label: "Abrir Follow-ups", href: "/app/whatsapp/automacao" },
      },
      {
        icon: "Inbox", title: "4. Conversas", text: "Todas as conversas num só lugar, com temperatura e próximo passo de cada cliente.",
        points: ["Responda por aqui ou pelo celular.",
          "\"Assumir conversa\" para a IA naquele cliente; \"Retomar IA\" devolve para ela."],
        action: { label: "Ver conversas", href: "/app/whatsapp" },
      },
    ],
    start: { label: "Seu negócio", href: "/app/whatsapp/atendimento" },
  },
  automation: {
    id: "automation", module: "KIARA WhatsApp", title: "Como funciona o atendimento automático",
    intro: "A Kiara atende no WhatsApp com menus, coleta de dados e IA, e passa para a sua equipe quando precisa.",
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
        icon: "ListChecks", title: "6. Rotinas", text: "Ligue o que a Kiara faz por você todo dia.",
        points: ["Follow-up de quem não respondeu, primeira mensagem para leads novos e retomada de negociações paradas.",
          "Mostra o que a Kiara entendeu das respostas no WhatsApp e prepara mensagens para seus clientes. Você revisa e envia."],
        action: { label: "Abrir Rotinas", href: "/app/automation" },
      },
    ],
    start: { label: "Criar meu primeiro fluxo", href: "/app/atendimento" },
  },
  marketing: {
    id: "marketing", module: "KIARA Marketing", title: "Como funciona o KIARA Marketing",
    intro: "O marketing da sua empresa no automático: a Kiara planeja os posts da sua marca, escreve as legendas, cria as artes e publica (ou avisa você na hora de postar).",
    steps: [
      {
        icon: "Building2", title: "1. Sua marca", text: "Conte para a Kiara quem é a sua empresa.",
        points: ["Em Automação, preencha o segmento, os objetivos e o tom de voz.",
          "A Kiara usa isso em tudo que cria: calendário, legendas, artes, plano e relatório."],
        action: { label: "Abrir Automação", href: "/app/marketing/automacao" },
      },
      {
        icon: "ListChecks", title: "2. Posts", text: "O calendário de conteúdo da sua marca.",
        points: ["Calendário com IA: escolha o mês e quantos posts por semana; a Kiara escreve título, legenda e briefing de cada post para você revisar.",
          "Cada post anda pelas etapas: Ideia, Produção, Para revisar, Aprovado e Publicado.",
          "Envie a foto ou o vídeo, marque o dia e a hora e onde publicar."],
        action: { label: "Abrir Posts", href: "/app/marketing/posts" },
      },
      {
        icon: "Workflow", title: "3. Piloto automático", text: "Tudo no automático, com você no controle.",
        points: ["Plano de marketing com IA: público, posicionamento, pilares, canais, metas e verba sugerida.",
          "Ligado o piloto automático, todo mês a Kiara monta o calendário seguindo o plano, escreve as legendas, cria as artes e cuida da publicação no horário.",
          "Se quiser revisar antes, marque a opção: o post só sai depois que você aprovar."],
        action: { label: "Abrir Automação", href: "/app/marketing/automacao" },
      },
      {
        icon: "Cable", title: "4. Publicação", text: "Sem precisar de nenhuma conexão com a Meta.",
        points: ["No horário, o post aparece como Pronto para postar e chega um aviso no seu celular: um toque abre o Instagram ou o Facebook com a arte, e a legenda já fica copiada.",
          "Opcional: conecte o Facebook e o Instagram da empresa em Integrações para a Kiara postar sozinha.",
          "Com a Meta conectada, a Kiara mede cada post, aprende o que funciona e sugere anúncios que levam ao seu WhatsApp. Você aprova o valor."],
        action: { label: "Abrir integrações", href: "/app/marketing/integracoes" },
      },
      {
        icon: "FileBarChart", title: "5. Relatório mensal", text: "Um resumo do seu marketing todo mês.",
        points: ["A Kiara junta os posts do mês, o alcance, os seguidores e os resultados dos anúncios e escreve o resumo, os destaques e os próximos passos.",
          "Você pode completar alcance, seguidores e leads (a Kiara não inventa números) e salvar em PDF."],
        action: { label: "Abrir relatórios", href: "/app/marketing/relatorios" },
      },
    ],
    start: { label: "Configurar minha marca", href: "/app/marketing/automacao" },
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
    start: { label: "Ver os fluxos", href: "/app/atendimento" },
  },
}

/** Which guide belongs to a page (automatic service is part of KIARA WhatsApp, CRM routines of KIARA Leads). */
export function guideForPath(pathname: string): ModuleGuide | null {
  const under = (path: string) => pathname === `/app/${path}` || pathname.startsWith(`/app/${path}/`)
  if (under("chat")) return guides.chat
  if (under("atendimento")) return guides.automation
  if (under("whatsapp") || under("inbox")) return guides.whatsapp
  if (under("marketing")) return guides.marketing
  return ["leads", "hunter", "pipeline", "fila", "presencial", "empresa", "followups", "automation"].some(under) ? guides.leads : null
}
