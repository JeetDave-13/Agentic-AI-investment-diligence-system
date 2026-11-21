import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useMatch } from 'react-router-dom'
import {
  Activity,
  FilePlus2,
  FileText,
  LayoutDashboard,
  ListChecks,
  Menu,
  ScanSearch,
  ShieldCheck,
  X,
  type LucideIcon,
} from 'lucide-react'
import { Logo } from './Logo'

interface Item {
  to: string
  label: string
  Icon: LucideIcon
  end?: boolean
}

function SideLink({ to, label, Icon, end }: Item) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        `flex items-center gap-3 border-l-2 px-5 py-2.5 text-sm transition-colors ${
          isActive ? 'border-accent bg-surface text-ink' : 'border-transparent text-muted hover:bg-bg-2 hover:text-ink'
        }`
      }
    >
      <Icon size={16} aria-hidden />
      {label}
    </NavLink>
  )
}

function Sidebar() {
  const match = useMatch('/app/analyses/:id/*')
  const id = match?.params.id
  const analysisItems: Item[] = id
    ? [
        { to: `/app/analyses/${id}/pipeline`, label: 'Analysis pipeline', Icon: Activity },
        { to: `/app/analyses/${id}/claims`, label: 'Claims explorer', Icon: ListChecks },
        { to: `/app/analyses/${id}/evidence`, label: 'Evidence research', Icon: ScanSearch },
        { to: `/app/analyses/${id}/verification`, label: 'Verification results', Icon: ShieldCheck },
        { to: `/app/analyses/${id}/memo`, label: 'Investment memo', Icon: FileText },
      ]
    : []

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center border-b border-line px-5">
        <Logo to="/" />
      </div>
      <nav aria-label="Workspace" className="flex-1 overflow-y-auto py-4">
        <p className="label px-5 pb-2">Workspace</p>
        <SideLink to="/app" label="Dashboard" Icon={LayoutDashboard} end />
        <SideLink to="/app/new" label="New analysis" Icon={FilePlus2} />
        {analysisItems.length > 0 && (
          <>
            <p className="label mt-6 px-5 pb-2">{id === 'sample' ? 'Sample analysis' : 'Analysis'}</p>
            {analysisItems.map((item) => (
              <SideLink key={item.to} {...item} />
            ))}
          </>
        )}
      </nav>
    </div>
  )
}

export function AppShell() {
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => setOpen(false), [pathname])

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[260px_1fr]">
      <aside className="sticky top-0 hidden h-screen border-r border-line bg-bg-2 lg:block">
        <Sidebar />
      </aside>

      <div className="flex min-h-screen flex-col">
        <header className="flex h-14 items-center justify-between border-b border-line px-5 lg:hidden">
          <Logo to="/" />
          <button
            className="inline-flex h-9 w-9 items-center justify-center border border-line-strong"
            aria-label={open ? 'Close navigation' : 'Open navigation'}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <X size={18} /> : <Menu size={18} />}
          </button>
        </header>
        {open && (
          <div className="border-b border-line bg-bg-2 lg:hidden">
            <Sidebar />
          </div>
        )}
        <main id="main" className="mx-auto w-full max-w-[1100px] flex-1 px-5 py-8 md:px-10 md:py-12">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
