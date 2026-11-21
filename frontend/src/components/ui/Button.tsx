import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Link, type LinkProps } from 'react-router-dom'

type Variant = 'primary' | 'secondary' | 'ghost'
type Size = 'md' | 'lg'

const base =
  'inline-flex items-center justify-center gap-2 rounded font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-50 whitespace-nowrap'

const variants: Record<Variant, string> = {
  primary: 'bg-accent text-accent-ink hover:bg-[#ff6f4b] border border-accent',
  secondary: 'border border-line-strong text-ink hover:border-ink hover:bg-surface',
  ghost: 'text-muted hover:text-ink border border-transparent',
}
const sizes: Record<Size, string> = {
  md: 'h-9 px-4 text-sm',
  lg: 'h-11 px-5 text-[0.9375rem]',
}

const cls = (variant: Variant, size: Size, extra?: string) =>
  [base, variants[variant], sizes[size], extra].filter(Boolean).join(' ')

interface CommonProps {
  variant?: Variant
  size?: Size
  className?: string
  children: ReactNode
}

export function Button({
  variant = 'primary',
  size = 'md',
  className,
  children,
  ...rest
}: CommonProps & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button className={cls(variant, size, className)} {...rest}>
      {children}
    </button>
  )
}

export function LinkButton({
  variant = 'primary',
  size = 'md',
  className,
  children,
  ...rest
}: CommonProps & LinkProps) {
  return (
    <Link className={cls(variant, size, className)} {...rest}>
      {children}
    </Link>
  )
}

/** Plain anchor styled as a button, for in-page hash targets and external links. */
export function AnchorButton({
  variant = 'primary',
  size = 'md',
  className,
  children,
  ...rest
}: CommonProps & React.AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a className={cls(variant, size, className)} {...rest}>
      {children}
    </a>
  )
}
