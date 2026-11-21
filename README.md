# Venture Mind-AI Investment Intelligence System 

AI-powered due diligence for startup pitch decks. The platform extracts verifiable claims from a deck, researches evidence in parallel, verifies each claim, rates source credibility and produces a citation-backed investment memo. It supports analysts. It does not make investment decisions.

## Project Overview

Investment Intelligence is a production-minded, agentic investment research system for reviewing startup pitch decks. The MVP accepts PDF and PPTX uploads and is designed to grow into a workflow that extracts atomic claims, researches them from external sources, verifies them against evidence, and generates a citation-backed due-diligence memo.

This system supports human decision-making. It does not decide whether an investor should invest.

## Problem and Core Objective

Manual pitch-deck due diligence requires collecting, categorizing, researching and comparing many claims. Investment Intelligence will automate this process while clearly preserving uncertainty, source citations and missing evidence.

The current backend foundation includes document parsing, claim extraction, model routing, database persistence and API access. Research agents and external research integrations are intentionally not implemented yet.

## Current Development Status

| Area | State |
| --- | --- |
| Frontend: landing page and workspace (7 screens) | Complete |
| Phase 1: API, async SQLite foundation, configuration and tests | Complete |
| Phase 2: PDF/PPTX deck parsing | Implemented and tested |
| Centralized async model router: Gemini, Groq, Ollama | Implemented and tested |
| Disk response cache with TTL and SHA-256 keys | Implemented and tested |
| Claims Analyst: structured claim extraction | Implemented and tested |
| LangGraph parse-and-claims workflow | Implemented and tested |
| FastAPI upload, persisted claims and SSE progress | Implemented and tested |
| Research agents, evidence verification and investment memo | Pending |

Screens that depend on pending endpoints show an explicit "not available yet" state. A clearly labelled development preview with sample data (a fictional company) can be opened from those states or from the empty dashboard. No sample data is ever mixed with live data.

Analysis execution uses FastAPI in-process background tasks. The workflow persists status and extracted claims to SQLite, but jobs are not durable across process restarts and there is no worker queue. SSE history is process-local, bounded to 100 events per analysis and retained for up to one hour (with a bounded number of analysis channels). Direct graph execution remains in-memory and does not support checkpoint/resume.

## Backend Technology Stack

The implemented backend currently uses:

- Python 3.11+
- FastAPI
- LangGraph for parse-and-claims orchestration
- Pydantic 2 and Pydantic Settings
- SQLAlchemy 2.0 with an async engine
- SQLite with the `aiosqlite` driver
- PyMuPDF for PDF text/table extraction
- python-pptx for PowerPoint text/table extraction
- pytest
- React, Vite and TypeScript for the existing frontend

Later phases may add ChromaDB, MCP tools, Langfuse, research/verification agents and report generation.

## High-Level Architecture

```text
Pitch deck upload
  -> Document processing
  -> Atomic claim extraction
  -> Specialized research agents
  -> Evidence aggregation
  -> Verification
  -> Human-readable investment memo
```

The planned agent flow includes market, financial, traction, technology and competitive research agents. Those research agents and external integrations are still pending; the Claims Analyst is the only implemented agent.

## Structure

```
investment-intelligence/
  backend/
    app/
      main.py            FastAPI app, CORS, lifespan
      core/              config.py, logging.py
      database/          connection.py, models.py (SQLite, Postgres-ready)
      schemas/           common.py, claims.py, deck.py
      api/               analyses.py, claims.py, events.py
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

# Install the Phase 1 dependencies.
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
| `GET /claims/{analysis_id}` | Implemented. Returns persisted claims and analysis status |
| `GET /events/{analysis_id}` | Implemented. SSE progress events; reconnect with `Last-Event-ID` |
| `POST /api/analyses` (legacy multipart: `company_name`, `context`, `file`) | Implemented for the existing analysis-history flow |
| `GET /api/analyses/{id}/events` (SSE of `AgentEvent`) | Pending |
| `GET /api/analyses/{id}/claims` | Pending |
| `GET /api/analyses/{id}/evidence` | Pending |
| `GET /api/analyses/{id}/memo` | Pending |

Response shapes for pending endpoints are defined in `frontend/src/lib/types.ts` so the backend can implement them without frontend changes.

## Known limitations

- No authentication. "Sign in" explains that this version is a single local workspace.
- Privacy and Terms pages are development drafts, not legal advice.
- Fonts load from Google Fonts. Self-host them if the app must work offline.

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

Claims are paired one-to-one using token-multiset F1 (case-folded alphanumeric
tokens) with a default match threshold of 0.72. This lexical comparison is not
semantic entailment: paraphrases can be missed, unrelated claims can match, and
the threshold affects results. Category, slide-reference and exact-quote scores
are calculated only for text-matched pairs; quote preservation requires exact
string equality with the authored quote.
