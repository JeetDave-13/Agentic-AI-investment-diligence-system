import { ExternalLink, FileText, FlaskConical } from 'lucide-react'
import { AGENT_LABEL, AGENT_ORDER, CATEGORY_LABEL } from '../../lib/format'
import { sampleAnalysis, sampleClaims, sampleEvidence, sampleEvents } from '../../lib/sample'
import { StatusBadge } from '../ui/StatusBadge'

/** Product interface preview. All content is sample data and is labelled as such. */
export function ProductPreview() {
  return (
    <section id="preview" className="border-b border-line">
      <div className="mx-auto max-w-grid px-5 py-20 md:px-8 lg:py-28">
        <div className="grid gap-6 lg:grid-cols-[1fr_1.2fr] lg:gap-16">
          <div>
            <p className="label mb-5 !text-accent">Product preview</p>
            <h2 className="font-display text-display-lg font-bold">Every finding traces to a source</h2>
          </div>
          <p className="self-end text-base leading-relaxed text-muted">
            An analysis shows the extracted claims, their verification status, the evidence behind each one and the
            progress of every agent.
          </p>
        </div>

        <div className="mt-12 border border-line-strong bg-bg">
          <div className="flex flex-wrap items-center gap-3 border-b border-unverifiable/40 bg-unverifiable/5 px-4 py-2.5 text-xs text-unverifiable">
            <FlaskConical size={14} aria-hidden />
            <span>
              <strong className="font-semibold">Sample data.</strong> Fictional company shown to illustrate the interface.
              These are not results from a real analysis.
            </span>
          </div>

          {/* Header: company and deck */}
          <div className="flex flex-wrap items-end justify-between gap-4 border-b border-line px-5 py-5">
            <div>
              <p className="label mb-2">Company</p>
              <p className="font-display text-xl font-semibold">{sampleAnalysis.company_name}</p>
            </div>
            <div className="flex items-center gap-2 text-sm text-muted">
              <FileText size={15} aria-hidden />
              <span className="font-mono text-xs">{sampleAnalysis.filename}</span>
            </div>
          </div>

          {/* Agent execution progress */}
          <div className="grid border-b border-line sm:grid-cols-4">
            {AGENT_ORDER.map((agent, i) => {
              const e = sampleEvents.find((ev) => ev.agent === agent)
              return (
                <div key={agent} className={`px-5 py-4 ${i > 0 ? 'sm:border-l sm:border-line' : ''} ${i > 0 ? 'border-t border-line sm:border-t-0' : ''}`}>
                  <p className="font-mono text-xs text-accent">0{i + 1}</p>
                  <p className="mt-1 text-sm font-medium">{AGENT_LABEL[agent]}</p>
                  <div className="mt-3 h-1 bg-line" role="progressbar" aria-valuenow={e?.progress ?? 0} aria-valuemin={0} aria-valuemax={100} aria-label={`${AGENT_LABEL[agent]} progress`}>
                    <div className="h-full bg-accent" style={{ width: `${e?.progress ?? 0}%` }} />
                  </div>
                  <p className="mt-2 text-xs text-faint">{e?.activity}</p>
                </div>
              )
            })}
          </div>

          <div className="grid lg:grid-cols-[1.5fr_1fr]">
            {/* Claims */}
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-sm">
                <caption className="sr-only">Extracted claims and verification status (sample data)</caption>
                <thead>
                  <tr className="border-b border-line">
                    <th className="label px-5 py-3 font-normal">Claim</th>
                    <th className="label px-3 py-3 font-normal">Slide</th>
                    <th className="label px-5 py-3 font-normal">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {sampleClaims.map((c) => (
                    <tr key={c.id} className="border-b border-line last:border-b-0">
                      <td className="px-5 py-3.5">
                        <p>{c.text}</p>
                        <p className="mt-1 font-mono text-[0.65rem] uppercase tracking-wider text-faint">
                          {CATEGORY_LABEL[c.category]}
                        </p>
                      </td>
                      <td className="px-3 py-3.5 font-mono text-xs text-muted">{c.source_slide}</td>
                      <td className="px-5 py-3.5">
                        <StatusBadge status={c.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Evidence and summary */}
            <aside className="border-t border-line lg:border-l lg:border-t-0">
              <div className="border-b border-line px-5 py-4">
                <p className="label mb-3">Evidence sources</p>
                <ul className="space-y-3">
                  {sampleEvidence.map((ev) => (
                    <li key={ev.id}>
                      <a
                        href={ev.source_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="group inline-flex items-center gap-1.5 text-sm text-ink hover:text-accent"
                      >
                        {ev.source_name}
                        <ExternalLink size={12} aria-hidden />
                      </a>
                      <p className="mt-0.5 font-mono text-[0.65rem] uppercase tracking-wider text-faint">
                        {ev.stance} · credibility {ev.credibility}
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="px-5 py-4">
                <p className="label mb-3">Research summary</p>
                <p className="text-sm leading-relaxed text-muted">
                  One claim contradicted by evidence, two could not be verified from public sources and one needs human
                  review. Request supporting financials from the founders before relying on revenue figures.
                </p>
              </div>
            </aside>
          </div>
        </div>
      </div>
    </section>
  )
}
