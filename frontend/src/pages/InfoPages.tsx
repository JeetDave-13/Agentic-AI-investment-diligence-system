import type { ReactNode } from 'react'
import { LinkButton } from '../components/ui/Button'

function InfoLayout({ eyebrow, title, children }: { eyebrow: string; title: string; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-3xl px-5 py-16 md:px-8 md:py-24">
      <p className="label mb-4 !text-accent">{eyebrow}</p>
      <h1 className="font-display text-display-lg font-bold">{title}</h1>
      <div className="mt-10 space-y-6 text-[0.95rem] leading-relaxed text-muted">{children}</div>
    </div>
  )
}

const h2 = 'font-display text-xl font-semibold text-ink pt-6'
const code = 'border border-line bg-bg-2 px-1.5 py-0.5 font-mono text-[0.8rem] text-ink'

export function DocsPage() {
  const rows: [string, string, string][] = [
    ['GET /api/health', 'Service health', 'Implemented'],
    ['GET /api/analyses', 'List analyses', 'Implemented'],
    ['POST /api/analyses', 'Upload a pitch deck (PDF or PPTX)', 'Implemented'],
    ['GET /api/analyses/{id}', 'Get one analysis', 'Implemented'],
    ['GET /api/analyses/{id}/events', 'Server-Sent Events for agent progress', 'Pending'],
    ['GET /api/analyses/{id}/claims', 'Extracted claims and statuses', 'Pending'],
    ['GET /api/analyses/{id}/evidence', 'Evidence per claim', 'Pending'],
    ['GET /api/analyses/{id}/memo', 'Structured investment memo', 'Pending'],
  ]
  return (
    <InfoLayout eyebrow="Documentation" title="How the platform fits together">
      <p>
        Investment Intelligence extracts claims from a startup pitch deck, researches evidence for each one, verifies the
        claims and writes a citation-backed memo. It supports investment research and does not make investment decisions.
      </p>
      <h2 className={h2}>Project status</h2>
      <p>
        The interface and the API contract are complete. The agent pipeline that produces claims, evidence and memos is
        still being built, so screens that depend on it show an explicit unavailable state. A clearly labelled
        development preview with sample data lets you review those screens in the meantime.
      </p>
      <div className="overflow-x-auto border border-line">
        <table className="w-full min-w-[520px] text-left text-sm">
          <thead>
            <tr className="border-b border-line bg-bg-2">
              <th className="label px-4 py-3 font-normal">Endpoint</th>
              <th className="label px-4 py-3 font-normal">Purpose</th>
              <th className="label px-4 py-3 font-normal">Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([e, p, s]) => (
              <tr key={e} className="border-b border-line last:border-b-0">
                <td className="px-4 py-3 font-mono text-xs text-ink">{e}</td>
                <td className="px-4 py-3">{p}</td>
                <td className={`px-4 py-3 text-xs ${s === 'Implemented' ? 'text-supported' : 'text-unverifiable'}`}>{s}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h2 className={h2}>Running locally</h2>
      <p>
        Start the API with <code className={code}>uvicorn app.main:app --reload</code> from the backend folder, then run{' '}
        <code className={code}>npm run dev</code> in the frontend folder. The dev server proxies <code className={code}>/api</code> to port 8000.
      </p>
      <div className="pt-4">
        <LinkButton to="/app/new">Analyze a pitch deck</LinkButton>
      </div>
    </InfoLayout>
  )
}

export function ContactPage() {
  const email = import.meta.env.VITE_CONTACT_EMAIL as string | undefined
  return (
    <InfoLayout eyebrow="Contact" title="Get in touch">
      {email ? (
        <p>
          Email <a className="text-ink underline underline-offset-4 hover:text-accent" href={`mailto:${email}`}>{email}</a>.
        </p>
      ) : (
        <p>
          No contact channel has been configured for this deployment. Set <code className={code}>VITE_CONTACT_EMAIL</code> in
          the frontend environment to show an address here.
        </p>
      )}
    </InfoLayout>
  )
}

export function PrivacyPage() {
  return (
    <InfoLayout eyebrow="Legal" title="Privacy">
      <p className="border border-unverifiable/40 bg-unverifiable/5 px-4 py-3 text-sm text-unverifiable">
        Development draft. This text describes the current software and is not legal advice. Replace it before a public launch.
      </p>
      <p>Uploaded pitch decks are stored on the server that runs the API. They are not sent anywhere by the frontend.</p>
      <p>The frontend includes no analytics or advertising trackers. It loads fonts from Google Fonts.</p>
      <p>When research agents are enabled, claim text may be sent to search providers and language model providers to gather evidence.</p>
    </InfoLayout>
  )
}

export function TermsPage() {
  return (
    <InfoLayout eyebrow="Legal" title="Terms">
      <p className="border border-unverifiable/40 bg-unverifiable/5 px-4 py-3 text-sm text-unverifiable">
        Development draft. This text is not legal advice. Replace it before a public launch.
      </p>
      <p>The software is provided as is. Outputs are research aids and can be incomplete or wrong.</p>
      <p>Nothing produced by the platform is investment advice. Verify findings independently before relying on them.</p>
    </InfoLayout>
  )
}

export function SignInPage() {
  return (
    <InfoLayout eyebrow="Sign in" title="Accounts are not enabled yet">
      <p>This version runs as a single local analyst workspace, so there is nothing to sign in to. Multi-user accounts are planned.</p>
      <div className="pt-2">
        <LinkButton to="/app">Open workspace</LinkButton>
      </div>
    </InfoLayout>
  )
}

export function NotFoundPage() {
  return (
    <InfoLayout eyebrow="404" title="Page not found">
      <p>That page does not exist.</p>
      <div className="pt-2">
        <LinkButton to="/">Back to home</LinkButton>
      </div>
    </InfoLayout>
  )
}
