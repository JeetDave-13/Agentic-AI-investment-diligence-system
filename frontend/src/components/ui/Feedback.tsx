import type { ReactNode } from 'react'
import { AlertTriangle, FlaskConical, Loader2 } from 'lucide-react'
import { ApiError } from '../../lib/api'
import { SAMPLE_ID } from '../../lib/sample'
import { LinkButton } from './Button'

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 py-10 text-sm text-muted">
      <Loader2 size={16} className="animate-spin" aria-hidden />
      {label}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: ReactNode
}) {
  return (
    <div className="border border-dashed border-line-strong px-6 py-12">
      <h3 className="font-display text-display-md">{title}</h3>
      <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted">{description}</p>
      {action && <div className="mt-6 flex flex-wrap gap-3">{action}</div>}
    </div>
  )
}

/**
 * Shown when a request fails. For endpoints the backend has not implemented yet,
 * it says so plainly and offers the labelled development preview.
 */
export function ErrorState({ error, previewPath }: { error: unknown; previewPath?: string }) {
  const err = error instanceof ApiError ? error : null
  const unavailable = err?.kind === 'unavailable'
  const network = err?.kind === 'network'
  const title = network ? 'Backend not reachable' : unavailable ? 'Not available yet' : 'Something went wrong'
  const message = err?.message ?? 'An unexpected error occurred.'
  return (
    <div role="alert" className="border border-line-strong bg-bg-2 px-6 py-8">
      <div className="flex items-center gap-2 text-unverifiable">
        <AlertTriangle size={16} aria-hidden />
        <span className="label !text-unverifiable">{title}</span>
      </div>
      <p className="mt-3 max-w-xl text-sm leading-relaxed text-muted">{message}</p>
      {unavailable && (
        <p className="mt-2 max-w-xl text-sm leading-relaxed text-faint">
          The research agents are still being built, so this data does not exist yet. Nothing on this
          screen is simulated.
        </p>
      )}
      {previewPath && (
        <div className="mt-5">
          <LinkButton to={previewPath} variant="secondary">
            <FlaskConical size={15} aria-hidden /> Open development preview
          </LinkButton>
        </div>
      )}
    </div>
  )
}

/** Persistent notice on every screen that is showing sample data. */
export function PreviewNotice() {
  return (
    <div className="mb-8 flex items-start gap-3 border border-unverifiable/40 bg-unverifiable/5 px-4 py-3 text-sm text-unverifiable">
      <FlaskConical size={16} className="mt-0.5 shrink-0" aria-hidden />
      <p>
        <strong className="font-semibold">Sample data.</strong> This is a development preview of a fictional
        company. It is not a live analysis and the figures are not real results.
      </p>
    </div>
  )
}

export const previewPathFor = (suffix: string) => `/app/analyses/${SAMPLE_ID}/${suffix}`
