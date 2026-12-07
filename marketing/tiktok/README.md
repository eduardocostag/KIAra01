# Vídeos da Kiara para o TikTok

Cinco vídeos verticais (1080×1920) de 20 a 35 segundos. Cada um abre com uma frase de impacto, mostra
telas reais do app no celular e é narrado pela Kiara, que aparece como a esfera de partículas. As
legendas acendem palavra por palavra. Os dados mostrados nas telas são fictícios.

| Vídeo | Gancho | Mostra |
|-------|--------|--------|
| 01-pare-de-cacar-cliente | "Para de perder horas caçando cliente no Google." | Busca de leads, ficha da empresa, primeira mensagem |
| 02-cartao-de-visita | "Sabe aquele cartão de visita esquecido na gaveta?" | Foto do cartão → contato no CRM → mensagem |
| 03-whatsapp-as-23h | "Onze da noite. Um cliente pergunta o preço…" | Atendimento automático no WhatsApp |
| 04-cliente-esquecido | "Quantas vendas você perdeu por não dar retorno?" | Funil, fila do dia, follow-up |
| 05-eu-sou-a-kiara | "Oi, eu sou a Kiara. Em 30 segundos…" | Resumo dos módulos |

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
