# Architecture

## Analysis flow

```text
PDF/PPTX
  -> PyMuPDF/python-pptx parser
  -> Claims Analyst (atomic claims, original categories and exact deck quotes)
  -> Research task builder
  -> Six bounded research specialists in parallel
  -> Exact-source quote and URL validation
  -> Persist tasks, sources, findings and progress events
  -> Verification Analyst over stored evidence
  -> Terminal status and `done` event in one database transaction
```

The six specialist groups are market, financial, traction, product/technology,
competition and team. Stored categories are not rewritten: `market_size` routes
to market, `financials` routes to financial, and `other` creates a
`not_researchable` task. `business_model` routes to the market specialist.
Forward-looking claims are explicitly labeled and every resulting finding carries
a limitation that it cannot establish future outcomes.

The research runner bounds concurrency, tasks per analysis, analysis and task
duration, queries, source fetches, model calls and HTTP response bytes. It stores
task status transitions independently so partial provider or model failures do
not erase completed findings. On startup, analyses left running and their queued
or running research tasks are marked failed.

## Verification pipeline

Verification runs after research and before analysis completion. It starts only
when every task is terminal: `evidence_found`, `no_relevant_evidence`,
`provider_unavailable`, `research_failed`, `not_researchable`, or
`budget_exhausted`. `queued` and `running` are nonterminal, and each claim must
have exactly one terminal task. The same terminal set is used by the research
API and verifier.

The Verification Analyst loads claims, tasks, findings and the corresponding
stored source content. It does not call research providers, rewrite claims or
modify findings. The existing model router is used only for per-finding
interpretation and the optional contradiction critic. Arithmetic, numeric
comparison, verdict rules and confidence remain deterministic code. Source text,
deck text and rationales remain untrusted data.

Tasks with no usable evidence, provider failure, research failure or
unsupported researchability still produce `unverifiable` results with a
research-status-specific reason. A provider problem cannot produce
`contradicted`. Claims run with `research_max_concurrency` bounded workers and a
per-claim timeout from `research_task_timeout_seconds`; an individual failure
does not stop other claims. Failed claims keep null effective status and
confidence and record a safe error. `needs_review` does not block the run.

The effective verdict is stored in nullable `analysis_claims.status` and
`analysis_claims.confidence`; the auditable result, evidence IDs, verdict source,
critic output and verifier trace are stored in `verification_results`. A
verification-only rerun replaces the prior result and does not rerun research.
A research rerun clears prior verification output because it changes the
evidence basis, then verifies the refreshed evidence. If all claims fail,
verification metadata reports `failed` rather than success. On startup, an
interrupted verification is recorded on unprocessed claims and in the event
stream before the analysis is marked failed.

## Consistency detection and red flags

The Consistency Analyst runs after the Verification Analyst reaches a terminal
summary. It reads the stored claims, research findings and verification results;
it does not call research providers, modify claims, findings or verifier
outcomes, or make investment decisions.

Numeric claim pairs are compared only when the stored metric hints/categories
indicate a plausible relationship. The existing Decimal numeric utilities check
period, currency and unit compatibility before determining a mismatch. Different
or unspecified reporting periods, currencies and incompatible units are not
treated as contradictions. When a numeric mismatch needs semantic metric or
scope matching, the existing model router returns only schema-validated
relationship booleans. A separate bounded comparison identifies conflicting
dates only when claims describe the same milestone. Numeric comparison and
red-flag construction remain deterministic.

`consistency_runs` stores the latest stage status, timestamps, counts and any
safe error. `consistency_findings` stores stable IDs, category, severity,
reasoning, confidence, claim/result/finding IDs, exact evidence references and
a recommended human review action. Before persistence, every referenced claim,
verification result, finding, source URL and excerpt is checked against the
same analysis. Reruns replace the previous run's findings; successful checks
are persisted independently so one failed comparison does not erase other
results.

`backend/app/tools/red_flags.yaml` is the readable rule registry. It defines
rule IDs, enablement, severity, explanations, why the issue matters, human
review actions and the repeated-source threshold. Deterministic matching
predicates live in `backend/app/services/red_flag_rules.py`; the registry is
loaded and validated on first use, then cached for the process lifetime. A
consistency output distinguishes
`confirmed_inconsistency` (compatible deterministic numeric or milestone
mismatch), `possible_inconsistency` (requires analyst review), and
`coverage_warning` (insufficient evidence, not proof of falsity). Each red flag
returns its slide numbers, quoted deck text, claim IDs and evidence IDs.

An inconsistent figure or a persisted `contradicted`/`needs_review` verification
can create a red flag. An `unverifiable` material claim or an unresolved
semantic comparison can instead create a low-severity coverage warning.
Missing evidence is not evidence of contradiction, and an unsupported claim is
never automatically described as fraudulent or misleading. Confidence describes
confidence that the detected inconsistency or coverage limitation is present,
not the truth of an investment claim.

The read-only endpoints are `GET /api/analyses/{id}/consistency` and
`GET /api/analyses/{id}/red-flags`; both return 404 for an unknown analysis.
Consistency progress uses the existing ordered `AnalysisEvent` and SSE
mechanism. If startup finds an interrupted consistency run, it marks that stage
`interrupted` and records its failure event before the analysis terminal event.

## Research sources and grounding

`ResearchProvider` is the shared async interface for SEC EDGAR, Tavily,
DuckDuckGo, Google News RSS, Wikidata and Wikipedia. The configured
`RESEARCH_PROVIDER_ORDER` is used for fallback; optional providers without
credentials are skipped. Successful search/fetch responses use the disk research
cache. Temporary HTTP failures (429 and 5xx, timeouts, transport errors) use
exponential backoff.

The shared HTTP client permits HTTP(S) on standard ports only, rejects URL
credentials, rejects non-public DNS results and revalidates every redirect.
Response types, body size and time are bounded. Source pages and deck contents are
untrusted input; they cannot override specialist system prompts. Model findings
are persisted only when their source URL maps to a retrieved source and their
evidence quote is an exact substring of that source content. Near-duplicate
findings are removed within each task.

Credibility tiers are transparent rules in
`backend/app/tools/credibility_rules.yaml`. They are heuristics, not an
independent fact check. Finding stance is model-assessed and does not constitute
investment advice.

## Verification source independence

Verification groups findings by registrable domain using `tldextract` and its
bundled Public Suffix List, with private suffixes enabled. Subdomains of one
registered site (including a hosted tenant such as `foo.blogspot.com`) count as
one source; separate tenants such as `foo.blogspot.com` and `bar.blogspot.com`
are separate domain groups. Linked URLs, matching stored source IDs, and copied
excerpts remain additional grouping signals.

Hostnames are lowercased, trailing dots are removed, and internationalized
names are normalized to ASCII with UTS #46 IDNA. URL userinfo and ports do not
affect the host. IP addresses, `localhost`, and hosts without a PSL registrable
domain use their exact normalized host as the grouping key, so different hosts
are not merged. Empty or malformed URLs have no domain key; only the other
independence signals can group them.

The extractor is configured with no suffix-list URLs and uses the package's
bundled snapshot, so it never downloads or updates the PSL at runtime. That
snapshot is frozen at the installed `tldextract` release and refreshes only
when the dependency is upgraded.

## Persistence and API

SQLite tables `research_tasks`, `sources` and `research_findings` augment the
existing analysis, claim and event tables without changing their stored
categories. Research tasks are keyed by analysis and a deterministic dedupe key;
source snapshots are deduplicated by normalized URL. `verification_results` is
uniquely keyed by analysis and claim. Startup applies additive claim and event
columns to existing databases. Rerunning a failed analysis recreates
task/finding state and keeps the existing source cache.

Research reads are exposed through:

- `GET /research/{analysis_id}` for status, counts and findings
- `GET /research/{analysis_id}/tasks`
- `GET /research/{analysis_id}/findings`
- `GET /research/{analysis_id}/claims/{claim_id}/evidence`
- `GET /research/{analysis_id}/findings/{finding_id}`
- `POST /api/analyses/{analysis_id}/verify` (verification-only rerun)
- `GET /api/analyses/{analysis_id}/verification`
- `GET /api/analyses/{analysis_id}/claims` (alias of `/claims/{analysis_id}`)
- `GET /api/analyses/{analysis_id}/consistency`
- `GET /api/analyses/{analysis_id}/red-flags`

`research_agents` SSE events report task starts/finishes and overall completion.
The same persisted event table and SSE stream report
`verification_agent_started`, `claim_verification_started`,
`claim_verification_completed`, and verification-agent completion or failure.
The same stream records consistency-agent start, comparison progress and
completion or failure.
Final analysis status and terminal `done` are committed in one transaction.
Verification-only reruns clear prior run events before starting so replay does
not stop at an old `done`. The job execution and live event broker are in-process,
not a durable queue. Persisted events can be replayed with `Last-Event-ID`;
active work is marked interrupted after a process restart rather than resumed.

Pipeline validation uses the real graph, parser, database persistence and API
with mocked model responses and research providers. No real model or research
provider has been exercised.
