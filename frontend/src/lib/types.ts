// Typed contracts for the FastAPI backend.
// Endpoints marked "pending" are not implemented in the backend yet.

export type AnalysisStatus = 'queued' | 'running' | 'completed' | 'failed'

/** GET /api/analyses, GET /api/analyses/:id, POST /api/analyses (implemented) */
export interface Analysis {
  id: string
  company_name: string
  context: string | null
  filename: string
  status: AnalysisStatus
  /** null until claim extraction has actually run */
  claim_count: number | null
  created_at: string
}

export type AgentId = 'claims_analyst' | 'research_agents' | 'verification_agent' | 'memo_writer'
export type AgentState = 'pending' | 'running' | 'completed' | 'failed'

/** SSE event on /api/analyses/:id/events (pending) */
export interface AgentEvent {
  agent: AgentId
  state: AgentState
  /** 0 to 100, null when the agent cannot report progress */
  progress: number | null
  /** Short human readable description of the current activity */
  activity: string | null
  timestamp: string
}

export type VerificationStatus = 'supported' | 'contradicted' | 'unverifiable' | 'needs_review'

export type ClaimCategory =
  | 'market'
  | 'financial'
  | 'traction'
  | 'technology'
  | 'competition'
  | 'team'
  | 'business_model'

/** GET /api/analyses/:id/claims (pending) */
export interface Claim {
  id: string
  text: string
  category: ClaimCategory
  /** 1-based slide or page number */
  source_slide: number | null
  /** null while verification has not finished */
  status: VerificationStatus | null
  /** 0 to 1. Independent of status. Null when not available. */
  confidence: number | null
}

export type Stance = 'supporting' | 'contradicting'
export type Credibility = 'high' | 'medium' | 'low' | 'unrated'

/** GET /api/analyses/:id/evidence (pending) */
export interface Evidence {
  id: string
  claim_id: string
  stance: Stance
  source_name: string
  source_url: string
  published_date: string | null
  credibility: Credibility
  credibility_note: string
  excerpt: string
}

export type RiskLevel = 'low' | 'moderate' | 'elevated' | 'high'

export interface MemoSection {
  heading: string
  body: string
  /** claim ids this section relies on */
  claim_ids: string[]
}

/** GET /api/analyses/:id/memo (pending) */
export interface Memo {
  company_overview: MemoSection
  business_model: MemoSection
  market_analysis: MemoSection
  financial_claims: MemoSection
  risk_assessment: MemoSection & { level: RiskLevel }
  /** Exported PDF location when the backend can generate it, otherwise null */
  pdf_url: string | null
}
