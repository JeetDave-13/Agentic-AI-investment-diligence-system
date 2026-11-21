import { useEffect, useState } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { Menu, X } from 'lucide-react'
import { LinkButton } from '../ui/Button'
import { Logo } from './Logo'

const NAV = [
  { label: 'Overview', to: '/#overview' },
  { label: 'How it works', to: '/#how-it-works' },
  { label: 'Research capabilities', to: '/#capabilities' },
]

/** Router links do not scroll to hashes by themselves. */
function ScrollToHash() {
  const { pathname, hash } = useLocation()
  useEffect(() => {
    if (hash) {
      const el = document.getElementById(hash.slice(1))
      if (el) {
        el.scrollIntoView()
        return
      }
    }
    window.scrollTo(0, 0)
  }, [pathname, hash])
  return null
}

function Nav() {
  const [open, setOpen] = useState(false)
  const { pathname, hash } = useLocation()
  useEffect(() => setOpen(false), [pathname, hash])

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-bg/95 backdrop-blur-sm">
      <div className="mx-auto flex h-16 max-w-grid items-center justify-between px-5 md:px-8">
        <Logo />
        <nav aria-label="Primary" className="hidden items-center gap-8 md:flex">
          {NAV.map((item) => (
            <Link key={item.to} to={item.to} className="text-sm text-muted transition-colors hover:text-ink">
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="hidden items-center gap-3 md:flex">
          <LinkButton to="/signin" variant="ghost">
            Sign in
          </LinkButton>
          <LinkButton to="/app/new">Get started</LinkButton>
        </div>
        <button
          className="inline-flex h-9 w-9 items-center justify-center border border-line-strong md:hidden"
          aria-label={open ? 'Close menu' : 'Open menu'}
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? <X size={18} /> : <Menu size={18} />}
        </button>
      </div>
      {open && (
        <div className="border-t border-line bg-bg px-5 pb-5 md:hidden">
          <nav aria-label="Mobile" className="flex flex-col">
            {NAV.map((item) => (
              <Link key={item.to} to={item.to} className="border-b border-line py-3 text-sm text-muted">
                {item.label}
              </Link>
            ))}
            <Link to="/signin" className="border-b border-line py-3 text-sm text-muted">
              Sign in
            </Link>
          </nav>
          <LinkButton to="/app/new" className="mt-4 w-full">
            Get started
          </LinkButton>
        </div>
      )}
    </header>
  )
}

function Footer() {
  const col = 'flex flex-col gap-3 text-sm'
  const link = 'text-muted transition-colors hover:text-ink'
  return (
    <footer className="border-t border-line bg-bg-2">
      <div className="mx-auto grid max-w-grid gap-10 px-5 py-14 md:grid-cols-[1.4fr_1fr_1fr_1fr] md:px-8">
        <div>
          <Logo />
          <p className="mt-4 max-w-xs text-sm leading-relaxed text-muted">
            Evidence-backed research for pitch deck due diligence. It supports analysts and does not make
            investment decisions.
          </p>
        </div>
        <div>
          <p className="label mb-4">Platform</p>
          <div className={col}>
            <Link className={link} to="/#overview">Overview</Link>
            <Link className={link} to="/#how-it-works">How it works</Link>
            <Link className={link} to="/#capabilities">Research capabilities</Link>
          </div>
        </div>
        <div>
          <p className="label mb-4">Resources</p>
          <div className={col}>
            <Link className={link} to="/docs">Documentation</Link>
            <Link className={link} to="/contact">Contact</Link>
          </div>
        </div>
        <div>
          <p className="label mb-4">Legal</p>
          <div className={col}>
            <Link className={link} to="/privacy">Privacy</Link>
            <Link className={link} to="/terms">Terms</Link>
          </div>
        </div>
      </div>
    </footer>
  )
}

export function MarketingLayout() {
  return (
    <div className="min-h-screen">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:bg-accent focus:px-3 focus:py-2 focus:text-accent-ink"
      >
        Skip to content
      </a>
      <ScrollToHash />
      <Nav />
      <main id="main">
        <Outlet />
      </main>
      <Footer />
    </div>
  )
}
