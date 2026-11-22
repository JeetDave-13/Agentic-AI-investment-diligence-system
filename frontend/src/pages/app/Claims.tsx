import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Search } from 'lucide-react'
import { useClaims } from '../../hooks/queries'
import { CATEGORY_LABEL, STATUS_LABEL } from '../../lib/format'
import type { ClaimCategory, VerificationStatus } from '../../lib/types'
import { AnalysisGate } from '../../components/ui/AnalysisGate'
import { EmptyState, ErrorState, Spinner, previewPathFor } from '../../components/ui/Feedback'
import { PageHeader } from '../../components/ui/PageHeader'
import { StatusBadge } from '../../components/ui/StatusBadge'

const select =
  'h-10 rounded border border-line-strong bg-bg-2 px-3 text-sm text-ink hover:border-faint focus:border-accent focus:outline-none'

function ClaimsTable({ id }: { id: string }) {
  const { data, isLoading, isError, error } = useClaims(id)
  const [category, setCategory] = useState<ClaimCategory | 'all'>('all')
  const [status, setStatus] = useState<VerificationStatus | 'all' | 'pending'>('all')
  const [query, setQuery] = useState('')

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase()
    return (data ?? []).filter(
      (c) =>
        (category === 'all' || c.category === category) &&
        (status === 'all' || (status === 'pending' ? c.status === null : c.status === status)) &&
        (!q || c.text.toLowerCase().includes(q)),
    )
  }, [data, category, status, query])

  if (isLoading) return <Spinner label="Loading claims" />
  if (isError) return <ErrorState error={error} previewPath={previewPathFor('claims')} />
  if (!data || data.length === 0)
    return (
      <EmptyState
        title="No claims extracted yet"
        description="Claims appear here after the Claims Analyst has processed the deck."
      />
    )

  return (
    <>
      <div className="mb-5 flex flex-wrap items-end gap-3">
        <div className="min-w-[220px] flex-1">
          <label htmlFor="q" className="label mb-2 block">
            Search claims
          </label>
          <div className="relative">
            <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint" aria-hidden />
            <input
              id="q"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search claim text"
              className={`${select} w-full pl-9`}
            />
          </div>
        </div>
        <div>
          <label htmlFor="cat" className="label mb-2 block">
            Category
          </label>
          <select id="cat" className={select} value={category} onChange={(e) => setCategory(e.target.value as ClaimCategory | 'all')}>
            <option value="all">All categories</option>
            {Object.entries(CATEGORY_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="st" className="label mb-2 block">
            Verification status
          </label>
          <select id="st" className={select} value={status} onChange={(e) => setStatus(e.target.value as VerificationStatus | 'all' | 'pending')}>
            <option value="all">All statuses</option>
            {Object.entries(STATUS_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
            <option value="pending">Pending</option>
          </select>
        </div>
      </div>

      <p className="mb-3 font-mono text-xs text-faint" aria-live="polite">
        {rows.length} of {data.length} claims
      </p>

      {rows.length === 0 ? (
        <EmptyState title="No claims match these filters" description="Clear the search or change the category and status filters." />
      ) : (
        <div className="overflow-x-auto border border-line">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead>
              <tr className="border-b border-line bg-bg-2">
                <th className="label px-5 py-3 font-normal">Claim</th>
                <th className="label px-4 py-3 font-normal">Category</th>
                <th className="label px-4 py-3 font-normal">Source slide</th>
                <th className="label px-4 py-3 font-normal">Verification status</th>
                <th className="label px-5 py-3 text-right font-normal">Confidence</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="border-b border-line last:border-b-0 hover:bg-bg-2">
                  <td className="max-w-md px-5 py-4">
                    <Link to={`/app/analyses/${id}/evidence#claim-${c.id}`} className="hover:text-accent">
                      {c.text}
                    </Link>
                    <p className="mt-2 border-l-2 border-line-strong pl-3 text-xs leading-relaxed text-faint">
                      <span className="mr-1 font-medium text-muted">Quote:</span>
                      "{c.exact_quote}"
                    </p>
                  </td>
                  <td className="px-4 py-4 text-muted">{CATEGORY_LABEL[c.category]}</td>
                  <td className="px-4 py-4 font-mono text-xs text-muted">{c.source_slide ?? 'Unknown'}</td>
                  <td className="px-4 py-4">
                    <StatusBadge status={c.status} />
                  </td>
                  <td className="px-5 py-4 text-right font-mono text-xs text-muted">
                    {c.confidence != null ? `${Math.round(c.confidence * 100)}%` : 'Not available'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-4 max-w-2xl text-xs leading-relaxed text-faint">
        Confidence describes how sure the system is about its own assessment. It is separate from the
        verification status, so a contradicted claim can have high confidence.
      </p>
    </>
  )
}

export default function ClaimsPage() {
  return (
    <AnalysisGate>
      {(a, id) => (
        <>
          <PageHeader eyebrow="Claims explorer" title={a.company_name} description="Individual, verifiable claims extracted from the pitch deck." />
          <ClaimsTable id={id} />
        </>
      )}
    </AnalysisGate>
  )
}
