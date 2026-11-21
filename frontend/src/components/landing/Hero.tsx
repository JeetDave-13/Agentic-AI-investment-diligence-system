import { ArrowRight, ArrowDown } from 'lucide-react'
import { AnchorButton, LinkButton } from '../ui/Button'
import { PipelineVisual } from './PipelineVisual'

export function Hero() {
  return (
    <section id="overview" className="relative overflow-hidden border-b border-line">
      <div className="grid-bg pointer-events-none absolute inset-0 opacity-40" aria-hidden />
      <div className="relative mx-auto grid max-w-grid gap-14 px-5 pb-20 pt-16 md:px-8 lg:grid-cols-[1.15fr_0.85fr] lg:gap-16 lg:pb-28 lg:pt-24">
        <div className="flex flex-col justify-center">
          <p className="label mb-8 flex items-center gap-3 !text-accent">
            <span className="h-px w-8 bg-accent" aria-hidden />
            Investment due diligence
          </p>
          <h1 className="font-display text-display-xl font-bold">Due diligence in minutes, not weeks</h1>
          <p className="mt-8 max-w-xl text-lg leading-relaxed text-muted">
            Fact-check every pitch claim. Analyze startup pitch decks, investigate business claims and examine
            supporting evidence through specialized AI agents.
          </p>
          <div className="mt-10 flex flex-wrap gap-3">
            <LinkButton to="/app/new" size="lg">
              Analyze a pitch deck <ArrowRight size={16} aria-hidden />
            </LinkButton>
            <AnchorButton href="#how-it-works" variant="secondary" size="lg">
              Explore how it works <ArrowDown size={16} aria-hidden />
            </AnchorButton>
          </div>
          <p className="mt-10 max-w-md border-t border-line pt-5 text-sm leading-relaxed text-faint">
            Built to support investment research. Findings are evidence for an analyst to weigh, not
            investment decisions.
          </p>
        </div>
        <PipelineVisual />
      </div>
    </section>
  )
}
