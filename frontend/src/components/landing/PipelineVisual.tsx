import { useEffect, useState } from 'react'
import { BookOpenCheck, FileText, FileStack, Globe, Landmark, Newspaper, ScanSearch, ShieldCheck } from 'lucide-react'
import { STATUS_LABEL } from '../../lib/format'
import type { VerificationStatus } from '../../lib/types'

/**
 * Conceptual diagram of the analysis pipeline. It shows how data moves between
 * the four agents. It contains no results, counts or metrics.
 */

const STATUSES: VerificationStatus[] = ['supported', 'contradicted', 'unverifiable', 'needs_review']
const STATUS_COLOR: Record<VerificationStatus, string> = {
  supported: 'bg-supported',
  contradicted: 'bg-contradicted',
  unverifiable: 'bg-unverifiable',
  needs_review: 'bg-review',
}

function Stage({
  index,
  active,
  icon,
  title,
  io,
  children,
}: {
  index: number
  active: boolean
  icon: React.ReactNode
  title: string
  io: string
  children?: React.ReactNode
}) {
  return (
    <div className="relative pl-12">
      <span
        className={`absolute left-[7px] top-5 h-[9px] w-[9px] border transition-colors duration-300 ${
          active ? 'border-accent bg-accent' : 'border-line-strong bg-bg'
        }`}
        aria-hidden
      />
      <div
        className={`border bg-bg-2 p-4 transition-colors duration-300 ${active ? 'border-accent' : 'border-line'}`}
      >
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="font-mono text-xs text-accent">0{index}</span>
            <span className="text-muted">{icon}</span>
            <span className="font-display text-[0.95rem] font-semibold">{title}</span>
          </div>
          <span className="hidden font-mono text-[0.65rem] uppercase tracking-wider text-faint sm:inline">{io}</span>
        </div>
        {children && <div className="mt-3">{children}</div>}
      </div>
    </div>
  )
}

export function PipelineVisual() {
  const [active, setActive] = useState(1)

  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const t = setInterval(() => setActive((a) => (a % 4) + 1), 2200)
    return () => clearInterval(t)
  }, [])

  return (
    <figure
      className="relative border border-line bg-bg"
      aria-label="Diagram: a pitch deck flows through the Claims Analyst, Research Agents, Verification Agent and Investment Memo Writer."
    >
      {/* Corner ticks give the panel a drafting-sheet feel */}
      {['left-0 top-0', 'right-0 top-0', 'left-0 bottom-0', 'right-0 bottom-0'].map((p) => (
        <span key={p} className={`absolute ${p} h-2 w-2 bg-accent`} aria-hidden />
      ))}

      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <span className="label">Analysis pipeline</span>
        <span className="label">Diagram</span>
      </div>

      <div className="relative space-y-3 px-4 py-5">
        {/* Vertical flow line behind the stages */}
        <svg className="pointer-events-none absolute left-[27px] top-0 h-full w-2" aria-hidden>
          <line x1="4" y1="28" x2="4" y2="100%" stroke="var(--accent)" strokeWidth="1" className="flow-line" />
        </svg>

        {/* Input */}
        <div className="relative pl-12">
          <span className="absolute left-[7px] top-5 h-[9px] w-[9px] bg-ink" aria-hidden />
          <div className="flex items-center gap-3 border border-line-strong bg-surface p-4">
            <FileStack size={18} className="text-ink" aria-hidden />
            <div>
              <p className="text-sm font-medium">Pitch deck</p>
              <p className="font-mono text-[0.65rem] uppercase tracking-wider text-faint">Input: PDF or PPTX</p>
            </div>
          </div>
        </div>

        <Stage index={1} active={active === 1} icon={<ScanSearch size={16} />} title="Claims Analyst" io="Slides to claims" />

        <Stage index={2} active={active === 2} icon={<Globe size={16} />} title="Research Agents" io="Claims to evidence">
          <div className="grid grid-cols-3 gap-2">
            {[
              { Icon: Landmark, label: 'Filings' },
              { Icon: BookOpenCheck, label: 'Reports' },
              { Icon: Newspaper, label: 'News' },
            ].map(({ Icon, label }) => (
              <div key={label} className="flex items-center gap-2 border border-line px-2.5 py-2 text-xs text-muted">
                <Icon size={13} aria-hidden /> {label}
              </div>
            ))}
          </div>
          <p className="mt-2 font-mono text-[0.65rem] uppercase tracking-wider text-faint">Run in parallel</p>
        </Stage>

        <Stage index={3} active={active === 3} icon={<ShieldCheck size={16} />} title="Verification Agent" io="Evidence to status">
          <div className="grid grid-cols-2 gap-x-3 gap-y-2">
            {STATUSES.map((s) => (
              <div key={s} className="flex items-center gap-2 text-xs text-muted">
                <span className={`h-2 w-2 ${STATUS_COLOR[s]}`} aria-hidden />
                {STATUS_LABEL[s]}
              </div>
            ))}
          </div>
        </Stage>

        <Stage index={4} active={active === 4} icon={<FileText size={16} />} title="Investment Memo Writer" io="Findings to memo">
          <p className="text-xs text-muted">Structured memo with an evidence reference for every finding.</p>
        </Stage>
      </div>
    </figure>
  )
}
