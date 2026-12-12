# Vídeos da Kiara para o TikTok

Onze vídeos verticais (1080×1920) de 20 a 35 segundos. Cada um abre com uma frase de impacto, mostra
telas reais do app no celular e é narrado pela Kiara, que aparece como a esfera de partículas. As
legendas acendem palavra por palavra. Os dados mostrados nas telas são fictícios.

| Vídeo | Gancho | Mostra |
|-------|--------|--------|
| 01-pare-de-cacar-cliente | "Para de perder horas caçando cliente no Google." | Busca de leads, ficha da empresa, primeira mensagem |
| 02-cartao-de-visita | "Sabe aquele cartão de visita esquecido na gaveta?" | Foto do cartão → contato no CRM → mensagem |
| 03-whatsapp-as-23h | "Onze da noite. Um cliente pergunta o preço…" | Atendimento automático no WhatsApp |
| 04-cliente-esquecido | "Quantas vendas você perdeu por não dar retorno?" | Funil, fila do dia, follow-up |
| 05-eu-sou-a-kiara | "Oi, eu sou a Kiara. Em 30 segundos…" | Resumo dos módulos |
| 06-anuncios-ao-vivo | "Olha isso: meus especialistas montando um anúncio no Google sozinhos." | Kiara Ads: cursores preenchendo a campanha ao vivo |
| 07-quem-vende-site | "Você vende site? Seu próximo cliente ainda não tem um." | Busca de empresas sem site, ficha, abordagem |
| 08-120-clientes | "Já parou pra pensar? 120 clientes mudam sua vida." | Conta 120 × R$ 180 e como achar os clientes |
| 09-campanha-numa-frase | "Uma frase. Uma campanha inteira." | Campanha completa: posts, artes e anúncios |
| 10-whatsapp-campanhas | "Mandou promoção no WhatsApp e não sabe quem leu?" | Campanhas no WhatsApp com entregues, lidas e respostas |
| 11-piloto-de-trafego | "Seu anúncio queima dinheiro enquanto você dorme?" | Piloto de tráfego com regras e limite de verba |

Os arquivos prontos ficam em `out/`.

## Texto para postar (descrição + hashtags)

- **01:** Você ainda procura cliente um por um? A Kiara encontra, confere o contato e escreve a primeira mensagem. 👉 link na bio
  `#vendas #prospeccao #empreendedorismo #pequenasempresas #inteligenciaartificial #marketingdigital`
- **02:** Cartão de visita não é enfeite de gaveta. Tira a foto e a Kiara faz o resto. 👉 link na bio
  `#networking #vendas #empreendedor #feiradenegocios #crm #ia`
- **03:** Seu cliente manda mensagem às 23h. Quem responde? 👀 👉 link na bio
  `#whatsappbusiness #atendimento #vendas #automacao #empreendedorismo #ia`
- **04:** Quanto você já perdeu por esquecer de dar retorno? A Kiara monta sua fila do dia. 👉 link na bio
  `#followup #vendas #crm #produtividade #empreendedor #ia`
- **05:** Prazer, Kiara. Sua equipe comercial com IA. 👉 link na bio
  `#inteligenciaartificial #vendas #negocios #startup #empreendedorismo #crm`
- **06:** Cada cursor é um especialista da Kiara montando seu anúncio no Google, na sua frente. Você só aperta Publicar. 👉 link na bio
  `#googleads #trafegopago #anuncios #marketingdigital #automacao #ia`
- **07:** Vende site? A Kiara acha empresas que ainda não têm, com telefone conferido e a primeira mensagem pronta. 👉 link na bio
  `#webdesign #criacaodesites #freelancer #prospeccao #vendas #ia`
- **08:** 120 clientes × R$ 180 = R$ 21.600 por mês. A conta é fácil. Achar os 120 a Kiara faz com você. 👉 link na bio
  `#empreendedorismo #rendaextra #vendas #prospeccao #negocios #ia`
- **09:** Escreve uma frase e recebe posts, artes e anúncios prontos pra aprovar. 👉 link na bio
  `#marketingdigital #socialmedia #instagram #pequenasempresas #conteudo #ia`
- **10:** Promoção no WhatsApp com tudo medido: entregues, lidas e quem respondeu. 👉 link na bio
  `#whatsappbusiness #whatsappmarketing #vendas #promocao #crm #ia`
- **11:** Seu anúncio no piloto: pausa o que fica caro e nunca passa da sua verba. 👉 link na bio
  `#trafegopago #metaads #facebookads #instagramads #gestaodetrafego #ia`

Dicas: poste um por dia, entre 11h e 13h ou 18h e 21h; fixe o 05 no perfil; responda os comentários
nos primeiros 30 minutos; coloque kiaraleads.com.br na bio.

## Como regerar

Com o site em modo de desenvolvimento rodando (`apps/web`: `npx next dev -p 3100`):

```powershell
.venv\Scripts\python.exe marketing\tiktok\capture.py              # telas do celular → screens/
.venv\Scripts\python.exe marketing\tiktok\make.py                 # todos os vídeos → out/
.venv\Scripts\python.exe marketing\tiktok\make.py 03-whatsapp-as-23h --preview 1 5 12   # só quadros de conferência
```

- **Mudar a fala:** edite `videos/<nome>/script.json` (`text` é a legenda e a fala; `words` são as palavras grandes do gancho).
- **Visual da Kiara:** `kiara_particles.js` (esfera de partículas desenhada quadro a quadro) e `template.html`
  (cópia do modelo do Kiara Video Studio, com a Kiara nova).
- A narração usa o serviço de voz do Microsoft Edge (o texto do roteiro é enviado a ele).
