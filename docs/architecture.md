# Architecture

Phase 1 vertical slice: a researcher creates a project, uploads papers, and
runs a Claude agent through four research stages — paper analysis, literature
survey, research gap detection, idea generation — plus free-form chat, with
every result persisted so the project can be closed and resumed later.

## System diagram

```
Browser (Next.js, three-column workspace)
   │  fetch / SSE
   ▼
FastAPI (backend/app)
   │
   ├── api/            REST endpoints (projects, documents, research, artifacts, chat)
   ├── services/        document_processor, embeddings, retrieval, research_state
   └── agent/           Research Orchestrator (Claude Agent SDK) + tools.py
          │
          ├── Skills   backend/.claude/skills/*/SKILL.md  (research method/instructions)
          └── Tools    in-process MCP tools bound to app/services (search_documents,
                       list_documents, get_document_text, save_artifact,
                       update_research_state, get_research_state)
   │
   ▼
PostgreSQL + pgvector
   ├── projects, documents, document_chunks (+ embedding vector), artifacts,
   │   research_states, chat_messages
   └── Local filesystem: backend/storage/<project_id>/<document_id>.<ext>
```

## Request flow: a workflow action (e.g. "Run Literature Survey")

1. Frontend `POST /api/projects/{id}/literature-survey`.
2. `app/api/research.py` calls `app/agent/client.run_literature_survey`.
3. `client.py` builds a **context brief** (`app/services/research_state.build_context_brief`)
   summarizing the project's current stage, documents, existing artifacts,
   gaps, ideas, and open questions, and prepends it to a prompt that invokes
   the `/literature-survey` Skill.
4. A fresh `ClaudeSDKClient` session runs with:
   - `mcp_servers`: a project-scoped in-process MCP server (`app/agent/tools.py`)
     exposing `search_documents`, `list_documents`, `get_document_text`,
     `save_artifact`, `update_research_state`, `get_research_state`.
   - `allowed_tools`: `Skill` + those six tools, nothing else.
   - `disallowed_tools`: `Bash`, `Read`, `Write`, `Edit`, `Glob`, `Grep`,
     `WebFetch`, `WebSearch`, `NotebookEdit`, `Task` — no code execution, no
     filesystem access, no web access (Phase 1 constraint, see spec §19).
   - `permission_mode="dontAsk"` — headless; anything not in `allowed_tools`
     is denied outright rather than prompting.
5. The agent calls `search_documents`/`get_document_text` to ground its
   analysis in the actual uploaded papers, then `save_artifact` to persist a
   `literature_survey` artifact and `update_research_state` to advance
   `current_stage` and record what it learned.
6. The endpoint returns the agent's final text; the frontend refetches the
   project dashboard to show the new artifact and updated stage.

Chat (`POST /api/projects/{id}/chat`) follows the same shape but streams via
Server-Sent Events (`app/agent/client.stream_chat`), yielding `text` deltas,
`tool_use` status events, and a final `done` event.

## Why no SDK session resume

Every agent call above starts a **fresh** Claude Agent SDK session — it does
not use `ClaudeAgentOptions.resume`. Continuity across stages and chat turns
comes entirely from our own persisted state (the context brief, plus recent
chat history for multi-turn coherence), not from SDK-level session state.

This was a deliberate change during implementation: session resume was tried
first, since it's the more obvious way to give the agent "memory" across
calls. It appeared to corrupt non-ASCII characters in resumed-turn output;
follow-up investigation during Phase 2 found that at least some of those
"corrupted" observations were actually a `curl | python -m json.tool`
shell-pipe display artifact in the dev environment, not real data
corruption (the same data read back clean via a direct Python fetch) — so
the original diagnosis should be treated as unconfirmed. The no-resume
design is kept anyway: it's simpler, doesn't depend on SDK session-file
behavior, and has been verified correct end-to-end. Rebuilding full context
per call keeps each call self-contained and easier to reason about, and
costs little since the context brief is small. See
`app/agent/client.py`'s module docstring for the detail.

## Data model (6 tables — see `backend/app/models.py`)

| Table | Purpose |
|---|---|
| `projects` | name, research_topic, description, target_venue |
| `documents` | filename, file_type, storage_path, processing_status, extracted_metadata |
| `document_chunks` | per-chunk text + `vector(384)` embedding, page/section, HNSW index |
| `artifacts` | type, title, content (Markdown or JSON string), source_references |
| `research_states` | one row per project: the `ResearchState` from spec §7 |
| `chat_messages` | role, content — persisted for UI history; **not** the source of truth for research (artifacts are) |

## Why these choices

- **Local filesystem storage** (not S3/blob): explicit Phase 1 scope; trivial
  to swap for a `StorageBackend` interface later if needed — not built now
  because nothing in Phase 1 requires it (YAGNI).
- **fastembed (ONNX, local, 384-dim `bge-small-en-v1.5`)** instead of a
  hosted embeddings API: no extra API key/vendor beyond `ANTHROPIC_API_KEY`,
  works offline after the one-time model download, small and fast enough for
  Phase 1's chunk volumes. See `docs/external-repositories.md` for what else
  was considered.
- **FastAPI `BackgroundTasks`** for document processing (not Celery/Redis):
  Phase 1 explicitly asks for "a lightweight background-task approach" and
  forbids unnecessary infrastructure (spec §6, §"Background processing").
  Document processing is I/O-bound and single-project-scoped; a job queue
  would be premature.
- **One Research Orchestrator, not a multi-agent swarm**: spec §6 explicitly
  excludes multi-agent orchestration from Phase 1. The four research stages
  are Skills (prompt/method files) invoked by one agent with a fixed tool
  surface, not separate subagents — simpler, and there was no capability gap
  that required subagents for this scope.
- **pgvector HNSW index** (`vector_cosine_ops`): standard choice for
  approximate nearest-neighbor search at this scale inside the same Postgres
  instance already required for everything else — no separate vector DB.

## Extensibility points (not built, deliberately)

- `Document.storage_path` is already an opaque string — swapping local disk
  for object storage touches one function (`document_processor`).
- `AgentDefinition`-based subagents and `SdkPluginConfig`-based plugins are
  supported by the installed Claude Agent SDK version and documented in
  `docs/external-repositories.md`/this file's research, but remain unused
  through Phase 4 as well — visualization, writing, review, integrity
  verification, venue guidance, and rebuttal drafting were each added as a
  Skill on the same single orchestrator (see `docs/phase-3-design.md`,
  `docs/phase-4-design.md`), not as separate subagents; there was no
  capability gap that required one at any point through Phase 4.
- `figures4papers` was integrated in Phase 3, and `Awesome-Journal-Skills`
  in Phase 4, both as rewritten-in-our-words Skills, not vendored code —
  see `docs/phase-3-design.md` §2-3 and `docs/phase-4-design.md` §11-12.
- **The Evidence Graph (Phase 4) is computed, not stored.** `evidence_nodes`/
  `evidence_edges` tables were deliberately not added — the graph is
  derived on every call from the FK/JSON relationships nine existing
  tables already carry (`app/services/evidence_graph.py`), so it can never
  disagree with the data or need a sync step. Staleness detection
  (`app/services/staleness.py`) walks the same derived graph rather than a
  separately maintained dependency table. See `docs/phase-4-design.md` §2
  for the full reasoning — this is the single biggest architectural
  decision of Phase 4.
- A Secure Experiment Sandbox (Phase 5, not built) would plug into the
  existing `ingest_result_upload()` call in
  `app/services/experiment_results.py` as a second producer of
  `ExperimentResult` rows — the Evidence Graph, versioning, and staleness
  machinery need zero changes to represent sandboxed-experiment output,
  since they already work from that same table.
