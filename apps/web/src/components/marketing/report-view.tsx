import { DELIVERABLE_KIND, formatDate, monthLabel, RESULT_FIELDS, type Report } from "@/lib/marketing"

const capitalized = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)
// "8 posts · 3 reels / vídeos · 1 campanha": the kinds counted in the client's words, in the plural when needed.
const KIND_COUNT: Record<string, [string, string]> = {
  post: ["post", "posts"], reels: ["reels / vídeo", "reels / vídeos"], stories: ["stories", "stories"], campaign: ["campanha", "campanhas"],
  ads: ["anúncio", "anúncios"], blog: ["texto de blog", "textos de blog"], email: ["e-mail marketing", "e-mails marketing"],
  report: ["relatório", "relatórios"], other: ["outra entrega", "outras entregas"],
}
const kindCount = (kind: string, count: number) => `${count} ${(KIND_COUNT[kind] ?? [kind, kind])[count === 1 ? 0 : 1]}`
const lines = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean)

/** The monthly report as a document: light "paper" on screen and clean when printed or saved as PDF. */
export function ReportView({ report, clientName, agency }: { report: Report; clientName: string; agency?: string }) {
  const m = report.metrics
  const results = RESULT_FIELDS.filter(({ key }) => (report.results[key] ?? "").trim())
  const stats = [
    { label: "Entregas concluídas", value: `${m.done}`, hint: `de ${m.planned} planejadas` },
    { label: "Taxa de conclusão", value: m.completion_rate === null ? "—" : `${m.completion_rate}%`, hint: m.late ? `${m.late} em atraso` : "nenhum atraso" },
    { label: "Aprovadas pelo cliente", value: `${m.approvals}`, hint: m.changes_requested ? `${m.changes_requested} ajuste(s) pedido(s)` : "sem pedidos de ajuste" },
    { label: "Aprovação de primeira", value: m.first_time_approval_rate === null ? "—" : `${m.first_time_approval_rate}%`, hint: "sem pedir ajuste" },
  ]
  return <article className="report-sheet mx-auto w-full max-w-3xl rounded-3xl bg-white p-6 text-zinc-900 shadow-xl sm:p-10 print:max-w-none print:rounded-none print:p-0 print:shadow-none">
    <header className="border-b border-zinc-200 pb-6">
      <p className="text-[11px] font-semibold uppercase tracking-[.16em] text-violet-600">{agency || "Relatório da agência"}</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Relatório de {capitalized(monthLabel(report.month))}</h1>
      <p className="mt-1 text-sm text-zinc-500">{clientName}</p>
    </header>

    {report.summary ? <section className="mt-6 space-y-3 text-[15px] leading-7 text-zinc-700">{report.summary.split(/\n{2,}/).map((paragraph, index) => <p key={index}>{paragraph}</p>)}</section> : null}

    <section className="mt-8 grid grid-cols-2 gap-3 sm:grid-cols-4" aria-label="Números do mês">
      {stats.map((stat) => <div key={stat.label} className="rounded-2xl border border-zinc-200 p-4 print:break-inside-avoid">
        <p className="text-[11px] font-medium uppercase tracking-wide text-zinc-500">{stat.label}</p>
        <p className="mt-1 text-2xl font-semibold tabular-nums">{stat.value}</p>
        <p className="text-xs text-zinc-500">{stat.hint}</p>
      </div>)}
    </section>

    {results.length || report.results.other ? <section className="mt-8 print:break-inside-avoid">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">Resultados</h2>
      {results.length ? <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">{results.map(({ key, label }) => <div key={key} className="rounded-2xl bg-violet-50 p-4">
        <dt className="text-xs text-violet-700">{label}</dt><dd className="mt-1 text-xl font-semibold tabular-nums">{report.results[key]}</dd>
      </div>)}</dl> : null}
      {report.results.other ? <p className="mt-3 whitespace-pre-wrap text-sm text-zinc-700">{report.results.other}</p> : null}
    </section> : null}

    {lines(report.highlights).length ? <section className="mt-8 print:break-inside-avoid">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">Destaques do mês</h2>
      <ul className="mt-3 space-y-2">{lines(report.highlights).map((line) => <li key={line} className="flex gap-2 text-[15px] text-zinc-700"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-violet-500" />{line}</li>)}</ul>
    </section> : null}

    <section className="mt-8">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">O que foi entregue</h2>
      {m.delivered.length ? <>
        {Object.keys(m.by_kind).length ? <p className="mt-2 text-sm text-zinc-600">{Object.entries(m.by_kind).map(([kind, count]) => kindCount(kind, count)).join(" · ")}</p> : null}
        <table className="mt-3 w-full text-left text-sm">
          <thead className="text-xs text-zinc-500"><tr><th className="py-1.5 font-medium">Data</th><th className="py-1.5 font-medium">Entrega</th><th className="hidden py-1.5 font-medium sm:table-cell print:table-cell">Formato</th><th className="py-1.5 font-medium">Canal</th></tr></thead>
          <tbody className="divide-y divide-zinc-100">{m.delivered.map((item, index) => <tr key={`${item.title}-${index}`} className="print:break-inside-avoid">
            <td className="py-2 pr-3 tabular-nums text-zinc-500">{formatDate(item.date).slice(0, 5)}</td>
            <td className="py-2 pr-3 font-medium">{item.title}</td>
            <td className="hidden py-2 pr-3 text-zinc-600 sm:table-cell print:table-cell">{DELIVERABLE_KIND[item.kind] ?? item.kind}</td>
            <td className="py-2 text-zinc-600">{item.channel || "—"}</td>
          </tr>)}</tbody>
        </table>
      </> : <p className="mt-2 text-sm text-zinc-500">Nenhuma entrega concluída neste mês.</p>}
    </section>

    {lines(report.next_steps).length || m.next_month.count ? <section className="mt-8 print:break-inside-avoid">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">Próximos passos</h2>
      {lines(report.next_steps).length ? <ol className="mt-3 list-decimal space-y-2 pl-5 text-[15px] text-zinc-700">{lines(report.next_steps).map((line) => <li key={line}>{line}</li>)}</ol> : null}
      {m.next_month.count ? <p className="mt-3 text-sm text-zinc-500">Já planejado para o próximo mês: {m.next_month.count} entrega(s){m.next_month.items.length ? `, como ${m.next_month.items.slice(0, 3).map((item) => item.title).join(", ")}` : ""}.</p> : null}
    </section> : null}

    <footer className="mt-10 border-t border-zinc-200 pt-4 text-xs text-zinc-400">Relatório gerado com a Kiara{report.published_at ? ` · publicado em ${new Date(report.published_at).toLocaleDateString("pt-BR")}` : ""}</footer>
  </article>
}
