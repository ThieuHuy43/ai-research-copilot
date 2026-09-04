# Research Workflow

```
Create Project
     ↓
Upload Papers  ──────────────► Process Documents (background: extract → chunk → embed → index)
     ↓
Analyze Papers (per document, optional)
     ↓
Literature Survey  ──► literature_survey.md artifact
     ↓
Research Gap Detection  ──► research_gap.md artifact
     ↓
Research Idea Generation  ──► research_ideas.json artifact
     ↓
(user reviews ideas, selects one via the UI)
```

Every arrow is a **user-triggered** action, not an autonomous pipeline (spec
§8) — the researcher clicks a button (or asks in chat) for each step, in
whatever order they want, as many times as they want.

## Research State

Every project has one `ResearchState` row (`backend/app/models.py`):

```json
{
  "project_id": "...",
  "current_stage": "document_analysis | literature_survey | research_gap | idea_generation | idea_selected",
  "research_topic": "",
  "research_context": "",
  "research_problem": "",
  "research_gaps": [],
  "research_ideas": [],
  "selected_idea": null,
  "open_questions": []
}
```

Before *every* agent call, `app/services/research_state.build_context_brief`
assembles a compact snapshot — current stage, research context/problem,
every document and its processing status, every existing artifact, gaps,
ideas, the selected idea, and open questions — and prepends it to the
prompt. This is what lets the agent (and the UI) always answer "where are
we, and what do we already know" without re-deriving it, and what lets a
project resume correctly after being closed and reopened (spec §7, §29).

The agent updates this state itself via the `update_research_state` tool as
it works — it's not the backend guessing at stage transitions.

## Stage 1 — Document Processing

`backend/app/services/document_processor.py`, triggered automatically as a
background task on upload:

```
Upload → File Validation → Text Extraction → Metadata Extraction →
Chunking → Embedding → pgvector indexing
```

- Validation: extension (`.pdf .docx .txt .md`) and size (`MAX_UPLOAD_SIZE_MB`).
- Extraction: `pypdf` (per-page, so page numbers survive into chunks),
  `python-docx`, or raw text.
- Chunking: ~1800 chars with 200 char overlap, with a lightweight regex
  heading detector (Abstract, Introduction, Method, Results, Limitations,
  etc.) that tags each chunk with the section it likely belongs to.
- Each `DocumentChunk` retains `document_id`, `page_number` (when
  available), `section` (when detected), `text`, `embedding` — so retrieval
  results always carry their source (spec §11).
- A failure on one document (corrupt file, encrypted PDF, empty file) sets
  that document's status to `failed` with an error message and does not
  affect other documents or crash the app (spec §22).

## Stage 2 — Paper Analysis (per document)

Skill: `backend/.claude/skills/paper-analysis/SKILL.md`. Extracts Title,
Authors, Year, Research Problem, Motivation, Method, Dataset, Metrics, Main
Results, Contributions, Limitations, Future Work — grounded in the
document's actual text (via `get_document_text`/`search_documents`, not
general knowledge of the topic). Saves a `paper_analysis` artifact.

## Stage 3 — Literature Survey

Skill: `backend/.claude/skills/literature-survey/SKILL.md`. Retrieves
passages across *all* processed papers (multiple targeted queries, not one),
then produces:

```
Literature Survey
├── Research Areas
├── Method Taxonomy
├── Comparison Table
├── Research Trends
└── Limitations
```

Every claim must cite the paper(s) it comes from; disagreement between
papers must be surfaced explicitly rather than silently resolved. Saved as
a `literature_survey` artifact (Markdown).

## Stage 4 — Research Gap Detection

Skill: `backend/.claude/skills/research-gap-analysis/SKILL.md`. For each
gap, the skill requires separating:

- **Evidence** — the specific papers/passages that establish the gap
- **Inference** — the agent's reasoning about why it matters, explicitly
  labeled as interpretation, not fact
- **Hypothesis** — a testable claim someone could pursue (when applicable)
- **Status** — always "Potential research opportunity", never asserted as
  confirmed (spec §14's explicit anti-speculation requirement)

Saved as a `research_gap` artifact.

## Stage 5 — Idea Generation

Skill: `backend/.claude/skills/idea-generation/SKILL.md`. Follows a
Diverge → Converge → Refine flow (see `docs/external-repositories.md` for
where that structure came from) to produce 3–5 ideas, each with Idea,
Motivation, Research Gap, Proposed Approach, Expected Advantage, Potential
Risk, Validation Strategy. Saved as a `research_ideas` artifact (JSON array
as the artifact's `content` string).

**The agent never auto-selects a final idea** — `POST
/api/projects/{id}/ideas/select` is a plain database update the user
triggers from the UI (spec §15).

## Chat

Skill: `backend/.claude/skills/research-chat/SKILL.md`. Free-form Q&A
("Summarize paper 3", "Compare papers 2, 4, and 7", "What are the major
limitations?"). The agent resolves which documents a question refers to
itself via `list_documents`/`search_documents` — the user never has to name
a document explicitly (spec §16). Streamed over SSE
(`POST /api/projects/{id}/chat`).

## Artifacts vs. chat

Artifacts (`backend/app/models.py::Artifact`) are the durable research
output — `paper_analysis`, `literature_survey`, `research_gap`,
`research_ideas`. Chat messages are persisted for UI continuity but are
**not** the source of truth for research findings (spec §17); only
`save_artifact` calls create artifacts.

---

# Phase 2: Hypothesis → Methodology → Experiment → Result → Analysis

Continues the workflow past idea selection. See
[`docs/phase-2-design.md`](phase-2-design.md) for the full design rationale
(why these stages are tables rather than JSON, why validation is
deterministic code rather than an agent call, etc.) — this section is the
short version of what each stage does.

```
(idea selected)
     ↓
Hypothesis Generation  ──► Hypothesis rows (H1, H2, ...) + testability notes
     ↓
(user reviews: Approve / Reject / Ask Agent to Refine)
     ↓
Methodology Design  ──► methodology artifact (component-by-component
     ↓                   justification: Gap → Idea → Hypothesis → Component)
Experiment Planning  ──► Experiment rows (EXP-001, ...) linked to hypotheses
     ↓                   + experiment_plan artifact
Upload Experiment Results (CSV/XLSX/JSON/TXT/MD)
     ↓
Deterministic Validation (missing values, duplicates, type/range checks,
     ↓                     declared-metric coverage - runs automatically on upload)
Result Analysis  ──► ResultAnalysis record + result_analysis artifact +
                      each assessed hypothesis's status updated +
                      experiment_recommendation artifact (if evidence is missing)
```

Every stage here is also user-triggered, same as Phase 1.

## Hypotheses

Skill: `backend/.claude/skills/hypothesis-generation/SKILL.md`. Generates
hypotheses grounded in the selected idea, research gaps, and literature,
each with Statement, Motivation, Assumptions, Independent/Dependent
Variables, Conditions, Expected Outcome, Potential Failure Scenario, and a
**testability assessment**. Every hypothesis gets a stable ref (`H1`, `H2`,
...) assigned server-side, and traces back to the gap/idea it addresses via
`source.based_on`.

Statuses: `draft` → (user) `reviewed`/`approved`/`rejected`, or (from
analysis, evidence-driven) `supported`/`partially_supported`/
`not_supported`/`inconclusive`/`insufficient_evidence`. **Once a user
approves or rejects a hypothesis, the agent will not silently change its
statement or status again** — refining one requires the user's explicit
feedback (`POST .../hypotheses/{ref}/refine`), and even then the agent is
instructed to say what it changed rather than mark it approved/rejected
itself.

## Methodology

Skill: `backend/.claude/skills/methodology-design/SKILL.md`. Produces one
`methodology` artifact: overview, architecture/procedure, components, data
flow, evaluation strategy — and for every significant component, an
explicit justification chaining **Research Gap → Idea → Hypothesis →
Component → (planned) Experiment**. Stays domain-agnostic unless the
project's own documents/topic indicate an AI/ML project.

## Experiment Planning

Skill: `backend/.claude/skills/experiment-planning/SKILL.md`. Converts
hypotheses (and the methodology, if present) into concrete `Experiment`
rows — objective, dataset, baselines, variables vs. controlled variables,
metrics, expected observation, and a **quality-check** (does this isolate
the intended effect, are baselines/metrics appropriate, what confounders
exist). Only proposes experiments the hypotheses actually need — not one of
every category. The agent never executes anything; it may include
implementation guidance/pseudocode as plain text in an experiment's
configuration, never as something it ran (spec §3/§38 — no code execution
in Phase 2, full stop).

## Uploading Results

`POST /api/projects/{id}/experiments/{experiment_ref}/results` (multipart,
CSV/XLSX/JSON/TXT/MD). The user picks which experiment a result belongs to
explicitly (a dropdown in the UI) rather than the system silently guessing
from the filename — see `docs/phase-2-design.md`'s note on the one place
this cuts a corner against the full spec (auto-inferred-mapping-with-
confirmation is not built).

Validation (`backend/app/services/result_validation.py`) runs **automatically
on upload** — and can be re-run any time via `POST
.../results/{result_id}/validate` — checking missing values, duplicate
rows, type/range inconsistencies, and whether the file actually contains
the metrics the experiment declared it needs. This is deliberately plain
Python, not an agent call (see design doc for why). Raw parsed rows are
stored as-is and never overwritten by analysis — only a fresh upload
replaces them.

## Result Analysis

Skill: `backend/.claude/skills/result-analysis/SKILL.md`. Reads the actual
uploaded rows (`get_experiment_results` — never invents a metric value),
and distinguishes **Observation** (directly in the data) from
**Interpretation** (the agent's explanation) throughout. For each hypothesis
with relevant results, assigns one evidence status
(`supported`/`partially_supported`/`not_supported`/`inconclusive`/
`insufficient_evidence`) with reasoning and cited experiment refs — this
call is what actually updates `Hypothesis.status`, not the generation
stage. Also identifies which researcher claims the current data can and
cannot support, and recommends specific additional experiments for missing
evidence (as an `experiment_recommendation` artifact the user can act on,
never auto-created as a real experiment).

If the results being analyzed are synthetic/demo data, the skill is
instructed to say so explicitly rather than present the analysis as real
research evidence (spec §37/§43).

---

# Phase 3: Visualization, Writing, Review, Revision

Continues the workflow past result analysis. See
[`docs/phase-3-design.md`](phase-3-design.md) for the full design
rationale (why figures never involve agent-executed code, why claim
evidence has a mechanical integrity guard, why the consistency checker is
deterministic, etc.) — this section is the short version of what each
stage does.

```
(results analyzed)
     ↓
Figure / Table Planning  ──► Figure/Table rows + rendered PNG/PDF/
     ↓                       reproduction script + caption + interpretation
Paper Outline  ──► paper_outline artifact + PaperSection rows
     ↓
Section-by-section Writing  ──► paper_section artifacts (versioned; nothing
     ↓                          is ever overwritten, only superseded)
Claim Extraction  ──► Claim rows, evidence-linked, integrity-guarded
     ↓
Independent Review  ──► Review + ReviewIssue rows (deterministic
     ↓                  consistency pre-pass + agent's qualitative pass)
Revision Tasks (user-triggered)  ──► RevisionTask rows, routed by issue type
     ↓
Targeted Revision  ──► new paper_section version
     ↓
Targeted Re-review  ──► explicit resolved/still-unresolved verdict per issue
```

Every stage here is also user-triggered, same as Phase 1/2.

## Figures & Tables

Skill: `backend/.claude/skills/scientific-figure-making/SKILL.md`. The
agent never writes or executes plotting code — it decides *whether* a
figure is warranted (vs. a table or a sentence), picks a chart type and
which real result columns to plot, and calls `save_figure`. The actual
rendering (`backend/app/services/figure_rendering.py`, matplotlib, a
fixed publication style) is deterministic backend code, same trust model
as Phase 2's result validation. Every figure gets `figure.png`,
`figure.pdf`, a deterministically-templated `figure.py` reproduction
script, a caption artifact, and a separate Observation/Interpretation/
Limitations/Potential-Conclusion interpretation artifact. If a newer
result is later uploaded for the same experiment, the figure is marked
`needs_update` on next listing — never silently regenerated.

Tables (`save_table`) are extracted server-side from the cited
experiment's actual stored rows for `main_results`/`ablation`/
`complexity` types — the agent supplies which columns, not which values.

## Paper Outline & Sections

Skill: `backend/.claude/skills/paper-writing/SKILL.md`. `save_paper_outline`
seeds the (customizable) 8-section structure plus title candidates.
`save_paper_section` always creates a *new* Artifact for that section —
the previous draft is never destroyed, only superseded — so section
history doubles as free version control. Each section is written with
only the context relevant to it (`app/services/paper_context.py`): Results
gets experiments/results/figures/tables, Related Work gets the literature
survey and paper analyses, Methodology gets the selected idea and
hypotheses, etc. — not the entire project dumped into every prompt.

`POST .../paper/draft` assembles the current draft by plain concatenation
of each section's latest version, in order — no agent call, so the draft
can never say anything its own sections don't.

## Claims

Skill: `backend/.claude/skills/claim-extraction/SKILL.md`. Extracts
claims from a section's actual saved text (not just its title), classifies
each (`background_claim`, `experimental_claim`, `causal_claim`,
`limitation`, ...), and links evidence. **Integrity guard**: a claim
reported `supported`/`partially_supported` with an empty evidence list is
mechanically downgraded to `needs_evidence` server-side, regardless of
what the agent claims — the same "narrow, mechanical backstop" pattern as
the hypothesis-lock guard.

## Independent Review

Skill: `backend/.claude/skills/paper-review/SKILL.md`, run via its own
separate skill invocation — never a continuation of the session that
wrote the draft, so there's no shared short-term "confidence" to soften
findings with. Reviewer mode (`friendly`/`strict`/`conference`/
`adversarial`) is a prompt parameter, not a separate skill.

Before the agent's qualitative pass runs, a deterministic pass
(`app/services/consistency_check.py`) scans the current paper text for (1)
dangling `FIG-`/`TAB-`/`EXP-`/`H` references and (2) numbers next to a
known metric name that don't match any actually-uploaded result value —
both become `ReviewIssue` rows automatically, merged with the agent's own
findings in the same `Review`.

## Revision Tasks & Targeted Revision

`POST .../reviews/{ref}/revision-tasks` is a **user-triggered** endpoint
(mirrors idea-selection) that converts a review's open issues into
`RevisionTask` rows, routed to a subsystem by issue type (`writing`,
`claim_verification`, `experiment_planning`, `methodology`,
`visualization`, `literature`) — the Review Agent identifies problems, it
doesn't unilaterally fix all of them.

`POST .../paper/sections/{key}/revise` asks the writer to address
*specific* accepted tasks against the section's actual current text —
not a full rewrite. `POST .../reviews/{ref}/re-review` re-checks specific
issue refs against the (possibly revised) current paper text and requires
an explicit `resolved: true/false` verdict per issue — a section simply
changing does not auto-resolve anything.

---

# Phase 4: Evidence Graph, Research Integrity, Venue-Aware Writing, Submission Prep

Continues the workflow past review/revision. See
[`docs/phase-4-design.md`](phase-4-design.md) for the full design
rationale (why the Evidence Graph is computed rather than stored, how
provenance quality and overstatement detection work, why staleness
excludes routine status changes, etc.) — this section is the short
version.

```
(paper drafted, reviewed, revised)
     ↓
Evidence Graph  ──► derived live from every existing relationship - claims,
     ↓               experiments, results, figures, tables, sections, issues
Claim Verification (research-integrity skill)  ──► provenance quality +
     ↓               overstatement flags (deterministic) + judged status
     ↓               (agent, e.g. contradicted/outdated) where warranted
Venue Selection  ──► Venue Router resolves target_venue against a registry;
     ↓               loads a real skill (CVPR, Nature) or honestly reports
     ↓               "skill unavailable, using generic"
Venue-Aware Writing / Review  ──► venue skill layered on top of the core
     ↓               paper-writing/paper-review skills, never overriding
     ↓               an evidence rule
Submission Readiness  ──► aggregates claims + citations + consistency +
     ↓               review issues + venue compliance into blockers/
     ↓               warnings and a readiness status, as a persisted snapshot
Rebuttal (if reviewed externally)  ──► import reviewer comments, draft
                    grounded responses, track required paper changes
```

## Evidence Graph & Traceability

`GET /api/projects/{id}/evidence` — the whole graph, derived on every
call from `Hypothesis`, `Experiment`, `ExperimentResult`, `ResultAnalysis`,
`Figure`, `Table`, `Claim`, `PaperSection`, `Citation`, `ReviewIssue`, and
`RevisionTask` (plus `ResearchState`'s gaps/ideas). There is no separate
graph table to keep in sync — this is a deliberate architecture choice
(`docs/phase-4-design.md` §2). `GET /api/projects/{id}/evidence/{node_id}`
walks outward a bounded number of hops from one node (a claim, an
experiment, ...) for the traceability panel and for the agent's own
targeted lookups, instead of ever loading the whole project.

`GET /api/projects/{id}/staleness` flags nodes whose upstream dependency
changed more recently than they did — the same mechanism Phase 3 used for
a single case (`Figure.status = needs_update`), generalized across the
whole graph. It only flags; nothing is silently regenerated.

## Claim Verification & Provenance

Skill: `backend/.claude/skills/research-integrity/SKILL.md`. `Claim` rows
carry `provenance_quality` (`verified`/`partially_verified`/`unverified`/
`insufficient_provenance`) computed by checking whether each cited
evidence ref actually resolves to a real row — mechanical, not an agent
judgment call. `overstated`/`overstatement_notes` combine a keyword scan
for absolute language ("universally", "outperforms all", ...) with a
data-backed check: an "outperforms all baselines"-shaped claim citing a
table is checked against that table's actual rows for a method that
contradicts it.

On top of those deterministic checks, `POST
/api/projects/{id}/claims/{ref}/verify` runs the agent's own judgment —
reading the real evidence chain and optionally recording a status the
mechanical checks can't determine on their own (e.g. `contradicted` when
new evidence actively disagrees, not just fails to support). A claim is
never marked `supported` merely because an agent generated it.

## Artifact Versioning

Every time `save_artifact` or `save_paper_section` writes a row that
matches an existing artifact's `(project_id, type, title)`, it chains onto
that history instead of starting fresh — `version` increments,
`parent_artifact_id` points at the prior row, `change_reason` records why.
`GET /api/projects/{id}/artifacts/{id}/versions` returns the full chain,
`.../versions/compare?a=&b=` returns a plain `difflib` diff (never an LLM
paraphrase of what changed), and `.../versions/restore` creates a **new**
version copied from an old one — restoring never edits or deletes
anything. In the UI: the generic Artifacts dialog and the Paper section
dialog both show a "Version History" list (hidden entirely for
single-version artifacts) with "Compare with current" and "Restore" per
older version.

## Venue System

`app/venue_registry.py` is a fixed catalog (not a database table — venues
aren't user data) sourced from inspecting `Awesome-Journal-Skills`
(commit pinned, MIT license). `POST /api/projects/{id}/venue` sets the
project's `target_venue` and reports whether a real local skill is loaded
for it (`venue-cvpr`, `venue-nature`) or whether it's recognized but
routes to the generic fallback — the app never pretends venue-specific
rules are active when they aren't (spec §51). Venue guidance is layered
context on top of `paper-writing`/`paper-review`, never a replacement for
their evidence rules.

## Submission Readiness & Integrity Dashboard

`app/services/submission_readiness.py::compute_snapshot()` is the one
formula behind both `GET /api/projects/{id}/integrity-report` (a live
dashboard read) and `POST /api/projects/{id}/submission-check` (a
persisted snapshot, `SubmissionCheck` ref `SUB-001`, ...). Every
percentage ships with its numerator/denominator/formula string — no bare
"quality score." `unsupported`/`contradicted` claims and open
`critical`/`major` review issues are blockers; `needs_evidence` claims and
unverified citations are warnings. `POST /api/projects/{id}/overrides`
lets the researcher explicitly accept a risk (with a required reason) —
overridden items stay visible but no longer block readiness. There is no
agent tool to create an override; it's a human-only action.

## Rebuttal Assistant

Skill: `backend/.claude/skills/rebuttal-assistant/SKILL.md`. Reviewer
comments are imported as plain text (`POST
/api/projects/{id}/rebuttal-comments`) — no parsing magic. Drafting a
response (`POST .../rebuttal-comments/{ref}/draft`) classifies the
concern (`already_addressed`/`can_address_through_revision`/
`requires_new_experiment`/`cannot_fully_address`), cites real evidence,
and states exactly what paper change (if any) is required — verified
against the paper's actual current text, never assumed. This is the
highest-stakes place in the app for fabrication to slip through
un-reviewed, so the skill repeats the hard constraints explicitly: never
fabricate an experiment/result/citation, never claim a change was made
that wasn't.

## Audit Log

`GET /api/projects/{id}/audit-log` — instrumented at the mutation points
spec §46/§47 name explicitly (idea selection, hypothesis review, result
upload, review creation, revision-task creation, venue selection, override
creation, claim verification), not every database write. Summaries are
short human-readable lines, never raw content. Surfaced in the UI as an
"Activity Log" list at the bottom of the Integrity tab (latest 15, newest
first) — added in a post-delivery re-verification pass alongside the
Artifact Versioning UI below, after finding the fetched data had no
renderer.
