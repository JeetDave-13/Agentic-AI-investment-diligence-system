# Verification Analyst

The Verification Analyst evaluates each stored claim after research is complete.
It is a diligence aid for analysts, not an investment decision-maker.

## Evidence boundary and ordering

Verification reads the original claim, its research task, persisted findings and
the stored content snapshot for each finding's source. It does not call research
providers, replace claims, or modify findings. Per-finding interpretation and the
optional contradiction critic use the existing model router; arithmetic,
numeric comparisons, verdict rules and confidence are computed in code.

The graph runs verification after research only when every task is terminal.
Terminal task statuses are:

- `evidence_found`
- `no_relevant_evidence`
- `provider_unavailable`
- `research_failed`
- `not_researchable`
- `budget_exhausted`

`queued` and `running` are nonterminal. Every claim must have exactly one
terminal research task. A missing, active or otherwise unmatched task blocks
verification. Provider and research failures are not contradictions. A claim
with no usable evidence is still evaluated and receives an `unverifiable`
result with the reason associated with its research status.

Claims are processed with `research_max_concurrency` bounded workers and a
per-claim timeout of `research_task_timeout_seconds`. One claim failure does not
discard other results. The failed claim retains null effective status and
confidence and receives a safe error message. `needs_review` is nonblocking.

## Persistence and reruns

`verification_results` stores one auditable result per analysis and claim,
including evidence IDs, verdict source, verifier trace and critic trace.
`analysis_claims.status` and `analysis_claims.confidence` contain the effective
system verdict for existing claim consumers. Original claim text and stored
research remain unchanged. `verification_error` is populated only when
verification fails for that claim.

A verification-only rerun deletes prior verification results and clears the
effective claim fields before processing. The unique analysis/claim constraint
prevents duplicate results. A research rerun invalidates prior verification
output and automatically verifies the refreshed evidence. If every claim fails, the
verification summary reports `failed`; the analysis does not report successful
verification merely because the graph reached its terminal event.

The summary reports total, verified, failed, pending and skipped counts, plus
counts for `supported`, `contradicted`, `unverifiable` and `needs_review`.
Completed runs attempt every claim, so their skipped count is zero.

## API

- `POST /api/analyses/{id}/verify` accepts a verification-only rerun with HTTP
  202. It returns 404 for an unknown analysis, 409 while the analysis is active
  or research is incomplete, and 422 when the analysis has no claims.
- `GET /api/analyses/{id}/verification` returns persisted per-claim outcomes,
  evidence IDs, limitations, verdict source, review reason, critic information,
  safe errors and summary counts.
- `GET /api/analyses/{id}/claims` is a backwards-compatible alias for
  `GET /claims/{analysis_id}` and now includes effective status and confidence.

Verification progress uses the existing persisted event table and SSE stream.
Events include `verification_agent_started`,
`claim_verification_started`, `claim_verification_completed`, and either
`verification_agent_completed` or `verification_agent_failed`. Each event
includes the analysis ID and verification-agent metadata. The final analysis
status and terminal `done` event are committed together.

If the process restarts during verification, the running analysis is marked
failed, unprocessed claims receive an interruption error, and persisted events
record the verification failure before the terminal analysis failure.

## Source independence

Registrable domains use the `tldextract` bundled Public Suffix List with private
suffixes enabled. Thus subdomains of one hosted tenant are grouped, while
different tenants under `blogspot.com`, `github.io`, `herokuapp.com` and
`pages.dev` remain independent. Suffix-list network URLs are disabled; the
snapshot is frozen at the installed dependency release and refreshes only when
the dependency is upgraded.

## Validation boundary

Pipeline integration tests use the real graph, parser, database persistence and
API, while mocking the model router and research providers and failing any real
network call. No real model or research provider has been exercised as part of
this implementation.
