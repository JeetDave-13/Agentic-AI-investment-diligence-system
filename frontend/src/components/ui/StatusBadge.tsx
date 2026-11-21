import { CheckCircle2, CircleHelp, Eye, XCircle } from 'lucide-react'
import { STATUS_LABEL } from '../../lib/format'
import type { VerificationStatus } from '../../lib/types'

const STYLE: Record<VerificationStatus, { color: string; Icon: typeof CheckCircle2 }> = {
  supported: { color: 'text-supported border-supported/40 bg-supported/10', Icon: CheckCircle2 },
  contradicted: { color: 'text-contradicted border-contradicted/40 bg-contradicted/10', Icon: XCircle },
  unverifiable: { color: 'text-unverifiable border-unverifiable/40 bg-unverifiable/10', Icon: CircleHelp },
  needs_review: { color: 'text-review border-review/40 bg-review/10', Icon: Eye },
}

/** Status is always shown as icon plus text, never colour alone. */
export function StatusBadge({ status }: { status: VerificationStatus | null }) {
  if (!status) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded border border-line px-2 py-1 font-mono text-xs text-faint">
        Pending
      </span>
    )
  }
  const { color, Icon } = STYLE[status]
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded border px-2 py-1 text-xs font-medium ${color}`}>
      <Icon size={13} aria-hidden />
      {STATUS_LABEL[status]}
    </span>
  )
}
