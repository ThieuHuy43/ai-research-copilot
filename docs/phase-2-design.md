# Phase 2 Design: Hypothesis → Methodology → Experiment → Result → Analysis

Written before implementation per the Phase 2 spec's pre-implementation task.
Phase 1 was inspected by re-reading `backend/app/models.py`, `app/agent/client.py`,
`app/agent/tools.py`, `app/services/*`, `app/api/*`, `backend/.claude/skills/*`,
and by exercising the running app (project `cb3dc4e8-...` has a processed
document and Phase 1 artifacts through idea selection as of this writing).

## Current Architecture (Phase 1, as built)

- **Project** → **Document**/**DocumentChunk** (pgvector) → **Artifact**
  (narrative Markdown/JSON output) → **ResearchState** (one row/project:
  `current_stage`, context/problem, gaps/ideas/selected_idea/open_questions)
  → **ChatMessage** (UI history only, not source of truth).
- **One Research Orchestrator** (`app/agent/client.py`), not a multi-agent
  swarm: a fresh Claude Agent SDK session per call (no `resume`, see that
  file's docstring for why), grounded by `build_context_brief`, invoking one
  of five Skills (`backend/.claude/skills/*/SKILL.md`) via a `/skill-name`
  prefix in the prompt.
- **Six MCP tools** (`app/agent/tools.py`), project-scoped, built fresh per
  call: `search_documents`, `list_documents`, `get_document_text`,
  `save_artifact`, `update_research_state`, `get_research_state`. Tool
  surface is the *entire* extent of what the agent can do — no
  Bash/Read/Write/WebFetch.
- Artifacts are generic: `{project_id, type, title, content, source_references,
  created_at, updated_at}`. `content` is either Markdown (paper_analysis,
  literature_survey, research_gap) or a JSON-array string (research_ideas).

## What Phase 2 Reuses As-Is

- `Project`, `Artifact`, `ResearchState`, `ChatMessage`, the whole document
  pipeline, `build_context_brief`, the `_run`/`stream_chat` orchestration
  machinery, `save_artifact`/`update_research_state`/`get_research_state`
  tools, the SSE chat endpoint, the tool-sandboxing approach (no new
  disallowed-tools work needed — same locked-down surface), the three-column
  UI shell and its polling pattern.
- **No new agents, no subagents.** The spec's "Idea Agent / Hypothesis Agent
  / Method Agent / ... " diagram is a *logical* grouping, not literal
  separate Claude Agent SDK agents — Phase 2 explicitly lists "multi-agent
  swarm" as a non-goal (§46), consistent with Phase 1's own decision. Each
  box in that diagram becomes one more **Skill** invoked by the same
  orchestrator, exactly like `literature-survey` or `idea-generation`
  already are.

## Changes Required

### Database

Four new tables, not a redesign. Existing tables are unmodified except one
new `Artifact.type` value and `ResearchState.current_stage`'s allowed set.

| Table | Why a table, not JSON-in-ResearchState |
|---|---|
| `hypotheses` | Needs a **stable ID** (`H1`, `H2`, ...) that experiments reference, and an independent status lifecycle (draft/reviewed/approved/rejected/tested/supported/not_supported/inconclusive) the user edits via PATCH — a JSON blob in `research_states` would mean rewriting the whole array for a one-field status change and no foreign-key integrity from experiments. |
| `experiments` | Same reasoning, plus needs `hypothesis_ids` (many-to-many in practice) queryable both directions (§14: "Hypothesis → Experiments" and "Experiment → Hypotheses"). |
| `experiment_results` | Spec §20 explicitly requires "store the actual raw result separately from derived analysis... never overwrite raw data with AI-generated interpretation" — raw parsed rows need their own immutable row, not mixed into an artifact's Markdown. |
| `result_analyses` | Holds the structured part of analysis (hypothesis-assessment table, recommended experiments) that the UI renders as tables/badges per §34/§45; the narrative prose still goes into a normal `result_analysis` Artifact, so both spec requirements (structured UI + Markdown artifact) are satisfied without duplicating data — the Artifact's `source_references` points back at the `result_analyses.id`. |

This mirrors the existing Phase 1 pattern of **Document/DocumentChunk
(structured) alongside Artifact (narrative)** — not a new pattern.

Stable IDs are assigned server-side (not trusted from LLM output): the
`save_hypotheses`/`save_experiments` tools auto-number `H{n}`/`EXP-{n:03d}`
per project when an id isn't already present, so IDs stay consistent even
if the agent's own numbering is inconsistent across calls. The same
auto-numbering is applied to `research_ideas`/`research_gaps` items missing
an `id` (a small Phase 1 retrofit — needed because hypotheses must cite
`based_on: ["gap_G1", "idea_IDEA-2"]`, and Phase 1 never gave those stable
IDs since nothing previously needed to reference them individually).

**Deferred column, not built**: no `parent`/`depends_on` graph table. Spec
§27 explicitly says "do not implement the full Evidence Graph yet" — the
stable IDs plus the FK-like string references (`Hypothesis.source.based_on`,
`Experiment.hypothesis_ids`, `ResultAnalysis.experiment_ids`) are exactly
the "stable IDs so a future Evidence Graph can be built without redesigning"
that §27 asks for, without building the graph traversal itself.

### ResearchState

`current_stage` gains five new values, appended after Phase 1's:
`hypotheses`, `methodology`, `experiments`, `results`, `analysis` (Phase 1
already has `idea_selected` as the hand-off point). Old projects with a
Phase 1-only stage value remain valid — nothing renames or migrates them.

**Deliberately not adding** `hypotheses[]`, `experiment_plan{}`,
`experiments[]`, `results[]`, `analysis[]` fields to `ResearchState` itself,
despite the spec's suggested JSON in §5. Reason: those now live in real
tables (above), and duplicating them into `research_states` as JSON would
create two sources of truth that can drift (e.g. a hypothesis's status
changing in the `hypotheses` table but not in the copy inside
`research_states.hypotheses`). Instead, `build_context_brief` — already the
single place that assembles "what does the agent/UI currently know" — is
extended to summarize hypotheses/experiments/results/analyses by querying
those tables directly, exactly like it already does for `documents` and
`artifacts` (which were never duplicated into `research_states` either).
Spec §5 explicitly permits this: "Adapt this to the actual Phase 1 schema
instead of blindly replacing it."

**Not adding** a separate `open_experiment_questions` field — reusing the
existing `open_questions` list for both research- and experiment-stage
questions. Two near-identical parallel lists add surface area without a
concrete need the single list can't serve (context already disambiguates
which stage a question came from).

**Selected idea** (§6): `selected_idea` already exists in `research_states`
from Phase 1 but was just a copy of the idea dict. Extended to include
`selected_by: "user"`, `selected_at`, and `source_idea_id` (the idea's now
stable `id`). Selecting an idea now also creates a `selected_research_idea`
Artifact (Phase 1's select-idea endpoint was a pure DB write with no
artifact — this is new work), so it shows up in the Artifacts panel like
everything else.

### Agent / Skills

Four new Skills (`backend/.claude/skills/`): `hypothesis-generation`,
`methodology-design`, `experiment-planning`, `result-analysis`. Same shape
as Phase 1's — a SKILL.md with frontmatter + instructions, invoked via
`/skill-name` in the prompt, using the same `_run()` plumbing.

**Result validation is deliberately *not* a Skill / not an agent call.**
Spec §19's checks (missing values, duplicate records, wrong types,
impossible values, missing expected columns) are mechanical, deterministic
data-quality checks — running them as an LLM call would be slower, cost
tokens, and risk exactly the "fabricated certainty" §35 warns against (an
LLM asked "is this data valid" can hallucinate a clean bill of health on
malformed data). `app/services/result_validation.py` is plain Python
(stdlib `csv`/`json` parsing, no pandas dependency added) that runs
synchronously on upload and produces the same `validation_status` /
`validation_messages` structure the spec describes. The Analysis Skill
*reads* that structured output via a tool rather than re-deriving it.

New tools (`app/agent/tools.py`), same in-process-MCP pattern as Phase 1's
six, added to the same per-project server:

- `save_hypotheses` / `get_hypotheses` / `update_hypothesis`
- `save_experiments` / `get_experiments`
- `get_experiment_results` (returns the *actual* parsed rows + validation
  status for an experiment — this is what grounds the Analysis skill in
  real numbers instead of letting it invent metrics)
- `save_result_analysis`

`save_artifact` is reused as-is for `methodology`, `experiment_plan`,
`result_analysis`, `experiment_recommendation`, `selected_research_idea` —
no new artifact-saving mechanism, just new values in the existing `type`
enum (§12: "do not create redundant storage mechanisms").

**Guard against silently overwriting user decisions** (§8, §32): once a
human sets a hypothesis's status to `approved` or `rejected` via the PATCH
endpoint, `update_hypothesis`/`save_hypotheses` tool calls are instructed
(in the Skill prompt, not a hard DB constraint) not to change that
status or the statement text without the user's message explicitly asking
for a revision. This is enforced the same way Phase 1 enforces "don't
auto-select a final idea" — skill instructions the agent follows, backed by
the UI never calling those endpoints automatically.

### API (new router `app/api/experiments.py`, same
`/api/projects/{project_id}` prefix convention as `research.py`)

```
POST   /hypotheses                        generate (agent)
GET    /hypotheses                        list
PATCH  /hypotheses/{hypothesis_id}        user: approve/reject/edit
POST   /hypotheses/{hypothesis_id}/refine agent: refine given feedback

POST   /methodology                       generate (agent) -> artifact

POST   /experiments                       generate plan (agent) -> Experiment rows + artifact
GET    /experiments                       list

POST   /experiments/{experiment_id}/results   upload result file (multipart) -> auto-validates
GET    /results                           list (optional ?experiment_id=)
GET    /results/{result_id}               one, including raw_data + validation
POST   /results/{result_id}/validate      re-run deterministic validation

POST   /analysis                          analyze validated results (agent) -> ResultAnalysis + artifact
GET    /analysis                          list
```

Deviation from spec §41's suggested routes: analysis is triggered at the
project level (`POST /analysis`), not per-result. Spec's own example (§23)
has one hypothesis assessed using evidence from *three* experiments — a
per-result endpoint can't naturally produce that. The agent decides scope
itself via `get_experiments`/`get_experiment_results`, the same way
`literature-survey` decides which documents to read via `search_documents`
rather than the caller enumerating them.

### Result upload / experiment matching

Spec §17 asks that an *inferred* experiment mapping be presented to the
user rather than silently assigned. Full inference (parsing filenames/CSV
headers to guess the right experiment, then a confirmation UI step) is
**not implemented in Phase 2** — the upload endpoint requires an explicit
`experiment_id` (the user picks it from a dropdown of that project's
experiments in the UI). This satisfies the *stricter* half of §17 ("user
should specify or confirm") without building the inference half, which is
a genuine feature addition beyond the core loop this phase optimizes for.
Documented here as a scope cut, not silently dropped.

### UI

Extends `WorkflowPanel`'s stage list and action buttons (Generate
Hypotheses / Generate Methodology / Generate Experiment Plan / Analyze
Results), adds three new components (`HypothesisBoard`, `ExperimentBoard`,
`AnalysisPanel`) alongside the existing `IdeaBoard`, and extends
`ArtifactsPanel`'s type-label map. Methodology has no dedicated board
component — it's narrative (like `literature_survey`), so it renders
through the existing Markdown artifact viewer; building a second bespoke
renderer for it would be exactly the "redundant storage mechanism" §12
warns against, applied to UI instead of storage.

## Testing Strategy

Same split as Phase 1: fast DB-backed tests (hypothesis/experiment CRUD,
result upload + deterministic validation against `synthetic_demo_data.csv`,
research-state stage transitions) run by default; agent-dependent tests
(hypothesis generation, methodology, experiment planning, analysis) gated
behind `RUN_AGENT_TESTS=1` exactly like Phase 1's. One new end-to-end test
extends Phase 1's e2e: select idea → hypotheses → methodology → experiments
→ upload → validate → analyze → research state updated. Full Phase 1
regression suite re-run unmodified before declaring Phase 2 done.

## Non-Goals Carried Forward

No code/shell/GPU execution (tool sandboxing unchanged — no new tool grants
Bash-equivalent capability); no figures/figures4papers integration; no
venue-specific skills; no full Evidence Graph or dependency graph beyond the
stable-ID references above; no multi-agent swarm; no MLOps/GitHub
execution. See `docs/external-repositories.md` and this document's
references above for where Phase 3 connects.
