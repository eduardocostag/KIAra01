import type { Metadata } from "next"
import Link from "next/link"
import { Contact, LegalPage } from "@/components/marketing/legal-page"

export const metadata: Metadata = { title: "Termos de Uso", description: "As regras para usar a Kiara." }

export default function TermsPage() {
  return <LegalPage title="Termos de Uso" updated="7 de dezembro de 2026">
    <p>Ao criar uma conta ou usar a Kiara (kiaraleads.com.br), você concorda com estes termos e com a <Link href="/privacidade" className="text-primary underline underline-offset-2">Política de Privacidade</Link>. Se usar em nome de uma empresa, declara ter poderes para isso.</p>

    <h2>1. O serviço</h2>
    <p>A Kiara é uma plataforma com inteligência artificial para encontrar clientes, organizar o CRM, atender no WhatsApp e cuidar do marketing da própria empresa (posts, vídeos, agendamento e publicação nas redes que o assinante conectar). Os recursos disponíveis dependem do plano contratado.</p>

    <h2>2. Sua conta</h2>
    <ul>
      <li>Mantenha o seu login seguro; você responde pelo que for feito na sua conta.</li>
      <li>As informações do cadastro devem ser verdadeiras.</li>
      <li>Você deve ter 18 anos ou mais.</li>
    </ul>

    <h2>3. Uso permitido</h2>
    <p>Você se compromete a não usar a Kiara para:</p>
    <ul>
      <li>enviar spam, mensagens a quem pediu para não receber ou conteúdo enganoso;</li>
      <li>publicar conteúdo ilegal, ofensivo, que viole direitos de terceiros (incluindo direitos autorais e de imagem) ou as regras das redes sociais;</li>
      <li>tratar dados pessoais sem base legal ou contra a LGPD;</li>
      <li>tentar acessar dados de outras empresas, burlar a segurança ou sobrecarregar a plataforma.</li>
    </ul>

    <h2>4. Redes sociais e integrações</h2>
    <ul>
      <li>Ao conectar WhatsApp, Instagram, Facebook, TikTok ou Google Ads, você autoriza a Kiara a agir nessas contas apenas para o que você pedir: responder, publicar ou ler resultados.</li>
      <li>Publicações saem na data e com a visibilidade que você escolher. Você é responsável pelo conteúdo publicado e por seguir as regras de cada plataforma, incluindo as do TikTok (Termos de Serviço, Diretrizes da Comunidade e Confirmação de Uso de Música).</li>
      <li>Essas plataformas são de terceiros e podem mudar, limitar ou suspender recursos sem aviso; a Kiara não responde por essas decisões.</li>
      <li>Você pode desconectar qualquer integração a qualquer momento.</li>
    </ul>

    <h2>5. Conteúdo gerado por IA</h2>
    <p>Textos, imagens e vídeos criados pela IA são sugestões. Revise antes de publicar: a IA pode errar. O conteúdo que você cria ou publica pela Kiara é seu.</p>

    <h2>6. Pagamento e cancelamento</h2>
    <p>Os valores e condições do plano são informados na contratação. Você pode cancelar quando quiser; o acesso segue até o fim do período já pago. Após o cancelamento, os dados são tratados como descrito na Política de Privacidade.</p>

    <h2>7. Disponibilidade e responsabilidade</h2>
    <p>Trabalhamos para manter a Kiara no ar e segura, mas o serviço é oferecido como está, sem garantia de funcionamento ininterrupto ou de resultados comerciais. Na extensão permitida pela lei, a responsabilidade da Kiara fica limitada ao valor pago nos 12 meses anteriores ao fato.</p>

    <h2>8. Suspensão</h2>
    <p>Podemos suspender ou encerrar contas que violem estes termos ou a lei, avisando sempre que possível.</p>

    <h2>9. Mudanças e foro</h2>
    <p>Podemos atualizar estes termos; mudanças importantes serão avisadas na plataforma. Vale a lei brasileira. Dúvidas: <Contact />.</p>
  </LegalPage>
}
