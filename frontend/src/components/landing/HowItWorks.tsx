import { ArrowDown, FileText, Globe, ScanSearch, ShieldCheck, type LucideIcon } from 'lucide-react'

interface Step {
  n: string
  Icon: LucideIcon
  title: string
  body: string
  input: string
  output: string
}

const STEPS: Step[] = [
  {
    n: '01',
    Icon: ScanSearch,
    title: 'Claims Analyst',
    body: 'Reads every slide and separates verifiable business claims from narrative, keeping the slide each claim came from.',
    input: 'Pitch deck slides',
    output: 'Claims with slide references',
  },
  {
    n: '02',
    Icon: Globe,
    title: 'Research Agents',
    body: 'Investigate claims in parallel across filings, industry reports, company websites and news, then collect the sources.',
    input: 'Extracted claims',
    output: 'Evidence with source URLs',
  },
  {
    n: '03',
    Icon: ShieldCheck,
    title: 'Verification Agent',
    body: 'Weighs supporting and contradicting evidence, rates source credibility and assigns a verification status to each claim.',
    input: 'Claims and evidence',
    output: 'Status and confidence per claim',
  },
  {
    n: '04',
    Icon: FileText,
    title: 'Investment Memo Writer',
    body: 'Compiles findings into a structured memo where every statement points back to its evidence.',
    input: 'Verified findings',
    output: 'Citation-backed memo',
  },
]

export function HowItWorks() {
  return (
    <section id="how-it-works" className="border-b border-line">
      <div className="mx-auto max-w-grid px-5 py-20 md:px-8 lg:py-28">
        <div className="grid gap-6 lg:grid-cols-[1fr_1.2fr] lg:gap-16">
          <div>
            <p className="label mb-5 !text-accent">How it works</p>
            <h2 className="font-display text-display-lg font-bold">Four agents, one evidence trail</h2>
          </div>
          <p className="self-end text-base leading-relaxed text-muted">
            Each stage hands structured output to the next. Nothing is summarised without a source, so an
            analyst can trace any finding back to the slide and the evidence behind it.
          </p>
        </div>

        <ol className="mt-14 grid border-l border-t border-line md:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(({ n, Icon, title, body, input, output }) => (
            <li key={n} className="flex flex-col border-b border-r border-line p-6">
              <div className="flex items-center justify-between">
                <span className="font-mono text-sm text-accent">{n}</span>
                <Icon size={18} className="text-muted" aria-hidden />
              </div>
              <h3 className="mt-8 font-display text-display-md font-semibold">{title}</h3>
              <p className="mt-3 flex-1 text-sm leading-relaxed text-muted">{body}</p>
              <div className="mt-8 border border-line bg-bg-2 font-mono text-xs">
                <div className="px-3 py-2.5">
                  <span className="text-faint">IN </span>
                  <span className="text-ink">{input}</span>
                </div>
                <div className="flex items-center justify-center border-y border-line py-1 text-accent" aria-hidden>
                  <ArrowDown size={12} />
                </div>
                <div className="px-3 py-2.5">
                  <span className="text-faint">OUT </span>
                  <span className="text-ink">{output}</span>
                </div>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}
