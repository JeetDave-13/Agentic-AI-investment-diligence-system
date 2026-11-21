import { CheckCircle2, CircleDashed, Loader2, XCircle } from 'lucide-react'
import { useAgentEvents } from '../../hooks/queries'
import { AGENT_LABEL, AGENT_ORDER, formatDate } from '../../lib/format'
import type { AgentState } from '../../lib/types'
import { AnalysisGate } from '../../components/ui/AnalysisGate'
import { PageHeader } from '../../components/ui/PageHeader'

const STATE: Record<AgentState, { label: string; cls: string; Icon: typeof CheckCircle2 }> = {
  pending: { label: 'Waiting', cls: 'text-faint', Icon: CircleDashed },
  running: { label: 'Running', cls: 'text-review', Icon: Loader2 },
  completed: { label: 'Completed', cls: 'text-supported', Icon: CheckCircle2 },
  failed: { label: 'Failed', cls: 'text-contradicted', Icon: XCircle },
}

function Pipeline({ id, company, filename, uploaded }: { id: string; company: string; filename: string; uploaded: string }) {
  const { latest, stream } = useAgentEvents(id)

  return (
    <>
      <PageHeader eyebrow="Analysis pipeline" title={company} description={`${filename}, uploaded ${formatDate(uploaded)}`} />

      {stream === 'unavailable' && (
        <p role="status" className="mb-8 border border-line-strong bg-bg-2 px-4 py-3 text-sm text-muted">
          Live agent events are not available yet. The backend does not expose its event stream, so each agent is
          shown as waiting rather than guessed.
        </p>
      )}
      {stream === 'connecting' && (
        <p role="status" className="mb-8 flex items-center gap-2 text-sm text-muted">
          <Loader2 size={14} className="animate-spin" aria-hidden /> Connecting to the event stream
        </p>
      )}
      {stream === 'live' && (
        <p role="status" className="mb-8 flex items-center gap-2 text-sm text-supported">
          <span className="pulse-dot h-2 w-2 bg-supported" aria-hidden /> Receiving live events
        </p>
      )}

      <ol className="border border-line">
        {AGENT_ORDER.map((agent, i) => {
          const ev = latest[agent]
          const state: AgentState = ev?.state ?? 'pending'
          const { label, cls, Icon } = STATE[state]
          const pct = ev?.progress
          return (
            <li key={agent} className="grid gap-4 border-b border-line p-5 last:border-b-0 md:grid-cols-[2.5rem_1.2fr_2fr_9rem] md:items-center">
              <span className="font-mono text-sm text-accent">0{i + 1}</span>
              <div>
                <p className="font-display text-lg font-semibold">{AGENT_LABEL[agent]}</p>
                <p className={`mt-1 flex items-center gap-1.5 text-xs ${cls}`}>
                  <Icon size={13} className={state === 'running' ? 'animate-spin' : ''} aria-hidden />
                  {label}
                </p>
              </div>
              <div>
                <div
                  className="h-1 bg-line"
                  role="progressbar"
                  aria-label={`${AGENT_LABEL[agent]} progress`}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={pct ?? undefined}
                >
                  <div className="h-full bg-accent transition-[width] duration-300" style={{ width: `${pct ?? 0}%` }} />
                </div>
                <p className="mt-2 text-sm text-muted">{ev?.activity ?? 'No activity reported yet.'}</p>
              </div>
              <p className="font-mono text-xs text-faint md:text-right">{pct != null ? `${Math.round(pct)}%` : 'No progress data'}</p>
            </li>
          )
        })}
      </ol>
    </>
  )
}

export default function PipelinePage() {
  return (
    <AnalysisGate>
      {(a, id) => <Pipeline id={id} company={a.company_name} filename={a.filename} uploaded={a.created_at} />}
    </AnalysisGate>
  )
}
