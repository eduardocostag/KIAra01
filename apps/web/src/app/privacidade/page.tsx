import type { Metadata } from "next"
import { Contact, LegalPage } from "@/components/marketing/legal-page"

export const metadata: Metadata = { title: "Política de Privacidade", description: "Como a Kiara trata os dados das empresas que usam a plataforma e dos seus contatos." }

export default function PrivacyPage() {
  return <LegalPage title="Política de Privacidade" updated="12 de dezembro de 2026">
    <p>Esta política explica quais dados a Kiara (kiaraleads.com.br) trata, para quê, com quem compartilha e como você exerce os seus direitos, de acordo com a Lei Geral de Proteção de Dados (Lei 13.709/2018, LGPD).</p>

    <h2>1. Quem somos e o papel de cada um</h2>
    <p>A Kiara é uma plataforma de prospecção, atendimento, CRM e marketing com inteligência artificial usada por empresas (os “assinantes”).</p>
    <ul>
      <li>Para os dados da conta do assinante (nome, e-mail, uso da plataforma), a Kiara é <b>controladora</b>.</li>
      <li>Para os dados que o assinante coloca na plataforma sobre os clientes e contatos dele (leads, conversas, cartões de visita), o assinante é o controlador e a Kiara atua como <b>operadora</b>, tratando esses dados só para prestar o serviço.</li>
    </ul>

    <h2>2. Dados que tratamos</h2>
    <ul>
      <li><b>Conta:</b> nome, e-mail, empresa, senha (guardada de forma irreversível) e preferências.</li>
      <li><b>Conteúdo do assinante:</b> contatos e leads, mensagens de atendimento, fotos de cartões, posts, vídeos, legendas e relatórios.</li>
      <li><b>Dados públicos de empresas:</b> informações que estão abertas na internet (por exemplo, perfis comerciais, sites e dados cadastrais públicos), usados para encontrar e qualificar leads.</li>
      <li><b>Contas conectadas:</b> quando o assinante conecta WhatsApp, Instagram, Facebook, TikTok ou Google Ads, guardamos as chaves de acesso que essas plataformas entregam, criptografadas, e os dados básicos do perfil (como o nome de exibição).</li>
      <li><b>Uso técnico:</b> registros de acesso, endereço IP e dados do navegador, para segurança e para corrigir falhas.</li>
    </ul>

    <h2>3. Para que usamos</h2>
    <ul>
      <li>Prestar o serviço contratado: encontrar leads, organizar o CRM, responder no WhatsApp, criar e publicar posts e vídeos e gerar relatórios.</li>
      <li>Publicar nas redes sociais <b>somente</b> o que o assinante criou, aprovou ou agendou, na conta que ele mesmo conectou.</li>
      <li>Manter a plataforma segura, prevenir abusos e cumprir obrigações legais.</li>
      <li>Avisar o assinante sobre a conta e o serviço.</li>
    </ul>
    <p>Bases legais: execução de contrato, legítimo interesse (segurança e melhoria do serviço, sempre com o mínimo de dados), cumprimento de obrigação legal e consentimento quando exigido.</p>

    <h2>4. Redes sociais conectadas (TikTok, Instagram, Facebook)</h2>
    <ul>
      <li>A conexão é feita pelo login oficial de cada plataforma. A Kiara nunca vê nem guarda a sua senha.</li>
      <li>Com o TikTok, usamos apenas as permissões de ler o perfil básico (nome de exibição) e de publicar vídeos. Não lemos mensagens, seguidores nem vídeos de outras pessoas.</li>
      <li>Quem decide quem pode ver cada vídeo é o assinante, nas configurações da conexão.</li>
      <li>Você pode desconectar a qualquer momento em Marketing → Integrações; as chaves de acesso são apagadas na hora. Também é possível remover o acesso pelas configurações da própria rede social.</li>
    </ul>

    <h2>5. Extensão Kiara Ads (Google Chrome)</h2>
    <ul>
      <li>A extensão Kiara Ads é opcional. Ela preenche, no navegador do próprio assinante, as campanhas de anúncios que ele aprovou na Kiara, no Google Ads e no Gerenciador de Anúncios da Meta.</li>
      <li>Ela funciona só nas páginas de anúncios (ads.google.com, adsmanager.facebook.com e business.facebook.com) e na própria Kiara. Não lê outras abas, histórico, senhas nem mensagens.</li>
      <li>Para saber onde preencher, ela envia à Kiara apenas os rótulos e valores dos campos do formulário de anúncios aberto. O que é digitado vem da campanha aprovada. A extensão usa a sessão que o assinante já tem no navegador e a Kiara não recebe nem guarda login, senha ou cookies do Google ou do Facebook.</li>
      <li>Ela nunca clica em Publicar nem abre telas de pagamento ou faturamento: quem publica é o assinante.</li>
      <li>Para aprender a preencher sozinha, a Kiara guarda só o nome que o Google ou a Meta dão a cada campo (por exemplo, “Orçamento diário”), sem nenhum dado do assinante ou dos seus clientes.</li>
      <li>Você pode pausar ou parar a qualquer momento pelo painel da extensão, e removê-la em chrome://extensions.</li>
    </ul>

    <h2>6. Com quem compartilhamos</h2>
    <p>Não vendemos dados. Compartilhamos apenas com fornecedores necessários para o serviço funcionar, sob contrato e com o mínimo necessário:</p>
    <ul>
      <li>hospedagem e banco de dados em nuvem;</li>
      <li>provedores de inteligência artificial que processam textos, áudios e imagens para gerar respostas e conteúdos;</li>
      <li>as plataformas que o próprio assinante conecta (Meta, TikTok, Google), para executar o que ele pediu;</li>
      <li>autoridades, quando houver obrigação legal.</li>
    </ul>
    <p>Alguns desses fornecedores podem estar fora do Brasil; nesses casos seguimos as garantias de transferência internacional previstas na LGPD.</p>

    <h2>7. Segurança e retenção</h2>
    <p>Usamos conexão criptografada, chaves de acesso guardadas com criptografia, separação dos dados de cada empresa e acesso interno restrito. Guardamos os dados enquanto a conta estiver ativa; após o cancelamento, os dados do assinante são apagados ou anonimizados em até 90 dias, exceto o que a lei mandar manter.</p>

    <h2>8. Seus direitos</h2>
    <p>Você pode pedir confirmação do tratamento, acesso, correção, anonimização, portabilidade, eliminação, informação sobre compartilhamento e revogação do consentimento (art. 18 da LGPD). Se você é contato de um assinante, também pode falar diretamente com a empresa que tem os seus dados. Para exercer os seus direitos, use <Contact />.</p>

    <h2>9. Cookies</h2>
    <p>Usamos apenas cookies necessários para manter você conectado e a plataforma funcionando. Não usamos cookies de publicidade.</p>

    <h2>10. Crianças</h2>
    <p>A Kiara é um serviço para empresas e não se destina a menores de 18 anos.</p>

    <h2>11. Mudanças</h2>
    <p>Podemos atualizar esta política. Mudanças importantes serão avisadas dentro da plataforma. Dúvidas: <Contact />.</p>
  </LegalPage>
}
