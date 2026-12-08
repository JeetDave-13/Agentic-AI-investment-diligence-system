# Venture Mind-AI Investment Intelligence System 

AI-powered due diligence support for startup pitch decks. The platform extracts verifiable claims from a deck, researches evidence in parallel and verifies each claim. It supports analysts and does not make investment decisions. Investment memo generation is pending.

## Project Overview

Investment Intelligence is a production-minded, agentic investment research system for reviewing startup pitch decks. The MVP accepts PDF and PPTX uploads and is designed to grow into a workflow that extracts atomic claims, researches them from external sources, verifies them against evidence, and generates a citation-backed due-diligence memo.

This system supports human decision-making. It does not decide whether an investor should invest.

## Problem and Core Objective

Manual pitch-deck due diligence requires collecting, categorizing, researching and comparing many claims. Investment Intelligence will automate this process while clearly preserving uncertainty, source citations and missing evidence.

The current backend includes document parsing, claim extraction, model routing, bounded public-source research, stored-evidence verification and API access. It supports human review and is not an investment recommendation.

## Current Development Status

| Area | State |
| --- | --- |
| Frontend: landing page and workspace (7 screens) | Complete |
| Phase 1: API, async SQLite foundation, configuration and tests | Complete |
| Phase 2: PDF/PPTX deck parsing | Implemented and tested |
| Centralized async model router: Gemini, Groq, Ollama | Implemented and tested |
| Disk response cache with TTL and SHA-256 keys | Implemented and tested |
| Claims Analyst: structured claim extraction | Implemented and tested |
| LangGraph analysis, research and verification workflow | Implemented and tested |
| FastAPI upload, persisted claims and SSE progress | Implemented and tested |
| Six specialist research agents and evidence endpoints | Implemented and tested with mocked sources |
| Verification Analyst (stored evidence, deterministic verdicts and audit storage) | Runs after research; tested with mocked model responses and research providers |
| Consistency Detection and Red Flag Analysis | Runs after verification; compares stored claim figures and verifier outcomes for analyst review |
| Verification-only reruns and persisted verification API | Implemented |
| Investment memo generation | Pending |

Screens that depend on pending endpoints show an explicit "not available yet" state. A clearly labelled development preview with sample data (a fictional company) can be opened from those states or from the empty dashboard. No sample data is ever mixed with live data.

Analysis execution uses FastAPI in-process background tasks. Status, claims, research tasks, findings, sources, verification results and progress events are persisted to SQLite; SSE uses a bounded in-process live broker and replays persisted events after reconnects. A process restart marks active runs interrupted. Jobs are not durable across process restarts and there is no worker queue. Direct graph execution remains in-memory and does not support checkpoint/resume. PDF/PPTX extraction includes text, tables, grouped PowerPoint shapes, and speaker notes; scanned or image-only documents fail with a clear OCR-not-supported error.

Research routes claim categories to six specialists (market, financial, traction, product/technology, competition and team). Existing stored categories are preserved; `market_size` routes to market, `financials` to financial, and `other` is recorded as not researchable. Research is bounded by task, time, query, fetch, model-call, response-size and concurrency settings. Findings are retained only when their quoted evidence is an exact substring of retrieved source content and their URL matches a retrieved source. Forecasts are marked forward-looking and include an explicit limitation.

Verification runs after every research task reaches a terminal status. It reads only persisted claims, findings and source snapshots; it does not perform new research or change original claim text or evidence. Model output is limited to per-finding interpretation and the optional contradiction critic through the existing model router. Arithmetic, verdicts and confidence are computed by code. A claim-level failure leaves its effective status and confidence null and records a safe error; the run continues for other claims. A `needs_review` result does not pause the run. Verification-only reruns are available without rerunning research.

Numeric comparison uses `Decimal` normalization and configured tolerances. Same-registrable-domain, linked and copied-excerpt sources are grouped for independence, using the bundled Public Suffix List with private suffixes enabled. Runtime suffix-list downloads are disabled; the bundled list is frozen at the installed `tldextract` release and refreshes only when that dependency is upgraded. An optional critic can downgrade a contradicted result to human review, but cannot upgrade a result. Verification output is persisted against the original analysis/claim pair. Validation has used mocked model responses and research providers; no real model or provider has been exercised.

Consistency Detection runs after verification and uses only persisted claims, findings, and verification results. It applies the existing numeric normalization rules, checks reporting period, currency, unit, metric, and scope before comparing figures, and uses the existing model router only to classify ambiguous metric or milestone relationships. Red flags and coverage warnings cite stored deck claims or research findings. Missing evidence is reported as a coverage limitation, never as proof that a claim is false. These findings support human review and do not label claims fraudulent or make investment decisions.

Red-flag definitions are listed in `backend/app/tools/red_flags.yaml`. Rule activation, severity, explanation, review guidance, and source-count thresholds are configurable there; matching predicates remain deterministic Python in `backend/app/services/red_flag_rules.py`. Each output includes the rule ID, severity, assessment status, slide numbers, quoted deck text, claim IDs, and validated evidence IDs.

## Backend Technology Stack

The implemented backend currently uses:

- Python 3.11+
- FastAPI
- LangGraph for analysis, research and verification orchestration
- Pydantic 2 and Pydantic Settings
- SQLAlchemy 2.0 with an async engine
- SQLite with the `aiosqlite` driver
- PyMuPDF for PDF text/table extraction
- python-pptx for PowerPoint text/table extraction
- pytest
- httpx and PyYAML for bounded source retrieval and credibility rules
- React, Vite and TypeScript for the existing frontend

Later phases may add ChromaDB, MCP tools, Langfuse and investment memo generation.

## High-Level Architecture

```text
Pitch deck upload
  -> Document processing
  -> Atomic claim extraction
  -> Specialized research agents
  -> Evidence aggregation
  -> Verification
  -> Consistency checks and red flags
  -> Human-readable investment memo
```

The implemented agent flow includes the Claims Analyst, six category-focused research specialists, the Verification Analyst and Consistency Analyst. Memo writing is still pending and remains labeled "Not run in this version".

## Structure

```
investment-intelligence/
  backend/
    app/
      main.py            FastAPI app, CORS, lifespan
      core/              config.py, logging.py
      database/          connection.py, models.py (SQLite, Postgres-ready)
      schemas/           common.py, claims.py, deck.py
      api/               analyses.py, claims.py, events.py, research.py
      agents/ graph/ tools/ services/ evaluation/
    tests/
    requirements.txt
    .env.example
  frontend/              React + Vite + TypeScript + Tailwind + Lucide + TanStack Query
  dataset/               pitch_decks/  ground_truth/  synthetic_decks/
  docs/
  data/                  uploads and the SQLite file (git-ignored)
```

## Local Backend Setup

Requires Python 3.11 or newer.

From the repository root in PowerShell:

```powershell
cd backend

# Create the environment once if backend\.venv does not exist.
python -m venv .venv

# Activate it.
.\.venv\Scripts\Activate.ps1

# Confirm the environment.
python --version

# Install the backend dependencies.
python -m pip install --upgrade pip
pip install -r requirements.txt

# Create a local environment file.
Copy-Item .env.example .env
```

Never commit `.env`. API-key fields in `.env.example` are blank placeholders. The SQLite database is stored below `data/` and uploads are stored below `data/uploads/` by default.

Run the backend from `backend/`:

```powershell
uvicorn app.main:app --reload
```

Open:

- API root: http://127.0.0.1:8000/
- Health: http://127.0.0.1:8000/api/health
- Swagger docs: http://127.0.0.1:8000/docs

Run tests:

```powershell
pytest
```

## Frontend Setup

The existing frontend is separate and is not required for backend verification.

```bash
cd frontend
npm install
npm run dev                          # http://localhost:5173, proxies /api to :8000
npm run build                        # type check and production build
```

Optional: set `VITE_CONTACT_EMAIL` in `frontend/.env` to show an address on the Contact page.

## Frontend architecture

```
src/
  lib/          api.ts (single API client), types.ts (typed contracts), format.ts, sample.ts (dev preview data)
  hooks/        queries.ts (TanStack Query hooks, SSE hook)
  components/
    ui/         Button, StatusBadge, Field, Feedback (loading, empty, error, preview notice), PageHeader, AnalysisGate
    layout/     MarketingLayout (nav, footer), AppShell (sidebar), Logo
    landing/    Hero, PipelineVisual, HowItWorks, Capabilities, ProductPreview, FinalCta
  pages/        Landing, InfoPages (docs, contact, privacy, terms, sign in), app/* (workspace screens)
```

Design tokens live in `src/index.css` (CSS variables) and `tailwind.config.js`. Radii are capped at 4px, buttons are square, status colours are used only for verification status and always paired with an icon and text.

## API contract

| Endpoint | Status |
| --- | --- |
| `GET /api/health` | Implemented |
| `GET /api/analyses`, `GET /api/analyses/{id}` | Implemented |
| `POST /analysis` (multipart: `file`, optional `company_name`) | Implemented. PDF/PPTX validation, configurable size limit, queued in-process analysis |
| `POST /api/analyses` (multipart: `company_name`, `context`, `file`) | Implemented. Creates an analysis-history entry and starts claim extraction |
| `GET /claims/{analysis_id}` | Implemented. Returns persisted claims, exact quotes, slide numbers, and analysis status |
| `GET /api/analyses/{id}/claims` | Implemented alias; returns effective verification status and confidence when available |
| `POST /api/analyses/{id}/verify` | Implemented. Verification-only rerun; requires terminal research for every claim |
| `GET /api/analyses/{id}/verification` | Implemented. Persisted verdicts, evidence references, critic trace, errors and summary counts |
| `GET /api/analyses/{id}/consistency` | Implemented. Persisted consistency findings, evidence references, and run summary |
| `GET /api/analyses/{id}/red-flags` | Implemented. Human-review flags from the latest consistency run |
| `GET /events/{analysis_id}` | Implemented. Persisted SSE progress events; reconnect with `Last-Event-ID`; terminal `done` event |
| `POST /api/analyses/{id}/rerun` | Implemented for failed analyses; clears the previous run's claims/events and queues a fresh run |
| `POST /api/analyses/{id}/research` | Implemented. Refreshes research for existing claims, then verifies and checks consistency |
| `GET /research/{analysis_id}` | Implemented. Research summary, counts, status and findings |
| `GET /research/{analysis_id}/tasks` | Implemented. Per-claim specialist task status and budgets |
| `GET /research/{analysis_id}/findings` | Implemented. Grounded evidence findings |
| `GET /research/{analysis_id}/claims/{claim_id}/evidence` | Implemented. Evidence associated with one claim |
| `GET /research/{analysis_id}/findings/{finding_id}` | Implemented. One finding |
| `GET /api/analyses/{id}/memo` | Pending |

The frontend displays each claim's exact source quote and effective verification status, and groups evidence as supporting, contradicting or neutral. Memo writing remains labeled "Not run in this version".

### Research providers and safety

`RESEARCH_PROVIDER_ORDER` controls source fallback order. SEC EDGAR is skipped unless `SEC_USER_AGENT` is configured; Tavily is skipped unless `TAVILY_API_KEY` is configured. DuckDuckGo, Google News RSS, Wikidata and Wikipedia need no API key. Provider requests are cached on disk under the research cache settings, rate-limited, retried with exponential backoff on temporary errors, and bounded by response size and timeout.

The shared fetcher accepts only HTTP(S) on standard ports, rejects URLs containing credentials, resolves and rejects non-public IP addresses, and validates every redirect target. These controls reduce SSRF risk; they do not make arbitrary third-party pages trustworthy. Retrieved pages and deck content are treated as untrusted data, and model-produced evidence is checked against fetched text before persistence.

Configure your own SEC contact in `SEC_USER_AGENT`; do not use the example placeholder. Source credibility tiers are rule-based heuristics in `backend/app/tools/credibility_rules.yaml`, not a guarantee of accuracy. Company websites are not treated as independent market evidence, stale news and industry reports are downgraded, and forward-looking statements cannot be verified as future facts.

## Known limitations

- No authentication. "Sign in" explains that this version is a single local workspace.
- Privacy and Terms pages are development drafts, not legal advice.
- Fonts load from Google Fonts. Self-host them if the app must work offline.
- The bundled Public Suffix List is frozen at the installed `tldextract` release; suffix changes are picked up only when that dependency is upgraded.

## Synthetic claims dataset and evaluation

The backend includes five fictional PDF/PPTX decks in `backend/dataset/synthetic_decks/`
and manually authored labels in `backend/dataset/ground_truth/`. Ground truth records
what each fictional deck asserts, not whether an assertion is true. Rebuild the deck
and label files from their source with:

```powershell
cd backend
python evaluation\generate_synthetic_dataset.py
python evaluation\evaluate_claims.py
```

Evaluation defaults to deterministic mocked model responses in
`backend/tests/fixtures/mock_claims/` and writes
`backend/evaluation/reports/synthetic_claims_evaluation.json`. These scores verify
the parser, Claims Analyst validation and scoring pipeline; they are not a measure
of real model quality. To run against the configured model provider instead, use
`python evaluation\evaluate_claims.py --mode live`.

Claims are paired one-to-one only when slide numbers match, using token-multiset
F1 on case-folded alphanumeric text with a default match threshold of 0.72. This
lexical comparison is not semantic entailment: paraphrases can be missed,
unrelated claims can match, and the threshold affects results. Category and
exact-quote scores are calculated for text-matched pairs; quote preservation
requires exact string equality with the authored quote.
