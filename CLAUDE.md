# AI Research Copilot — orientation for a new session

Read [`README.md`](README.md) first, then the docs it links (especially
`docs/architecture.md` and the most recent `docs/phase-*-design.md`) before
making changes. Those files are the persistent record of what's built and
why — written specifically so a fresh session with no prior transcript can
get full context without needing conversation history.

## Status

Phases 1-4 are implemented, tested, and live-verified (fast backend suite +
live agent-gated tests + Playwright UI passes, zero known console errors).
See `docs/phase-4-design.md` for the latest design rationale and its
"added post-delivery" sections for bugs found during a later
re-verification pass (staleness false-positive on idempotent claim
re-verify, missing Artifact Versioning / Audit Log UI — both since added).

**Do not start Phase 5 (or invent any new phase's scope) without an
explicit, detailed spec from the user.** This has been the standing rule
across every phase so far — never assume what the next phase should
contain.

## Operational notes not obvious from the docs

- **Windows**: always run backend Python with `-X utf8`
  (`./.venv/Scripts/python.exe -X utf8 -m uvicorn ...` /
  `-m pytest`). Killing stray uvicorn processes:
  `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*uvicorn*' } | Stop-Process -Force`.
- **Dev DB schema drift**: `create_all` only creates missing *tables*, never
  adds missing *columns* to existing ones. After adding a model column,
  either run a manual `ALTER TABLE ... ADD COLUMN IF NOT EXISTS ...` against
  the running dev DB, or drop/recreate the `_test` DB before running tests
  that need the new column.
- **Tests**: `python -X utf8 -m pytest` for the fast suite (no live API
  calls). `RUN_AGENT_TESTS=1` adds live Claude Agent SDK tests — these hit
  the real API and are **not safe to run all at once**; running ~20 of them
  back-to-back has triggered rate-limit-driven failures (empty
  agent results, not real bugs) even though every one of them passes when
  run individually or in small groups. Prefer running agent-gated tests
  file-by-file.
- **git**: this working directory's git repo root resolves to `C:\Users\PC`
  (the Windows user home), not this project folder — pre-existing
  environment quirk, not something to "fix" by re-initializing a repo here
  without asking the user first.
- **Playwright** is available for live UI verification (`npm install
  --no-save playwright@1.62.1` in `frontend/`, browsers already cached). A
  verification script must be placed inside `frontend/` to resolve
  `node_modules` — delete it after use, it's scratch, not a permanent test.
  A Playwright MCP server (`microsoft/playwright-mcp`) is also configured
  locally for this project as an alternative.
