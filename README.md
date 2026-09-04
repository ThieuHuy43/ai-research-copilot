# AI Research Copilot

A research workspace where you create a project, upload academic papers,
and run a Claude agent all the way from literature survey through a
testable hypothesis, methodology, experiment plan, evidence-based analysis
of your uploaded results, scientific figures/tables, a written paper, an
independent review-and-revision loop, and a research-integrity/submission-
readiness check — grounded throughout in your actual documents and data,
with every claim traceable back to real evidence, and everything persisted
so you can close the app and pick up later.

**Phase 1** (document upload → analysis → chat → literature survey →
research gaps → research ideas), **Phase 2** (select idea → hypothesis →
methodology → experiment plan → upload results → validate → analyze →
evidence-based conclusion), **Phase 3** (figures/tables → paper outline →
section-by-section writing → claim extraction → independent review →
revision tasks → targeted revision → re-review), and **Phase 4** (a
computed Evidence Graph → claim verification/provenance → artifact
versioning → staleness detection → venue-aware writing/review →
submission-readiness → rebuttal drafting) are all implemented. No
experiment *execution*, no autonomous multi-agent orchestration, no
arbitrary code execution at any stage — including figure generation, which
the agent plans but never writes or runs code for — see `docs/architecture.md`,
`docs/phase-2-design.md`, `docs/phase-3-design.md`, and
`docs/phase-4-design.md` for what's explicitly out of scope and why.

## Stack

- **Frontend**: Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui
- **Backend**: Python + FastAPI
- **AI**: Claude Agent SDK (native Skills + in-process MCP tools, no custom
  plugin system)
- **Database**: PostgreSQL + pgvector
- **File storage**: local filesystem (`backend/storage/`)
- **Background processing**: FastAPI `BackgroundTasks` (document ingestion)

## Quick start

```bash
docker compose up -d                          # PostgreSQL + pgvector
cp .env.example .env                          # then set ANTHROPIC_API_KEY
cp frontend/.env.local.example frontend/.env.local

cd backend
python -m venv .venv && ./.venv/Scripts/activate
pip install -r requirements.txt
python -X utf8 -m uvicorn app.main:app --port 8000    # keep -X utf8 on Windows

# in another terminal
cd frontend
npm install
npm run dev
```

Open http://localhost:3000, create a project, upload a PDF, and try **Run
Literature Survey** once it's processed.

Full walkthrough, prerequisites, and Windows-specific gotchas (there are a
couple, called out explicitly):
[**docs/setup.md**](docs/setup.md).

## How it works

```
Browser (three-column workspace: Workflow | Chat | Artifacts)
   │
   ▼
Next.js  →  FastAPI  →  Research Orchestrator (Claude Agent SDK)
                              │
                              ├── Skills (paper-analysis, literature-survey,
                              │    research-gap-analysis, idea-generation, research-chat)
                              └── Tools (search_documents, save_artifact,
                                   update_research_state, ...)
                              │
                              ▼
                     PostgreSQL + pgvector (projects, documents, chunks,
                     artifacts, research state, chat history)
```

Each workflow action — analyze a paper, run a literature survey, find gaps,
generate ideas — is one Claude Agent SDK call, grounded in your uploaded
documents via retrieval tools, that saves a Markdown/JSON **artifact** and
updates the project's persistent **research state**. See
[**docs/research-workflow.md**](docs/research-workflow.md) for the
stage-by-stage detail and [**docs/architecture.md**](docs/architecture.md)
for the system design and the reasoning behind each major decision.

## Documentation

- [`docs/setup.md`](docs/setup.md) — prerequisites, env vars, running
  backend/frontend/tests, troubleshooting
- [`docs/architecture.md`](docs/architecture.md) — system design, data
  model, and *why* (session-resume vs. fresh-session, tool sandboxing,
  storage/queue choices)
- [`docs/research-workflow.md`](docs/research-workflow.md) — what each
  workflow stage does (Phase 1 through 4), what skill drives it, what it
  produces
- [`docs/phase-2-design.md`](docs/phase-2-design.md) — Phase 2's design:
  data model additions, why validation is deterministic code not an agent
  call, what was deliberately cut and why
- [`docs/phase-3-design.md`](docs/phase-3-design.md) — Phase 3's design:
  why figure generation is deterministic code the agent never executes,
  the claim-evidence integrity guard, the deterministic consistency
  checker, and the `figures4papers` skill-integration decision
- [`docs/phase-4-design.md`](docs/phase-4-design.md) — Phase 4's design:
  why the Evidence Graph is computed rather than stored, provenance
  quality and overstatement detection, the `Awesome-Journal-Skills` venue
  integration, and submission-readiness/rebuttal architecture
- [`docs/external-repositories.md`](docs/external-repositories.md) — survey
  of the four reference repos and exactly what was adapted from which

## Environment variables

See [`.env.example`](.env.example) (backend) and
[`frontend/.env.local.example`](frontend/.env.local.example) (frontend).
Required: `ANTHROPIC_API_KEY`, `DATABASE_URL`. Never commit `.env` or
`.env.local` — only the `.example` files are tracked.

## Tests

```bash
cd backend
python -X utf8 -m pytest                 # fast, DB-backed, no live agent calls
RUN_AGENT_TESTS=1 python -X utf8 -m pytest  # + live Claude Agent SDK integration tests
```
