import { Link } from 'react-router-dom'

export function LogoMark({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" fill="#F15A35" />
      <path d="M8 8h16v4H12v3h9v4h-9v5H8z" fill="#0B0B0C" />
    </svg>
  )
}

export function Logo({ to = '/' }: { to?: string }) {
  return (
    <Link to={to} className="inline-flex items-center gap-2.5" aria-label="Investment Intelligence, home">
      <LogoMark />
      <span className="font-display text-[0.95rem] font-semibold tracking-tight">Investment Intelligence</span>
    </Link>
  )
}
