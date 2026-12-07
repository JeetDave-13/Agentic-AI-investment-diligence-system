import type {
  Analysis,
  Claim,
  ConsistencyResponse,
  Evidence,
  Memo,
  RedFlagsResponse,
  VerificationResponse,
} from './types'

const BASE = '/api'

export type ApiErrorKind = 'network' | 'not_found' | 'unavailable' | 'validation' | 'http'

export class ApiError extends Error {
  kind: ApiErrorKind
  status?: number
  constructor(kind: ApiErrorKind, message: string, status?: number) {
    super(message)
    this.kind = kind
    this.status = status
  }
}

async function parseError(res: Response): Promise<ApiError> {
  let detail = ''
  try {
    const body = await res.json()
    detail = typeof body?.detail === 'string' ? body.detail : ''
  } catch {
    /* body was not JSON */
  }
  if (res.status === 404 || res.status === 405 || res.status === 501) {
    // FastAPI's default 404 detail is just "Not Found", which is not useful to show.
    const useful = detail && detail !== 'Not Found' && detail !== 'Method Not Allowed'
    return new ApiError('unavailable', useful ? detail : 'This endpoint is not available on the backend yet.', res.status)
  }
  if (res.status === 413 || res.status === 422) {
    return new ApiError('validation', detail || 'The request was rejected.', res.status)
  }
  return new ApiError('http', detail || `Request failed with status ${res.status}.`, res.status)
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, init)
  } catch {
    throw new ApiError('network', 'The backend could not be reached. Check that the API server is running.')
  }
  if (!res.ok) throw await parseError(res)
  return (await res.json()) as T
}

export const api = {
  health: () => request<{ status: 'ok'; environment: string }>('/health'),

  listAnalyses: () => request<Analysis[]>('/analyses'),
  getAnalysis: (id: string) => request<Analysis>(`/analyses/${id}`),
  rerunAnalysis: (id: string) =>
    request<{ analysis_id: string; status: 'queued' }>(`/analyses/${id}/rerun`, {
      method: 'POST',
    }),
  verifyAnalysis: (id: string) =>
    request<{ analysis_id: string; status: 'running' }>(`/analyses/${id}/verify`, {
      method: 'POST',
    }),
  getVerification: (id: string) =>
    request<VerificationResponse>(`/analyses/${id}/verification`),
  getConsistency: (id: string) =>
    request<ConsistencyResponse>(`/analyses/${id}/consistency`),
  getRedFlags: (id: string) =>
    request<RedFlagsResponse>(`/analyses/${id}/red-flags`),

  /** Upload with progress. fetch has no upload progress, so XHR is used. */
  createAnalysis(
    input: { companyName: string; context: string; file: File },
    onProgress: (fraction: number) => void,
    signal?: AbortSignal,
  ): Promise<Analysis> {
    return new Promise((resolve, reject) => {
      const form = new FormData()
      form.append('company_name', input.companyName)
      if (input.context) form.append('context', input.context)
      form.append('file', input.file)

      const xhr = new XMLHttpRequest()
      xhr.open('POST', `${BASE}/analyses`)
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) onProgress(e.loaded / e.total)
      }
      xhr.onload = () => {
        let body: unknown = null
        try {
          body = JSON.parse(xhr.responseText)
        } catch {
          /* ignore */
        }
        if (xhr.status >= 200 && xhr.status < 300) return resolve(body as Analysis)
        const detail = (body as { detail?: unknown } | null)?.detail
        const message = typeof detail === 'string' ? detail : `Upload failed with status ${xhr.status}.`
        reject(new ApiError(xhr.status === 413 || xhr.status === 422 ? 'validation' : 'http', message, xhr.status))
      }
      xhr.onerror = () => reject(new ApiError('network', 'The backend could not be reached. Check that the API server is running.'))
      xhr.onabort = () => reject(new ApiError('http', 'Upload cancelled.'))
      signal?.addEventListener('abort', () => xhr.abort())
      xhr.send(form)
    })
  },

  getClaims: async (id: string) => {
    const response = await request<{
      claims: Array<{
        claim_id: string
        claim_text: string
        category: Claim['category']
        slide_number: number
        exact_quote: string
        context: string | null
        status: Claim['status']
        confidence: number | null
      }>
    }>(`/analyses/${id}/claims`)
    return response.claims.map((claim) => ({
      id: claim.claim_id,
      text: claim.claim_text,
      category: claim.category,
      source_slide: claim.slide_number,
      exact_quote: claim.exact_quote,
      status: claim.status,
      confidence: claim.confidence,
    }))
  },
  getEvidence: async (id: string) => {
    const findings = await request<
      Array<{
        finding_id: string
        claim_id: string
        stance: 'supports' | 'contradicts' | 'neutral' | 'unclear'
        stance_rationale: string
        source_title: string
        source_url: string
        source_type: string
        publication_date: string | null
        credibility: Evidence['credibility']
        credibility_reason: string
        evidence_text: string
        limitations: string | null
      }>
    >(`/research/${id}/findings`)
    const mapped: Evidence[] = findings.map((finding) => {
      const stance: Evidence['stance'] =
        finding.stance === 'supports'
          ? 'supporting'
          : finding.stance === 'contradicts'
            ? 'contradicting'
            : 'neutral'
      return {
        id: finding.finding_id,
        claim_id: finding.claim_id,
        stance,
        stance_rationale: finding.stance_rationale,
        source_name: finding.source_title,
        source_url: finding.source_url,
        source_type: finding.source_type,
        published_date: finding.publication_date,
        credibility: finding.credibility,
        credibility_note: finding.credibility_reason,
        excerpt: finding.evidence_text,
        limitations: finding.limitations,
      }
    })
    return mapped
  },
  getMemo: (id: string) => request<Memo>(`/analyses/${id}/memo`),
  eventsUrl: (id: string) => `${BASE}/events/${id}`,
}
