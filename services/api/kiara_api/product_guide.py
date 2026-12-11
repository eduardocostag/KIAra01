"""What Kiara knows about her own platform: where each thing is and what she can do there.

One source for the written chat (when someone asks about the platform) and for "Peça para a Kiara" (so she can
explain and point to the right screen). Keep it short, current and in the words the client sees on the screen.
"""
from __future__ import annotations

# (module, screen path, what it does). Paths are the ones in the app menu.
GUIDE: tuple[tuple[str, str, str], ...] = (
    ("Leads", "/app/leads", "Visão geral: resultados, chance de fechar cada negociação, previsão de vendas do mês e "
     "relatório de ganhos e perdas com o motivo de cada venda perdida."),
    ("Leads", "/app/hunter", "Buscar leads: nicho e várias cidades numa busca, sem repetir empresas; confere telefone, "
     "WhatsApp, responsável e audita o site (celular, Google, velocidade, HTTPS)."),
    ("Leads", "/app/fila", "Fila de hoje: quem abordar, acompanhar ou retomar primeiro."),
    ("Leads", "/app/pipeline", "Contatos (CRM): funil com etapas, notas, próxima ação, proposta e site demonstração com "
     "aviso quando o lead abre."),
    ("Leads", "/app/automation", "Rotinas: Leads novos toda semana (a Kiara busca sozinha o nicho e a cidade escolhidos, no dia "
     "marcado; os leads verificados entram no CRM e chega um aviso), além de primeira mensagem, follow-ups, retomadas e "
     "pedido de avaliação preparados para aprovar."),
    ("Leads", "/app/aprovacoes", "Central de aprovações: tudo que a Kiara preparou e espera um toque para enviar."),
    ("Leads", "/app/presencial", "Presencial: foto do cartão, crachá ou fachada vira lead no CRM com a primeira mensagem."),
    ("WhatsApp", "/app/whatsapp", "Conexão do WhatsApp oficial (Meta): conectar em um clique quando disponível, ou passo a passo."),
    ("WhatsApp", "/app/inbox", "Caixa de entrada: WhatsApp, Direct do Instagram e Messenger do Facebook juntos, em abas por canal; filtros sem resposta, adiadas e resolvidas; busca nas mensagens; janela de 24 h da Meta; a mesma pessoa em canais diferentes fica num contato só (Detalhes → É a mesma pessoa?). Para ligar o Direct e o Messenger: aba Instagram ou Facebook → Ligar Instagram e Facebook."),
    ("WhatsApp", "/app/atendimento", "Atendimento automático: fluxos com menu, coleta de dados, IA e transferência; simulador."),
    ("WhatsApp", "/app/whatsapp/automacao", "Follow-ups e Kiara Closer: modo da Kiara (aprovar ou automático), canais onde ela responde (Direct, Messenger), follow-up "
     "e a Closer, que negocia com o lead pronto para comprar, manda a proposta com link e avisa quando ele abre."),
    ("WhatsApp", "/app/whatsapp/registros", "Agendamentos, pedidos ou chamados que a Kiara registrou. Só aparece no menu o que combina com o nicho do cliente e o que ele ligou em Configurações › Atendimento; sem nicho escolhido, não aparece."),
    ("WhatsApp", "/app/whatsapp/custos", "Custos da Meta e economia do mês."),
    ("WhatsApp", "/app/whatsapp/campanhas", "Campanhas: uma mensagem aprovada pela Meta para um grupo de contatos (por etapa do funil), "
                                          "com relatório de entregues, lidas e respostas; quem responde cai na conversa."),
    ("Marketing", "/app/marketing", "Posts: piloto automático (Ajustar: posts por semana, horário, revisar antes de sair; "
     "Contas: onde publicar); calendário com Mês com IA e datas comemorativas; em cada post "
     "Escrever com IA (legenda) e a arte; publicação sozinha no horário, ou aviso no celular para postar em um toque, ou "
     "Agendar o mês no Meta Business Suite; O que funcionou mostra o que deu resultado e vira anúncio para o WhatsApp."),
    ("Marketing", "/app/marketing/campanha", "Campanha completa: uma frase e a verba viram estratégia, legendas, artes e "
     "anúncios no Instagram, Facebook e Google Ads, com plano de mídia e revisão, aprovados de uma vez."),
    ("Marketing", "/app/marketing/anuncios", "Anúncios: tráfego pago com objetivo (conversas no WhatsApp, Direct, visitas "
     "ao site ou alcance), verba do mês, leads dos anúncios, o que a Kiara fez e aprendeu; com o piloto ligado ela move "
     "a verba entre anúncios e troca o criativo cansado, sem passar da verba aprovada."),
    ("Marketing", "/app/marketing/integracoes", "Integrações: Instagram e Facebook (publicar e anunciar), TikTok (publicar vídeos) e Google Ads."),
    ("Configurações", "/app/settings", "Configurações → Minha empresa: nicho, serviços e preços, conhecimento da empresa "
     "e O que a Kiara pode fazer (agendar, anotar pedido, abrir chamado). Em Atendimento, com Agendar ligado, Conectar "
     "Google Agenda: a Kiara oferece só horários livres da agenda (dias, horário e duração escolhidos) e marca sozinha, "
     "ou só oferece e a equipe confirma. Conexões: WhatsApp, Google Agenda, Instagram e Facebook, TikTok e Google Ads em "
     "uma lista, cada um com um botão."),
    ("Configurações", "/app/comecar", "Configure sua Kiara em 2 minutos (Ficha rápida, também no início e em Atendimento): 5 "
     "passos (empresa e cidade; nicho e o que a Kiara faz no WhatsApp; serviços, preços, horário e jeito de falar; empresas "
     "que quer como clientes; o que espera dela) e a Kiara configura atendimento, empresa e a busca semanal de leads."),
)

ABILITIES = (
    "Peça para a Kiara (botão da esfera no canto, ou Ctrl+K): o dono pede em uma frase e ela consulta e faz no sistema; "
    "o que envia algo a alguém de fora ou muda configurações espera um toque em Confirmar.",
    "No WhatsApp ela entende texto, áudio e fotos, espera a pessoa terminar de escrever, qualifica, responde no tom da "
    "empresa e chama a equipe quando faz sentido.",
    "Ela só faz as ações ligadas em Configurações; o nicho define o que já vem ligado.",
)


def guide_text(modules: set[str] | None = None) -> str:
    """The guide as short lines; `modules` (leads, whatsapp, marketing) keeps only what the account has."""
    allowed = {"Leads": "leads", "WhatsApp": "whatsapp", "Marketing": "marketing"}
    lines = [f"- {name}: {path} - {text}" for name, path, text in GUIDE
             if modules is None or allowed.get(name) is None or allowed[name] in modules]
    return "\n".join(lines + [f"- {item}" for item in ABILITIES])
