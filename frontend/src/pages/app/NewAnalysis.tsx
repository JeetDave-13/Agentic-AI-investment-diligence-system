import { useRef, useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { FileText, Loader2, UploadCloud, X } from 'lucide-react'
import { api, ApiError } from '../../lib/api'
import { formatBytes } from '../../lib/format'
import { Button } from '../../components/ui/Button'
import { TextArea, TextField } from '../../components/ui/Field'
import { PageHeader } from '../../components/ui/PageHeader'

const MAX_MB = 25 // keep in sync with MAX_UPLOAD_MB in backend/.env.example
const ALLOWED = ['.pdf', '.pptx']

function validate(file: File): string | null {
  const name = file.name.toLowerCase()
  if (!ALLOWED.some((ext) => name.endsWith(ext))) return 'Only PDF and PPTX files are accepted.'
  if (file.size === 0) return 'This file is empty.'
  if (file.size > MAX_MB * 1024 * 1024) return `This file is ${formatBytes(file.size)}. The limit is ${MAX_MB} MB.`
  return null
}

export default function NewAnalysis() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)

  const [file, setFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)
  const [company, setCompany] = useState('')
  const [companyError, setCompanyError] = useState<string | undefined>()
  const [context, setContext] = useState('')
  const [dragging, setDragging] = useState(false)
  const [progress, setProgress] = useState<number | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)

  const uploading = progress !== null

  function pick(next: File | undefined) {
    if (!next) return
    const problem = validate(next)
    setFileError(problem)
    setFile(problem ? null : next)
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    pick(e.dataTransfer.files[0])
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setSubmitError(null)
    let ok = true
    if (!company.trim()) {
      setCompanyError('Enter the company name.')
      ok = false
    } else setCompanyError(undefined)
    if (!file) {
      setFileError('Choose a pitch deck to upload.')
      ok = false
    }
    if (!ok || !file) return

    setProgress(0)
    try {
      const created = await api.createAnalysis({ companyName: company.trim(), context: context.trim(), file }, setProgress)
      await queryClient.invalidateQueries({ queryKey: ['analyses'] })
      navigate(`/app/analyses/${created.id}/pipeline`)
    } catch (err) {
      setSubmitError(err instanceof ApiError ? err.message : 'The upload failed. Try again.')
      setProgress(null)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="New analysis"
        title="Upload a pitch deck"
        description="Add the deck and the company name. Claims are extracted from the slides and researched against external sources."
      />

      <form onSubmit={onSubmit} noValidate className="grid gap-10 lg:grid-cols-[1.2fr_1fr]">
        <div>
          <p className="label mb-2">Pitch deck</p>
          <div
            onDragOver={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            className={`border border-dashed px-6 py-14 text-center transition-colors ${
              dragging ? 'border-accent bg-accent/5' : fileError ? 'border-contradicted' : 'border-line-strong bg-bg-2'
            }`}
          >
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.pptx,application/pdf,application/vnd.openxmlformats-officedocument.presentationml.presentation"
              className="sr-only"
              id="deck"
              onChange={(e) => pick(e.target.files?.[0])}
              disabled={uploading}
            />
            {!file ? (
              <>
                <UploadCloud size={28} className="mx-auto text-muted" aria-hidden />
                <p className="mt-4 text-sm">Drag a PDF or PPTX here</p>
                <p className="mt-1 text-xs text-faint">Maximum {MAX_MB} MB</p>
                <Button type="button" variant="secondary" className="mt-6" onClick={() => inputRef.current?.click()}>
                  Choose file
                </Button>
              </>
            ) : (
              <div className="flex items-center justify-between gap-4 text-left">
                <div className="flex min-w-0 items-center gap-3">
                  <FileText size={20} className="shrink-0 text-accent" aria-hidden />
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{file.name}</p>
                    <p className="font-mono text-xs text-faint">{formatBytes(file.size)}</p>
                  </div>
                </div>
                {!uploading && (
                  <button
                    type="button"
                    className="p-1.5 text-muted hover:text-ink"
                    aria-label="Remove file"
                    onClick={() => {
                      setFile(null)
                      if (inputRef.current) inputRef.current.value = ''
                    }}
                  >
                    <X size={16} />
                  </button>
                )}
              </div>
            )}
          </div>
          {fileError && (
            <p role="alert" className="mt-2 text-xs text-contradicted">
              {fileError}
            </p>
          )}

          {uploading && (
            <div className="mt-5" role="status" aria-live="polite">
              <div className="mb-2 flex justify-between font-mono text-xs text-muted">
                <span>Uploading</span>
                <span>{Math.round((progress ?? 0) * 100)}%</span>
              </div>
              <div className="h-1 bg-line">
                <div className="h-full bg-accent transition-[width] duration-150" style={{ width: `${(progress ?? 0) * 100}%` }} />
              </div>
            </div>
          )}
        </div>

        <div className="space-y-6">
          <TextField
            id="company"
            label="Company name"
            placeholder="Company name"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            error={companyError}
            disabled={uploading}
            required
          />
          <TextArea
            id="context"
            label="Context (optional)"
            placeholder="Funding stage, sector or questions you want checked first"
            hint="Shared with the agents to focus the research."
            value={context}
            onChange={(e) => setContext(e.target.value)}
            disabled={uploading}
            maxLength={4000}
          />

          {submitError && (
            <p role="alert" className="border border-contradicted/40 bg-contradicted/5 px-3 py-2.5 text-sm text-contradicted">
              {submitError}
            </p>
          )}

          <Button type="submit" size="lg" disabled={uploading} className="w-full">
            {uploading ? (
              <>
                <Loader2 size={16} className="animate-spin" aria-hidden /> Uploading
              </>
            ) : (
              'Start analysis'
            )}
          </Button>
        </div>
      </form>
    </>
  )
}
