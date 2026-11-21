import {
  GitCompare,
  FileSearch,
  Globe,
  Quote,
  Scale,
  ScanSearch,
  ShieldAlert,
  Presentation,
  type LucideIcon,
} from 'lucide-react'

const ITEMS: { Icon: LucideIcon; title: string; body: string }[] = [
  { Icon: Presentation, title: 'Pitch deck intelligence', body: 'Reads PDF and PPTX decks and keeps track of the slide behind every statement.' },
  { Icon: ScanSearch, title: 'Claim extraction', body: 'Separates individual, checkable claims about revenue, market, traction and technology.' },
  { Icon: Globe, title: 'Parallel web research', body: 'Investigates many claims at once across filings, reports, company sites and news.' },
  { Icon: FileSearch, title: 'Evidence verification', body: 'Compares each claim with collected evidence and records what supports or contradicts it.' },
  { Icon: Scale, title: 'Source credibility assessment', body: 'Rates how much weight a source deserves, so a regulatory filing and a blog post are not treated alike.' },
  { Icon: GitCompare, title: 'Contradiction detection', body: 'Flags claims that conflict with evidence, and claims that conflict with each other.' },
  { Icon: ShieldAlert, title: 'Investment risk analysis', body: 'Summarises where unsupported or exaggerated claims create risk for an investment case.' },
  { Icon: Quote, title: 'Citation-backed reporting', body: 'Produces a memo in which every finding links to its evidence references.' },
]

export function Capabilities() {
  return (
    <section id="capabilities" className="border-b border-line bg-bg-2">
      <div className="mx-auto max-w-grid px-5 py-20 md:px-8 lg:py-28">
        <div className="max-w-2xl">
          <p className="label mb-5 !text-accent">Research capabilities</p>
          <h2 className="font-display text-display-lg font-bold">What the platform examines</h2>
        </div>

        <dl className="mt-14 grid gap-px border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
          {ITEMS.map(({ Icon, title, body }, i) => (
            <div key={title} className="flex min-h-[220px] flex-col bg-bg-2 p-6">
              <div className="flex items-center justify-between">
                <Icon size={20} className="text-accent" aria-hidden />
                <span className="font-mono text-xs text-faint">{String(i + 1).padStart(2, '0')}</span>
              </div>
              <dt className="mt-auto pt-10 font-display text-lg font-semibold">{title}</dt>
              <dd className="mt-2 text-sm leading-relaxed text-muted">{body}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  )
}
