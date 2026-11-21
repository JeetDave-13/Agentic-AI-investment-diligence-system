import { Download, ExternalLink } from 'lucide-react'
import { useClaims, useEvidence, useInvestmentMemo } from '../../hooks/queries'
import type { Claim, MemoSection, RiskLevel } from '../../lib/types'
import { Button } from '../../components/ui/Button'
import { AnalysisGate } from '../../components/ui/AnalysisGate'
import { EmptyState, ErrorState, Spinner, previewPathFor } from '../../components/ui/Feedback'
import { PageHeader } from '../../components/ui/PageHeader'

const RISK: Record<RiskLevel, { label: string; cls: string }> = {
  low: { label: 'Low risk', cls: 'text-supported border-supported/40' },
  moderate: { label: 'Moderate risk', cls: 'text-unverifiable border-unverifiable/40' },
  elevated: { label: 'Elevated risk', cls: 'text-unverifiable border-unverifiable/40' },
  high: { label: 'High risk', cls: 'text-contradicted border-contradicted/40' },
}

function Section({ n, title, children }: { n: string; title: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-4 border-t border-line-strong py-8 md:grid-cols-[7rem_1fr]">
      <p className="font-mono text-xs text-accent">{n}</p>
      <div>
        <h2 className="font-display text-xl font-semibold">{title}</h2>
        <div className="mt-4 space-y-4 text-sm leading-relaxed text-muted">{children}</div>
      </div>
    </section>
  )
}

function ClaimList({ claims, empty }: { claims: Claim[]; empty: string }) {
  if (claims.length === 0) return <p className="text-faint">{empty}</p>
  return (
    <ul className="space-y-2">
      {claims.map((c) => (
        <li key={c.id} className="border-l-2 border-line-strong pl-3 text-ink">
          {c.text}
          <span className="ml-2 font-mono text-xs text-faint">Slide {c.source_slide ?? 'unknown'}</span>
        </li>
      ))}
    </ul>
  )
}

function Memo({ id, company }: { id: string; company: string }) {
  const memo = useInvestmentMemo(id)
  const claims = useClaims(id)
  const evidence = useEvidence(id)

  if (memo.isLoading || claims.isLoading || evidence.isLoading) return <Spinner label="Loading memo" />
  const error = memo.error ?? claims.error ?? evidence.error
  if (error) return <ErrorState error={error} previewPath={previewPathFor('memo')} />
  if (!memo.data) return <EmptyState title="No memo yet" description="The memo is generated after verification is complete." />

  const m = memo.data
  const list = claims.data ?? []
  const refs = evidence.data ?? []
  const risk = RISK[m.risk_assessment.level]
  const prose = (s: MemoSection) => <p>{s.body}</p>

  return (
    <article>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
        <span className={`border px-2.5 py-1 text-xs font-medium ${risk.cls}`}>{risk.label}</span>
        {m.pdf_url ? (
          <a
            href={m.pdf_url}
            className="inline-flex h-9 items-center gap-2 border border-line-strong px-4 text-sm hover:border-ink hover:bg-surface"
          >
            <Download size={15} aria-hidden /> Export PDF
          </a>
        ) : (
          <Button variant="secondary" disabled title="PDF export is not available from the backend yet">
            <Download size={15} aria-hidden /> Export PDF unavailable
          </Button>
        )}
      </div>

      <Section n="01" title="Company overview">{prose(m.company_overview)}</Section>
      <Section n="02" title="Business model">{prose(m.business_model)}</Section>
      <Section n="03" title="Market analysis">{prose(m.market_analysis)}</Section>
      <Section n="04" title="Financial claims">
        {prose(m.financial_claims)}
        <ClaimList claims={list.filter((c) => c.category === 'financial')} empty="No financial claims were extracted." />
      </Section>
      <Section n="05" title="Verified claims">
        <ClaimList claims={list.filter((c) => c.status === 'supported')} empty="No claims were verified as supported." />
      </Section>
      <Section n="06" title="Contradictions">
        <ClaimList claims={list.filter((c) => c.status === 'contradicted')} empty="No contradicted claims." />
      </Section>
      <Section n="07" title="Unverifiable claims">
        <ClaimList claims={list.filter((c) => c.status === 'unverifiable')} empty="No unverifiable claims." />
      </Section>
      <Section n="08" title="Risk assessment">{prose(m.risk_assessment)}</Section>
      <Section n="09" title="Evidence references">
        {refs.length === 0 ? (
          <p className="text-faint">No evidence references were collected for {company}.</p>
        ) : (
          <ol className="space-y-2">
            {refs.map((ev, i) => (
              <li key={ev.id} className="flex gap-3">
                <span className="font-mono text-xs text-faint">[{i + 1}]</span>
                <a href={ev.source_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 text-ink hover:text-accent">
                  {ev.source_name} <ExternalLink size={12} aria-hidden />
                </a>
              </li>
            ))}
          </ol>
        )}
      </Section>
    </article>
  )
}

export default function MemoPage() {
  return (
    <AnalysisGate>
      {(a, id) => (
        <>
          <PageHeader eyebrow="Investment memo" title={a.company_name} description="A structured research memo. It supports an analyst's judgement and does not recommend an investment." />
          <Memo id={id} company={a.company_name} />
        </>
      )}
    </AnalysisGate>
  )
}
