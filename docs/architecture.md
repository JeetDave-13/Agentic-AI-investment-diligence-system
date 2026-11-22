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

## Persistence and API

SQLite tables `research_tasks`, `sources` and `research_findings` augment the
existing analysis, claim and event tables without changing their stored
categories. Research tasks are keyed by analysis and a deterministic dedupe key;
source snapshots are deduplicated by normalized URL. Rerunning a failed analysis
recreates task/finding state and keeps the existing source cache.

Research reads are exposed through:

- `GET /research/{analysis_id}` for status, counts and findings
- `GET /research/{analysis_id}/tasks`
- `GET /research/{analysis_id}/findings`
- `GET /research/{analysis_id}/claims/{claim_id}/evidence`
- `GET /research/{analysis_id}/findings/{finding_id}`

`research_agents` SSE events report task starts/finishes and overall completion.
The job execution and live event broker are in-process, not a durable queue.
Persisted events can be replayed with `Last-Event-ID`; active work is marked
failed after a process restart rather than resumed.
