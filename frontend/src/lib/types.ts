// Typed contracts for implemented API responses and the remaining preview screens.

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

export type AgentId =
  | 'claims_analyst'
  | 'research_agents'
  | 'verification_agent'
  | 'consistency_agent'
  | 'memo_writer'
export type AgentState = 'pending' | 'running' | 'completed' | 'failed'

/** Normalized UI state derived from workflow SSE events. */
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
export type VerificationRunStatus =
  | 'not_started'
  | 'running'
  | 'completed'
  | 'partial'
  | 'failed'
  | 'skipped'
  | 'incomplete'

export interface VerificationClaimResult {
  claim_id: string
  status: VerificationStatus | null
  confidence: number | null
  rationale: string | null
  evidence_ids: string[]
  limitations: string[]
  verdict_source: 'system' | 'analyst' | null
  needs_human_review_reason: string | null
  critic_output: unknown
  check_trace: unknown
  verification_error: string | null
}

export interface VerificationResponse {
  analysis_id: string
  summary: {
    status: VerificationRunStatus
    total_claims: number
    verified: number
    failed: number
    pending: number
    skipped: number
    by_status: Record<VerificationStatus, number>
  }
  claims: VerificationClaimResult[]
}

export type ConsistencyRunStatus =
  | 'not_started'
  | 'running'
  | 'completed'
  | 'partial'
  | 'failed'
  | 'skipped'
  | 'interrupted'
export type ConsistencyFindingKind = 'inconsistency' | 'coverage_warning'
export type ConsistencyAssessment =
  | 'confirmed_inconsistency'
  | 'possible_inconsistency'
  | 'coverage_warning'
export type ConsistencyCategory =
  | 'financial_inconsistency'
  | 'traction_inconsistency'
  | 'market_size_inconsistency'
  | 'conflicting_evidence'
  | 'unsupported_material_claim'
  | 'timeline_inconsistency'
  | 'research_coverage_limitation'
export type RedFlagSeverity = 'low' | 'medium' | 'high' | 'critical'

export interface ConsistencyEvidenceReference {
  kind: 'pitch_deck_claim' | 'research_finding'
  claim_id: string
  finding_id: string | null
  source_id: string | null
  source_url: string | null
  excerpt: string
  slide_number: number | null
}

export interface ConsistencyFinding {
  finding_id: string
  rule_id: string
  is_red_flag: boolean
  kind: ConsistencyFindingKind
  assessment_status: ConsistencyAssessment
  category: ConsistencyCategory
  severity: RedFlagSeverity
  title: string
  description: string
  related_claim_ids: string[]
  related_verification_result_ids: string[]
  supporting_finding_ids: string[]
  evidence_ids: string[]
  slide_numbers: number[]
  quoted_text: string[]
  evidence_references: ConsistencyEvidenceReference[]
  why_it_matters: string
  confidence: number
  recommended_human_review_action: string
}

export interface ConsistencyRunSummary {
  status: ConsistencyRunStatus
  started_at: string | null
  finished_at: string | null
  total_findings: number
  red_flag_count: number
  coverage_warning_count: number
  failed_checks: number
  error_message: string | null
}

export interface ConsistencyResponse {
  analysis_id: string
  run: ConsistencyRunSummary
  findings: ConsistencyFinding[]
}

export interface RedFlagsResponse {
  analysis_id: string
  run: ConsistencyRunSummary
  red_flags: ConsistencyFinding[]
}

export type ClaimCategory =
  | 'market_size'
  | 'financials'
  | 'market'
  | 'financial'
  | 'traction'
  | 'technology'
  | 'competition'
  | 'team'
  | 'business_model'
  | 'other'

/** Claim returned by GET /claims/:analysis_id, with verification fields still empty. */
export interface Claim {
  id: string
  text: string
  category: ClaimCategory
  /** 1-based slide or page number */
  source_slide: number | null
  /** Verbatim text quoted from the source slide */
  exact_quote: string
  /** null while verification has not finished */
  status: VerificationStatus | null
  /** 0 to 1. Independent of status. Null when not available. */
  confidence: number | null
}

export type Stance = 'supporting' | 'contradicting' | 'neutral'
export type Credibility = 'high' | 'medium' | 'low' | 'unrated'

/** GET /api/analyses/:id/evidence (not implemented) */
export interface Evidence {
  id: string
  claim_id: string
  stance: Stance
  stance_rationale?: string
  source_name: string
  source_url: string
  source_type?: string
  published_date: string | null
  credibility: Credibility
  credibility_note: string
  excerpt: string
  limitations?: string | null
}

export type RiskLevel = 'low' | 'moderate' | 'elevated' | 'high'

export interface MemoSection {
  heading: string
  body: string
  /** claim ids this section relies on */
  claim_ids: string[]
}

/** GET /api/analyses/:id/memo (not implemented) */
export interface Memo {
  company_overview: MemoSection
  business_model: MemoSection
  market_analysis: MemoSection
  financial_claims: MemoSection
  risk_assessment: MemoSection & { level: RiskLevel }
  /** Exported PDF location when the backend can generate it, otherwise null */
  pdf_url: string | null
}
