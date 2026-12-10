import { TrainingAdmin, type TrainingOverview } from "@/components/app-shell/training-admin"

const NOTE = "---\npapel: closer\nquando: achei caro\n---\n# Objeção de preço\n## Princípio\nVolte ao valor antes do número.\n## Checklist\n- Não dei desconto sem autorização"
const SAMPLE: TrainingOverview = {
  notes: [
    { id: null, source: "kiara", status: "active", path: "20-closer/objecao-ta-caro.md", title: "Objeção \"tá caro\"", roles: ["closer"], body: NOTE },
    { id: null, source: "kiara", status: "active", path: "20-closer/tecnicas-de-fechamento.md", title: "Técnicas de fechamento", roles: ["closer"], body: NOTE },
    { id: "1", source: "vault", status: "active", path: "Ensinar a Kiara/Treinamento/frete.md", title: "Objeção de frete", roles: ["closer"], body: NOTE },
    { id: null, source: "kiara", status: "active", path: "10-sdr/primeira-mensagem.md", title: "Primeira mensagem", roles: ["sdr"], body: NOTE },
  ],
  suggestions: [{ id: "2", source: "learned", status: "suggested", path: "aprendido/preco/2026-12-09.md", title: "Preço no fim da conversa", roles: ["closer"], body: NOTE, reason: "Preço: 7 negociações perdidas em 3 empresas nos últimos 90 dias." }],
  scenarios: [
    { name: "closer-ta-caro", title: "Cliente acha caro", role: "closer", conversation: "", last: { with_grade: 8.5, without_grade: 5, with_reply: "Entendo, é um investimento. Você comentou que perde uns 4 clientes por mês com isso. Faz sentido olharmos quanto isso custa hoje?", without_reply: "Posso ver um desconto pra você!", missing: "pedir a decisão no fim", at: "2026-12-09T12:00:00Z" } },
    { name: "closer-vou-pensar", title: "Cliente vai pensar", role: "closer", conversation: "", last: null },
    { name: "sdr-primeiro-contato", title: "Primeiro contato", role: "sdr", conversation: "", last: { with_grade: 9, without_grade: 6, with_reply: "", without_reply: "", missing: "", at: "2026-12-09T12:00:00Z" } },
  ],
}

export function TrainingPreview() {
  return <div className="mx-auto max-w-4xl p-4"><TrainingAdmin initial={SAMPLE} /></div>
}
