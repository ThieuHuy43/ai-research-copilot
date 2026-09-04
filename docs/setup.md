# Setup

## Prerequisites

- **Python 3.11+** (developed/tested on 3.13)
- **Node.js 20+** and npm
- **Docker** (for PostgreSQL + pgvector) — or a PostgreSQL 16+ instance with
  the [pgvector](https://github.com/pgvector/pgvector) extension installed
  yourself
- An **Anthropic account** with one of:
  - an API key (`ANTHROPIC_API_KEY`),
  - a long-lived OAuth token (`CLAUDE_CODE_OAUTH_TOKEN`) from
    `claude setup-token` (requires a Claude subscription; run it
    interactively once and paste the printed token into `.env`), or
  - a `claude` CLI already logged in (`claude login`) on the machine running
    the backend.

  The Claude Agent SDK bundles the CLI binary itself
  (`claude_agent_sdk/_bundled/claude.exe` or equivalent), so you do **not**
  need to separately `npm install -g @anthropic-ai/claude-code` for any of
  the above.

## 1. Database

```bash
docker compose up -d
```

This starts `pgvector/pgvector:pg16` on `localhost:5432` with user/password
`postgres`/`postgres` and database `research_copilot` (see
`docker-compose.yml`). The backend creates the `vector` extension and all
tables itself on startup — no migration step needed.

If you'd rather use an existing Postgres instance, just point `DATABASE_URL`
(below) at it; it needs `CREATE EXTENSION` privileges the first time.

## 2. Environment variables

```bash
cp .env.example .env
```

Edit `.env` at the repo root:

```
ANTHROPIC_API_KEY=sk-ant-...        # required, unless you're relying on `claude login`
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/research_copilot
```

Everything else in `.env.example` has a working default. The backend loads
`.env` from the repo root regardless of the working directory it's started
from (`backend/app/config.py`).

The frontend needs its own env file (Next.js only reads `NEXT_PUBLIC_*` vars
from `frontend/.env.local`, not the repo-root `.env`):

```bash
cp frontend/.env.local.example frontend/.env.local
```

## 3. Backend

```bash
cd backend
python -m venv .venv
./.venv/Scripts/activate        # Windows: .venv\Scripts\Activate.ps1 or activate.bat
pip install -r requirements.txt
```

Run it:

```bash
python -X utf8 -m uvicorn app.main:app --port 8000
```

**Always use `-X utf8` (or set `PYTHONUTF8=1`) on Windows.** Without it,
Python decodes the agent subprocess's output using the OS codepage
(`cp1252`) instead of UTF-8, which corrupts non-ASCII characters (em dashes,
curly quotes, etc.) in agent responses and saved artifacts. `-X utf8` is a
no-op on Linux/macOS, so it's safe to always include.

**Don't use `--reload` on Windows for this backend.** The Claude Agent SDK
spawns a subprocess per agent call, which requires `ProactorEventLoop`;
uvicorn's `--reload` supervisor process on Windows doesn't reliably hand the
worker process a `ProactorEventLoop`, and agent calls fail with
`CLIConnectionError: Failed to start Claude Code`. Restart manually after
backend code changes instead (this is a Windows-specific issue only; on
Linux/macOS `--reload` is fine since they don't need a special event loop
policy for subprocesses).

First run downloads the `fastembed` embedding model (~130MB) to a local
cache — expect a delay on the first document upload only.

Check it's up: `curl http://localhost:8000/api/health` → `{"status":"ok"}`.

## 4. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

## 5. Upload a document

1. Create a project on the home page.
2. Open it, click **Upload** in the Workflow panel, pick a PDF/DOCX/TXT/MD
   file.
3. Watch its status go `uploaded` → `processing` → `processed` (polled
   automatically; a failed document shows its error inline and doesn't
   affect other documents or the app).
4. Once at least one document is `processed`, the **Run Literature
   Survey** / **Identify Research Gaps** / **Generate Research Ideas**
   buttons unlock, and you can click **Analyze paper** on an individual
   document.
5. Ask questions in the Chat panel any time — it retrieves relevant
   passages automatically, you don't need to name a document.

## 6. How the research workflow works

See `docs/research-workflow.md` for the stage-by-stage detail. Short
version: each workflow action is one Claude Agent SDK call, grounded in your
uploaded documents via retrieval tools, that saves a Markdown/JSON
**artifact** and updates the project's **research state**. Closing the app
and reopening the project later resumes exactly where you left off — the
dashboard endpoint (`GET /api/projects/{id}`) returns the full persisted
state, documents, and artifacts in one call.

## Running tests

```bash
cd backend
python -X utf8 -m pytest
```

This runs the DB-backed tests (creates a `research_copilot_test` database
automatically) but **skips** the live Claude Agent SDK integration tests by
default, since those cost real tokens and take tens of seconds each. To
include them:

```bash
RUN_AGENT_TESTS=1 python -X utf8 -m pytest
```

(PowerShell: `$env:RUN_AGENT_TESTS=1; python -X utf8 -m pytest`)

## Troubleshooting

- **`CLIConnectionError: Failed to start Claude Code`**: usually the
  `--reload` issue above, or `claude` has no valid auth (set
  `ANTHROPIC_API_KEY` or run `claude login` in the same environment the
  backend runs in).
- **Agent output has garbled characters like `Ã¢â‚¬â€`**: you forgot
  `-X utf8` when starting uvicorn.
- **`asyncpg.exceptions...` / "attached to a different loop" during tests**:
  Windows-specific pytest-asyncio + asyncpg event-loop interaction; already
  worked around in `backend/tests/conftest.py` (NullPool + explicit event
  loop policy). If you hit a new variant, it's a test-infra issue, not the
  application.
