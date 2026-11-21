import { ArrowRight } from 'lucide-react'
import { LinkButton } from '../ui/Button'

export function FinalCta() {
  return (
    <section className="relative overflow-hidden">
      <div className="grid-bg pointer-events-none absolute inset-0 opacity-30" aria-hidden />
      <div className="relative mx-auto grid max-w-grid items-end gap-10 px-5 py-24 md:px-8 lg:grid-cols-[1.3fr_1fr] lg:py-32">
        <h2 className="font-display text-display-xl font-bold">Fact-check every pitch claim.</h2>
        <div>
          <p className="max-w-md text-lg leading-relaxed text-muted">
            Turn startup pitch decks into structured, evidence-backed investment research.
          </p>
          <LinkButton to="/app/new" size="lg" className="mt-8">
            Start a due diligence review <ArrowRight size={16} aria-hidden />
          </LinkButton>
        </div>
      </div>
    </section>
  )
}
