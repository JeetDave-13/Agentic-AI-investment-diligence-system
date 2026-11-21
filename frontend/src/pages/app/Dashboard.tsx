import { Link } from 'react-router-dom'
import { FilePlus2, FlaskConical } from 'lucide-react'
import { useAnalyses } from '../../hooks/queries'
import { formatDate } from '../../lib/format'
import type { AnalysisStatus } from '../../lib/types'
import { LinkButton } from '../../components/ui/Button'
import { EmptyState, ErrorState, Spinner, previewPathFor } from '../../components/ui/Feedback'
import { PageHeader } from '../../components/ui/PageHeader'

const STATUS_TEXT: Record<AnalysisStatus, { label: string; cls: string }> = {
  queued: { label: 'Queued', cls: 'text-muted border-line-strong' },
  running: { label: 'Running', cls: 'text-review border-review/40' },
  completed: { label: 'Completed', cls: 'text-supported border-supported/40' },
  failed: { label: 'Failed', cls: 'text-contradicted border-contradicted/40' },
}

export default function Dashboard() {
  const { data, isLoading, isError, error } = useAnalyses()

  return (
    <>
      <PageHeader
        eyebrow="Dashboard"
        title="Recent analyses"
        description="Pitch decks you have submitted and where each analysis stands."
        actions={
          <LinkButton to="/app/new">
            <FilePlus2 size={15} aria-hidden /> New analysis
          </LinkButton>
        }
      />

      {isLoading && <Spinner label="Loading analyses" />}
      {isError && <ErrorState error={error} />}

      {data && data.length === 0 && (
        <EmptyState
          title="No analyses yet"
          description="Upload a pitch deck to extract its claims, research the evidence and generate a memo. Your analyses will appear here with their status and extracted claim counts."
          action={
            <>
              <LinkButton to="/app/new">
                <FilePlus2 size={15} aria-hidden /> Start a new analysis
              </LinkButton>
              <LinkButton to={previewPathFor('claims')} variant="secondary">
                <FlaskConical size={15} aria-hidden /> View development preview
              </LinkButton>
            </>
          }
        />
      )}

      {data && data.length > 0 && (
        <div className="overflow-x-auto border border-line">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead>
              <tr className="border-b border-line bg-bg-2">
                <th className="label px-5 py-3 font-normal">Company</th>
                <th className="label px-5 py-3 font-normal">Status</th>
                <th className="label px-5 py-3 font-normal">Uploaded</th>
                <th className="label px-5 py-3 text-right font-normal">Claims</th>
              </tr>
            </thead>
            <tbody>
              {data.map((a) => {
                const s = STATUS_TEXT[a.status]
                return (
                  <tr key={a.id} className="border-b border-line last:border-b-0 hover:bg-bg-2">
                    <td className="px-5 py-4">
                      <Link to={`/app/analyses/${a.id}/pipeline`} className="font-medium hover:text-accent">
                        {a.company_name}
                      </Link>
                      <p className="mt-0.5 font-mono text-xs text-faint">{a.filename}</p>
                    </td>
                    <td className="px-5 py-4">
                      <span className={`inline-block border px-2 py-1 text-xs ${s.cls}`}>{s.label}</span>
                    </td>
                    <td className="px-5 py-4 font-mono text-xs text-muted">{formatDate(a.created_at)}</td>
                    <td className="px-5 py-4 text-right font-mono text-xs text-muted">
                      {a.claim_count ?? 'Not extracted'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
