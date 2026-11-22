// DEVELOPMENT PREVIEW DATA.
// Everything here is illustrative. It exists so screens can be reviewed before the
// agents are implemented. It is never mixed with live data and is always shown
// next to a "Sample data" notice. Source links point to public landing pages so
// that every link works, they do not document the fictional company below.

import type { Analysis, AgentEvent, Claim, Evidence, Memo } from './types'

export const SAMPLE_ID = 'sample'

export const sampleAnalysis: Analysis = {
  id: SAMPLE_ID,
  company_name: 'Northfield Robotics (sample)',
  context: 'Fictional company used for interface preview only.',
  filename: 'northfield-robotics-seed-deck.pdf',
  status: 'completed',
  claim_count: 6,
  created_at: '2026-01-01T09:00:00.000Z',
}

export const sampleClaims: Claim[] = [
  { id: 'c1', text: 'The global warehouse automation market is $50B today.', exact_quote: 'The global warehouse automation market is $50B today.', category: 'market', source_slide: 4, status: 'contradicted', confidence: 0.82 },
  { id: 'c2', text: 'Annual recurring revenue reached $2.1M in 2025.', exact_quote: 'Annual recurring revenue reached $2.1M in 2025.', category: 'financial', source_slide: 7, status: 'unverifiable', confidence: 0.4 },
  { id: 'c3', text: 'Three named competitors lack a vision-based picking system.', exact_quote: 'Three named competitors lack a vision-based picking system.', category: 'competition', source_slide: 9, status: 'needs_review', confidence: 0.55 },
  { id: 'c4', text: 'The CTO previously led a robotics team at a public company.', exact_quote: 'The CTO previously led a robotics team at a public company.', category: 'team', source_slide: 11, status: 'supported', confidence: 0.76 },
  { id: 'c5', text: 'Revenue is billed per robot per month.', exact_quote: 'Revenue is billed per robot per month.', category: 'business_model', source_slide: 6, status: 'supported', confidence: 0.9 },
  { id: 'c6', text: 'Pilot deployments are running at 12 customer sites.', exact_quote: 'Pilot deployments are running at 12 customer sites.', category: 'traction', source_slide: 8, status: 'unverifiable', confidence: 0.35 },
]

export const sampleEvidence: Evidence[] = [
  {
    id: 'e1',
    claim_id: 'c1',
    stance: 'contradicting',
    source_name: 'SEC EDGAR full text search',
    source_url: 'https://www.sec.gov/edgar/search/',
    published_date: null,
    credibility: 'high',
    credibility_note: 'Regulatory filings database. Primary source.',
    excerpt: 'Sample excerpt: filings searched for market size figures that differ from the deck.',
  },
  {
    id: 'e2',
    claim_id: 'c4',
    stance: 'supporting',
    source_name: 'Wikipedia',
    source_url: 'https://en.wikipedia.org/wiki/Robotics',
    published_date: null,
    credibility: 'medium',
    credibility_note: 'Open encyclopedia. Useful for context, not a primary source.',
    excerpt: 'Sample excerpt: background context for the claim about robotics leadership.',
  },
  {
    id: 'e3',
    claim_id: 'c3',
    stance: 'contradicting',
    source_name: 'Company website (sample)',
    source_url: 'https://example.com/',
    published_date: null,
    credibility: 'low',
    credibility_note: 'Self published marketing page. Treat as unverified.',
    excerpt: 'Sample excerpt: a competitor page that appears to describe a vision based system.',
  },
]

export const sampleEvents: AgentEvent[] = [
  { agent: 'claims_analyst', state: 'completed', progress: 100, activity: 'Extracted 6 claims from 12 slides', timestamp: '2026-01-01T09:00:20.000Z' },
  { agent: 'research_agents', state: 'completed', progress: 100, activity: 'Searched 3 source types in parallel', timestamp: '2026-01-01T09:01:40.000Z' },
  { agent: 'verification_agent', state: 'completed', progress: 100, activity: 'Compared claims against collected evidence', timestamp: '2026-01-01T09:02:10.000Z' },
  { agent: 'memo_writer', state: 'completed', progress: 100, activity: 'Memo drafted with evidence references', timestamp: '2026-01-01T09:02:40.000Z' },
]

export const sampleMemo: Memo = {
  company_overview: {
    heading: 'Company overview',
    body: 'Northfield Robotics is a fictional company. This memo is a development preview that shows how a generated memo is laid out.',
    claim_ids: [],
  },
  business_model: {
    heading: 'Business model',
    body: 'The deck states that customers are billed per robot per month. This claim was supported by the deck pricing slide.',
    claim_ids: ['c5'],
  },
  market_analysis: {
    heading: 'Market analysis',
    body: 'The deck states a $50B market. Collected evidence contradicts this figure. The claim needs an updated source before it can be relied on.',
    claim_ids: ['c1'],
  },
  financial_claims: {
    heading: 'Financial claims',
    body: 'Annual recurring revenue could not be verified from public sources. Request financial statements from the company.',
    claim_ids: ['c2'],
  },
  risk_assessment: {
    heading: 'Risk assessment',
    body: 'One contradicted market claim and two unverifiable traction and revenue claims. Findings support further questions to the founders, not an investment decision.',
    claim_ids: ['c1', 'c2', 'c6'],
    level: 'elevated',
  },
  pdf_url: null,
}
