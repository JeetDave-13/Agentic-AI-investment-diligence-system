import type { AgentId, ClaimCategory, VerificationStatus } from './types'

export function formatDate(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export const STATUS_LABEL: Record<VerificationStatus, string> = {
  supported: 'Supported',
  contradicted: 'Contradicted',
  unverifiable: 'Unverifiable',
  needs_review: 'Needs human review',
}

export const CATEGORY_LABEL: Record<ClaimCategory, string> = {
  market_size: 'Market size',
  financials: 'Financials',
  market: 'Market',
  financial: 'Financial',
  traction: 'Traction',
  technology: 'Technology',
  competition: 'Competition',
  team: 'Team',
  business_model: 'Business model',
  other: 'Other',
}

export const AGENT_LABEL: Record<AgentId, string> = {
  claims_analyst: 'Claims Analyst',
  research_agents: 'Research Agents',
  verification_agent: 'Verification Agent',
  consistency_agent: 'Consistency Analyst',
  memo_writer: 'Investment Memo Writer',
}

export const AGENT_ORDER: AgentId[] = [
  'claims_analyst',
  'research_agents',
  'verification_agent',
  'consistency_agent',
  'memo_writer',
]
