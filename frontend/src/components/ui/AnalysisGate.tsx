import type { ReactNode } from 'react'
import { useParams } from 'react-router-dom'
import { isSample, useAnalysis } from '../../hooks/queries'
import { ApiError } from '../../lib/api'
import type { Analysis } from '../../lib/types'
import { LinkButton } from './Button'
import { EmptyState, ErrorState, PreviewNotice, Spinner } from './Feedback'

/**
 * Wraps analysis screens: resolves the analysis from the route, shows loading and
 * error states, and prints the sample data notice when the preview is open.
 */
export function AnalysisGate({ children }: { children: (analysis: Analysis, id: string) => ReactNode }) {
  const { id = '' } = useParams()
  const query = useAnalysis(id)

  if (query.isLoading) return <Spinner label="Loading analysis" />
  if (query.error instanceof ApiError && query.error.kind === 'unavailable') {
    // The analyses endpoint exists, so a 404 here means this analysis does not exist.
    return (
      <EmptyState
        title="Analysis not found"
        description="This analysis does not exist or was removed. Return to the dashboard to see your analyses."
        action={<LinkButton to="/app">Back to dashboard</LinkButton>}
      />
    )
  }
  if (query.isError || !query.data) return <ErrorState error={query.error} />

  return (
    <>
      {isSample(id) && <PreviewNotice />}
      {children(query.data, id)}
    </>
  )
}
