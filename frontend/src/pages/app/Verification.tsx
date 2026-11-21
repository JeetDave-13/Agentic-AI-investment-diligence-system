import { useClaims } from '../../hooks/queries'
import { STATUS_LABEL } from '../../lib/format'
import type { Claim, VerificationStatus } from '../../lib/types'
import { AnalysisGate } from '../../components/ui/AnalysisGate'
import { EmptyState, ErrorState, Spinner, previewPathFor } from '../../components/ui/Feedback'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatusBadge } from '../../components/ui/StatusBadge'

const ORDER: VerificationStatus[] = ['contradicted', 'needs_review', 'unverifiable', 'supported']

const MEANING: Record<VerificationStatus, string> = {
  supported: 'Credible evidence agrees with the claim.',
  contradicted: 'Credible evidence conflicts with the claim.',
  unverifiable: 'No reliable public evidence was found either way.',
  needs_review: 'Evidence is mixed or weak. An analyst should decide.',
}

function Results({ id }: { id: string }) {
  const { data, isLoading, isError, error } = useClaims(id)
  if (isLoading) return <Spinner label="Loading results" />
  if (isError) return <ErrorState error={error} previewPath={previewPathFor('verification')} />
  if (!data || data.length === 0)
    return <EmptyState title="No verification results yet" description="Results appear after claims have been extracted and researched." />

  const by = (s: VerificationStatus): Claim[] => data.filter((c) => c.status === s)
  const pending = data.filter((c) => c.status === null)

  return (
    <>
      {/* Counts are computed from the claims returned by the API */}
      <dl className="grid border-l border-t border-line sm:grid-cols-2 lg:grid-cols-4">
        {ORDER.map((s) => (
          <div key={s} className="border-b border-r border-line p-5">
            <dt>
              <StatusBadge status={s} />
            </dt>
            <dd className="mt-5 font-display text-4xl font-bold">{by(s).length}</dd>
            <p className="mt-2 text-xs leading-relaxed text-faint">{MEANING[s]}</p>
          </div>
        ))}
      </dl>
      {pending.length > 0 && <p className="mt-3 font-mono text-xs text-faint">{pending.length} claims still pending verification.</p>}

      <div className="mt-12 space-y-10">
        {ORDER.map((s) => {
          const items = by(s)
          if (items.length === 0) return null
          return (
            <section key={s} aria-labelledby={`g-${s}`}>
              <h2 id={`g-${s}`} className="label mb-3">
                {STATUS_LABEL[s]} ({items.length})
              </h2>
              <ul className="border border-line">
                {items.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4 last:border-b-0">
                    <span className="max-w-xl text-sm">{c.text}</span>
                    <span className="font-mono text-xs text-muted">
                      Confidence {c.confidence != null ? `${Math.round(c.confidence * 100)}%` : 'not available'}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
      </div>
      <p className="mt-10 max-w-2xl text-xs leading-relaxed text-faint">
        Status and confidence are different things. Status is the outcome of the check. Confidence is how sure
        the system is about that outcome.
      </p>
    </>
  )
}

export default function VerificationPage() {
  return (
    <AnalysisGate>
      {(a, id) => (
        <>
          <PageHeader eyebrow="Verification results" title={a.company_name} description="The outcome of checking each claim against collected evidence." />
          <Results id={id} />
        </>
      )}
    </AnalysisGate>
  )
}
