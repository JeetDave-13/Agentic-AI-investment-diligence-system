import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { ExternalLink } from 'lucide-react'
import { useClaims, useEvidence } from '../../hooks/queries'
import { formatDate } from '../../lib/format'
import type { Credibility, Evidence } from '../../lib/types'
import { AnalysisGate } from '../../components/ui/AnalysisGate'
import { EmptyState, ErrorState, Spinner, previewPathFor } from '../../components/ui/Feedback'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatusBadge } from '../../components/ui/StatusBadge'

const CRED: Record<Credibility, { label: string; cls: string }> = {
  high: { label: 'High credibility', cls: 'text-supported border-supported/40' },
  medium: { label: 'Medium credibility', cls: 'text-unverifiable border-unverifiable/40' },
  low: { label: 'Low credibility', cls: 'text-contradicted border-contradicted/40' },
  unrated: { label: 'Not rated', cls: 'text-faint border-line-strong' },
}

function EvidenceItem({ ev }: { ev: Evidence }) {
  const cred = CRED[ev.credibility]
  return (
    <li className="border border-line bg-bg-2 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <a
          href={ev.source_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1.5 text-sm font-medium hover:text-accent"
        >
          {ev.source_name}
          <ExternalLink size={12} aria-hidden />
        </a>
        <span className={`border px-2 py-0.5 text-xs ${cred.cls}`}>{cred.label}</span>
      </div>
      <p className="mt-1 break-all font-mono text-[0.7rem] text-faint">{ev.source_url}</p>
      {ev.source_type && <p className="mt-2 text-xs uppercase tracking-wide text-faint">{ev.source_type.replaceAll('_', ' ')}</p>}
      <p className="mt-3 text-sm leading-relaxed text-muted">{ev.excerpt}</p>
      {ev.stance_rationale && <p className="mt-2 text-sm text-muted">{ev.stance_rationale}</p>}
      <p className="mt-3 text-xs text-faint">
        {ev.credibility_note}
        {ev.published_date && <span className="font-mono"> · Published {formatDate(ev.published_date)}</span>}
        {ev.limitations && <span> · {ev.limitations}</span>}
      </p>
    </li>
  )
}

function Group({ title, items }: { title: string; items: Evidence[] }) {
  return (
    <div>
      <p className="label mb-3">
        {title} ({items.length})
      </p>
      {items.length === 0 ? (
        <p className="border border-dashed border-line px-4 py-3 text-sm text-faint">None collected.</p>
      ) : (
        <ul className="space-y-3">
          {items.map((ev) => (
            <EvidenceItem key={ev.id} ev={ev} />
          ))}
        </ul>
      )}
    </div>
  )
}

function EvidenceList({ id }: { id: string }) {
  const claims = useClaims(id)
  const evidence = useEvidence(id)
  const { hash } = useLocation()

  useEffect(() => {
    if (hash && claims.data) document.getElementById(hash.slice(1))?.scrollIntoView()
  }, [hash, claims.data])

  if (claims.isLoading || evidence.isLoading) return <Spinner label="Loading evidence" />
  const error = claims.error ?? evidence.error
  if (error) return <ErrorState error={error} previewPath={previewPathFor('evidence')} />
  if (!claims.data || claims.data.length === 0)
    return <EmptyState title="No claims to research yet" description="Evidence is collected per claim after extraction finishes." />

  const all = evidence.data ?? []
  return (
    <div className="space-y-12">
      {claims.data.map((c, i) => {
        const items = all.filter((e) => e.claim_id === c.id)
        return (
          <section key={c.id} id={`claim-${c.id}`} aria-labelledby={`h-${c.id}`}>
            <div className="mb-5 border-t border-line-strong pt-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="font-mono text-xs text-accent">Claim {String(i + 1).padStart(2, '0')}</span>
                <StatusBadge status={c.status} />
              </div>
              <h2 id={`h-${c.id}`} className="mt-3 font-display text-xl font-semibold leading-snug">
                {c.text}
              </h2>
              <blockquote className="mt-3 border-l-2 border-line-strong pl-3 text-sm text-faint">
                {c.exact_quote}
              </blockquote>
            </div>
            <div className="grid gap-6 md:grid-cols-2">
              <Group title="Supporting evidence" items={items.filter((e) => e.stance === 'supporting')} />
              <Group title="Contradicting evidence" items={items.filter((e) => e.stance === 'contradicting')} />
              <Group title="Neutral or unclear evidence" items={items.filter((e) => e.stance === 'neutral')} />
            </div>
          </section>
        )
      })}
    </div>
  )
}

export default function EvidencePage() {
  return (
    <AnalysisGate>
      {(a, id) => (
        <>
          <PageHeader
            eyebrow="Evidence research"
            title={a.company_name}
            description="For each claim, the sources that support or contradict it, with a credibility assessment."
          />
          <EvidenceList id={id} />
        </>
      )}
    </AnalysisGate>
  )
}
