import type { InputHTMLAttributes, TextareaHTMLAttributes } from 'react'

const control =
  'w-full rounded border border-line-strong bg-bg-2 px-3 text-sm text-ink placeholder:text-faint hover:border-faint focus:border-accent focus:outline-none'

interface Shared {
  label: string
  hint?: string
  error?: string
}

export function TextField({
  label,
  hint,
  error,
  id,
  ...rest
}: Shared & InputHTMLAttributes<HTMLInputElement> & { id: string }) {
  return (
    <div>
      <label htmlFor={id} className="label mb-2 block">
        {label}
      </label>
      <input id={id} aria-invalid={!!error} aria-describedby={error ? `${id}-err` : undefined} className={`${control} h-10`} {...rest} />
      {hint && !error && <p className="mt-1.5 text-xs text-faint">{hint}</p>}
      {error && (
        <p id={`${id}-err`} className="mt-1.5 text-xs text-contradicted">
          {error}
        </p>
      )}
    </div>
  )
}

export function TextArea({
  label,
  hint,
  id,
  ...rest
}: Shared & TextareaHTMLAttributes<HTMLTextAreaElement> & { id: string }) {
  return (
    <div>
      <label htmlFor={id} className="label mb-2 block">
        {label}
      </label>
      <textarea id={id} className={`${control} min-h-24 py-2.5`} {...rest} />
      {hint && <p className="mt-1.5 text-xs text-faint">{hint}</p>}
    </div>
  )
}
