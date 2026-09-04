# Phase 3 Design — Visualization, Writing, Review, Revision

This document is written *before* implementation (per the Phase 3 spec's
§73 requirement) and is kept accurate afterward. It assumes familiarity
with [`docs/architecture.md`](architecture.md) and
[`docs/phase-2-design.md`](phase-2-design.md).

## 1. Current Phase 1/2 architecture (recap, as verified before writing code)

- **Single agent orchestrator** (`backend/app/agent/client.py`): every
  workflow action is one fresh (non-`resume`d) `ClaudeSDKClient` call, fed a
  `build_context_brief()` snapshot + a `/skill-name` prompt. The agent's
  only capabilities are the in-process MCP tools in `app/agent/tools.py`
  and Skills in `backend/.claude/skills/*/SKILL.md` — no Bash/Read/Write/
  WebFetch, so it cannot execute code or touch the filesystem.
- **Structured tables for anything with a lifecycle/status** (Hypothesis,
  Experiment, ExperimentResult, ResultAnalysis), with stable server-assigned
  refs (`H1`, `EXP-001`) — never trust LLM-generated numbering.
- **Artifact model reused for narrative output** (`paper_analysis`,
  `literature_survey`, `methodology`, `result_analysis`, ...) — immutable,
  append-only rows (`save_artifact` always `INSERT`s, never `UPDATE`s).
  This turns out to give free version history: nothing in Phase 1/2 ever
  edits an existing artifact's content.
- **Deterministic (non-LLM) validation** for anything with a factual right
  answer (`result_validation.py`): missing values, duplicates, type/range
  checks. LLM judgment is reserved for genuinely judgment-requiring work
  (methodology design, hypothesis assessment).
- **"Locked" human decisions the agent cannot silently overwrite**
  (`HYPOTHESIS_USER_LOCKED_STATUSES` guard in `services/hypotheses.py`).
- **`ResearchState`** holds only small denormalized state (current stage,
  research context/problem, selected idea); gaps/ideas/hypotheses/
  experiments/analyses are queried live from their own tables when building
  the context brief, not duplicated into `ResearchState` JSON.
- `init_db()` runs `Base.metadata.create_all` on startup — no separate
  migration tooling; new tables just need to be registered on `Base`.

Regression baseline before any Phase 3 change: **43 passed, 12 skipped**
(`pytest`, agent-gated tests skipped without `RUN_AGENT_TESTS=1`).

## 2. `figures4papers` inspection (spec §4, §73)

Cloned `https://github.com/ChenLiu-1996/figures4papers` (shallow) and read
it directly rather than assuming. Findings:

- It already ships a `scientific-figure-making/SKILL.md` +
  `references/{api.md,common-patterns.md,demos.md,design-theory.md,
  tutorials.md}` — written specifically to be consumed as a Claude
  Code/Cursor/Codex skill (its own README documents installing it that way).
- It is **matplotlib-only** (no seaborn/plotly), and it is **prose +
  design guidance**, not a shared importable library: `tutorials.md`
  explicitly states the repo does not ship a tracked shared module —
  the function signatures in `api.md` (`apply_publication_style`,
  `make_grouped_bar`, `make_trend`, `make_heatmap`, `make_scatter`, a
  `PALETTE`/`FigureStyle`) are a *spec to implement*, not code to import.
  The `figure_<Project>/plot_*.py` scripts are real runnable examples, but
  project-specific one-offs, not a reusable module.
- **No LICENSE file** anywhere in the repo → standard copyright applies. Its
  README explicitly invites installing/referencing the skill from an agent
  tool, which covers *using* the guidance, but not republishing its prose
  or scripts verbatim.

**Decision:** vendor a **curated, rewritten** skill, not a copy.
`backend/.claude/skills/scientific-figure-making/SKILL.md` is written in
our own words, credits the source in a footer, and encodes the concrete
design rules that mattered most (spines off, frameless legends, a fixed
6-color role-based palette, 300 DPI PNG + PDF export, tight y-limits
instead of 0–100, one subplot dedicated to the legend on dense charts).
The matplotlib helper functions it tells the agent... **no**: per the "no
arbitrary code execution" constraint (§67, §2) the agent never writes or
runs plotting code at all. The skill exists purely to inform the
*planning* judgment (is a figure useful, which type, which fields) that
the agent expresses as a structured tool call — see §3.

## 3. The "no code execution" resolution for figures

Phase 1/2 established a hard rule: the agent has no Bash/Write tool and
never executes anything. Phase 3 needs `.png`/`.pdf`/`.py` figure outputs.
These are not in tension if generation stays where Phase 2's result
validation already put this class of problem: **deterministic backend
code, not agent-executed code.**

```
Agent (Skill: scientific-figure-making)
   → decides: is a figure warranted, which type, which fields, caption, interpretation
   → calls save_figure(FigureSpec)          [structured JSON, not code]
        ↓
Backend (app/services/figure_rendering.py — code WE wrote, not agent-generated)
   → loads the cited ExperimentResult.raw_data
   → validates the spec against real data (fields exist, types plot-able)
   → renders figure.png + figure.pdf with matplotlib (Agg backend)
   → renders figure.py — a deterministically *templated* script that
     reproduces the chart from the same data, for a human to re-run;
     never executed by us or the agent
   → persists Figure row + figure_code/figure_caption/figure_interpretation Artifacts
```

The agent never sees or writes Python. `figure.py` is generated the same
way an invoice PDF is "generated" by a template — filled from the
structured spec, not synthesized token-by-token and executed. This keeps
Phase 3 fully compliant with §2/§67's "no arbitrary code execution,
ever" and mirrors the existing Evidence-vs-Interpretation and
deterministic-validation patterns instead of inventing a new one.

## 4. Figure architecture

**New table `figures`** (`ref` = `FIG-001`, ...):

```
id, ref, project_id,
title, purpose, research_question,
source_experiment_ref, source_result_id,
visualization_type,               # one of FIGURE_TYPES (§7 of spec)
x_field, y_field, series_field, dataset_field,   # column names in the source result's schema
png_path, pdf_path,               # backend/storage/<project>/figures/<ref>.{png,pdf}
code_artifact_id, caption_artifact_id, interpretation_artifact_id,  # FK -> artifacts
source_result_created_at,         # snapshot, for staleness detection (§10)
status,                           # current | needs_update
notes,
created_at, updated_at
```

**Planning discipline** (spec §6) lives entirely in the skill's prompt: it
must answer "what research question does this answer / is a figure better
than a table / could it mislead" *before* calling `save_figure`, and is
told to prefer `save_table` or plain prose when a figure isn't warranted.
This is a prompting constraint, not a code constraint — same trust model
already used for "don't fabricate a metric" in Phase 2's result-analysis
skill, which held up under live testing.

**Rendering** (`figure_rendering.py`) implements one renderer per
structural shape, and maps the 10 spec chart types onto them (several are
the same shape with different intent/labeling):

| `visualization_type` | renderer |
|---|---|
| `bar_chart`, `performance_comparison`, `ablation_plot` | grouped bar |
| `line_chart`, `sensitivity_plot` | line |
| `scatter_plot`, `accuracy_vs_efficiency` | scatter |
| `heatmap` | heatmap (pivot `x_field`×`series_field` → `y_field`) |
| `box_plot` | box |
| `radar_plot` | radar/spider |

Style constants (palette, spines-off, DPI, frameless legend) are fixed
Python constants in `figure_rendering.py`, not agent-controlled — this is
what satisfies "readable typography / publication suitability" (§11)
deterministically rather than hoping the LLM gets matplotlib defaults
right.

**Validation** (`validate_figure_spec`, deterministic, called before
rendering) distinguishes the three kinds of check the spec calls out
(§11): *data validation* (do `x_field`/`y_field`/`series_field` exist in
the cited result's schema, is the result itself `valid`/
`valid_with_warnings` not `invalid`) is code; *design validation* (spines,
palette, DPI) is enforced by construction in the renderer; *scientific
interpretation* (does the chart support the claimed research question) is
left to the agent's caption/interpretation text, which a human reviews —
we do not attempt to automate judging that.

**Provenance / staleness** (§10): `source_result_created_at` is snapshotted
at generation time. `GET .../figures` recomputes on read: if a newer
`ExperimentResult` now exists for the same experiment, the figure's
`status` flips to `needs_update` (persisted) but its file/content is left
untouched — regeneration is a new explicit `save_figure` call (creates a
new Figure row + new artifacts; the old ones stay, satisfying "don't
auto-overwrite").

**Serving images**: `GET /api/projects/{id}/figures/{ref}/image?format=png|pdf`
streams the file via `FileResponse`, scoped to the project directory (same
project-isolation discipline as document/result storage — see §9 Security).

## 5. Tables (spec §14)

**New table `tables`** (`ref` = `TAB-001`): `table_type`
(`main_results`/`ablation`/`dataset_stats`/`complexity`/`hyperparameter`),
`source_experiment_refs`, `columns`, `rows`, `artifact_id` (rendered
Markdown), `status`, timestamps.

To satisfy "do not invent missing values" **without another LLM-trust
leap**, `save_table` has two modes:

- **Result-backed** (`main_results`, `ablation`, `complexity`): the agent
  passes `source_experiment_refs` + a list of `columns` (names, must exist
  in those results' `detected_schema`) + optional row filters. The backend
  extracts the actual matching rows from stored `raw_data` server-side —
  the agent never types in a number that ends up in the table. This is the
  same trust model as `get_experiment_results`, just for table assembly.
- **Configuration-backed** (`dataset_stats`, `hyperparameter`): sourced
  from `Experiment.dataset`/`Experiment.configuration`, which are already
  real project data (not invented), but not literally CSV rows. The agent
  supplies rows referencing an `experiment_ref`; the backend does a
  best-effort substring provenance check against that experiment's
  `configuration`/`dataset` text and attaches a warning (not a hard
  block) when a numeric value can't be found there. Documented here as the
  one place this phase accepts an LLM-typed value, and why.

## 6. Paper writing architecture

```
ResearchState + Hypotheses + Experiments + ExperimentResults + ResultAnalyses
+ Figures + Tables + Literature artifacts
      ↓
Paper Context Builder (app/services/paper_context.py — OUR code selects
  what's relevant per section, per spec §18; the agent is not handed the
  entire project on every call)
      ↓
Writing Skill (backend/.claude/skills/paper-writing/SKILL.md)
      ↓
save_paper_section  →  new paper_section Artifact (append-only, so a
                        previous draft of the same section is never
                        destroyed — §34's "preserve previous content" is
                        satisfied by the existing artifact-is-immutable
                        convention, no new versioning system needed)
                    →  upsert PaperSection row (section_key → latest
                        artifact_id + status), for the dashboard/nav
```

**New table `paper_sections`**: `section_key` (`title`, `abstract`,
`introduction`, `related_work`, `methodology`, `experimental_setup`,
`results`, `discussion`, `limitations`, `conclusion`, or a custom key —
the outline is user/agent-customizable per §16), `title`, `status`
(`not_started`/`drafted`/`reviewed`/`revised`), `order_index`,
`latest_artifact_id`, `figure_refs`, `table_refs`, `claim_refs`,
timestamps. One row per section *slot*; its content history is the
ordered set of `paper_section` Artifacts sharing that `section_key`.

**Outline** (§17): `save_paper_outline` writes one `paper_outline`
Artifact (Markdown) plus seeds/reorders `paper_sections` rows from it —
customizing structure is just editing that table.

**Draft assembly** (§55/§56/§70.9-12): `paper_draft` is *not* something
the agent writes as one blob (spec §15 forbids generating a full paper
from conversation history alone, and asking an LLM to reproduce N
sections verbatim invites drift/fabrication). `POST .../paper/draft` is a
plain deterministic concatenation of each section's current
`latest_artifact_id` content, in `order_index` order, into one new
`paper_draft` Artifact — same "mechanical assembly is code, judgment is
the agent" split used for `save_result_analysis` vs. its Markdown
renderer in Phase 2.

**Per-section context** (§18): implemented as literal Python `if/elif` on
`section_key` in `paper_context.py`, e.g. Results pulls Experiments +
ExperimentResults + ResultAnalyses + Figures/Tables citing those
experiments; Related Work pulls literature_survey + paper_analysis
artifacts + research_gaps; Methodology pulls the selected idea +
hypotheses + methodology artifact. This is the "retrieve only relevant
context" requirement — done in code, not left to agent discretion.

## 7. Claims (spec §20-25)

**New table `claims`** (`ref` = `C001`): `paper_section_key`, `text`,
`claim_type` (`background_claim`/`literature_claim`/`method_claim`/
`experimental_claim`/`interpretation`/`causal_claim`/`limitation`/
`conclusion`), `status` (`supported`/`partially_supported`/`unsupported`/
`inferred`/`hypothetical`/`needs_evidence`), `evidence` (JSON list of
`{type, ref}`, e.g. `{"type":"experiment","ref":"EXP-001"}`), `reasoning`.

`save_claims` (agent tool, called after `save_paper_section`) has one
**server-side integrity guard**, the same shape as the hypothesis-lock
guard: if the agent reports `status="supported"` or
`"partially_supported"` but supplies an **empty** `evidence` list, the
backend downgrades it to `needs_evidence` and returns a warning the agent
must surface. This is a narrow, mechanical check (empty list, not "is
this evidence any good" — that judgment stays with the agent/skill/human
reviewer) but it closes the one purely mechanical way a claim could claim
support it structurally doesn't have.

## 8. Review & revision (spec §26-36)

**New tables**: `reviews` (`ref` = `REVIEW-001`, `reviewer_mode`, summary,
strengths, `overall_assessment`, `artifact_id` → full report Markdown),
`review_issues` (`ref` = `REV-001`, `review_id`, `type`, `severity`,
`description`, `affected_ref` — a free-form ref string like `FIG-003`,
`section:results`, or `C007` rather than a single FK, since an issue can
point at a section, figure, table, or claim; `recommended_action`,
`status`), `revision_tasks` (`ref` = `TASK-001`, `review_issue_ref`,
`affected_ref`, `recommended_action`, `priority`, `status`, `routed_to` —
one of the §32 subsystem labels).

**Independence from the writer** (§62): the review skill's prompt
explicitly frames it as adversarial to the draft, not collaborative, and
— more importantly — it is a *separate skill invocation* (`/paper-review`,
its own system framing) from `/paper-writing`, so it is never run as a
continuation of the same session/turn that wrote the draft (consistent
with the whole app's "fresh session per call" design — there's no shared
short-term memory for the review to inherit the writer's confidence from).

**Deterministic pre-pass** (spec §57-60, "Consistency Checks"): before the
agent's qualitative review runs, `app/services/consistency_check.py` (pure
Python, no LLM) scans every current paper section's text for:
1. **Reference existence** — every `FIG-\d+`/`TAB-\d+`/`EXP-\d+`/`H\d+`
   token mentioned must exist in the project; unknown refs become
   `reference_error` issues.
2. **Numeric result consistency** — numbers adjacent to a known metric
   name (from any `Experiment.metrics` in the project) are compared
   (tolerance-based) against the closest value actually present in a
   `valid`/`valid_with_warnings` `ExperimentResult`; a mismatch beyond
   tolerance becomes a `result_mismatch` issue, `major` severity.

These become `ReviewIssue` rows attached to the same `Review`, before the
agent's qualitative pass (novelty, soundness, clarity, ...) adds its own
via `save_review`. This is a bounded, honest implementation of §57-60 —
full semantic consistency (e.g. "500 images" vs. "1,000 images" prose
mismatch with no attached number-metric pattern) is out of scope for this
phase and is called out under Known Limitations.

**Revision tasks are user-gated, not automatic** (§32's "identify, not
necessarily solve"): `POST .../reviews/{ref}/revision-tasks` is a plain
endpoint the *user* triggers (mirroring the idea-selection precedent) that
converts a review's currently-`open` issues into `RevisionTask` rows,
routed by `type` → subsystem per the §32 table. Nothing is auto-created by
the agent mid-review.

**Targeted revision + re-review** (§33-36): `revise_paper_section` reuses
`save_paper_section` (new Artifact, same section_key) with a prompt that
includes only the specific accepted `RevisionTask`(s) for that section —
not "rewrite the whole paper." Re-review is `POST
.../reviews/{ref}/re-review`, which re-runs *only* the consistency
pre-pass plus an agent pass scoped to the specific issue refs supplied,
and requires the agent to explicitly state `resolved` / `still_unresolved`
per issue — it does not auto-close an issue just because the section text
changed (§35's explicit requirement), enforced by the skill prompt plus
the fact that `review_issues.status` only changes via that explicit tool
call, never as a side effect of `save_paper_section`.

## 9. `ResearchState` extension

Minimal, matching the established "small denormalized state + live table
queries" pattern:

```python
paper: dict | None   # {"draft_status": "...", "review_status": "..."}
```

Figures/tables/claims/reviews/revision_tasks are **not** duplicated into
`ResearchState` JSON — `build_context_brief` gains new sections that query
those tables live, exactly like Phase 2 did for hypotheses/experiments.
`STAGES` gains `figures`, `writing`, `review`, `revision`.

## 10. Database changes

New tables: `figures`, `tables`, `paper_sections`, `claims`, `reviews`,
`review_issues`, `revision_tasks`. All FK to `projects.id` with
`ondelete="CASCADE"` (consistent with every existing table), so project
deletion cascades correctly and the existing `delete_project` storage
cleanup (`backend/app/api/projects.py`) is extended to also remove
`storage/<project>/figures/`. `Base.metadata.create_all` picks these up
automatically on next backend start — no manual migration step, same as
Phase 2's tables.

`ARTIFACT_TYPES` gains: `paper_outline`, `paper_section`, `paper_draft`,
`figure_code`, `figure_caption`, `figure_interpretation`, `table`,
`review`. (Individual claims/review_issues/revision_tasks do **not** get
per-item Artifacts, matching the existing precedent that Hypothesis/
Experiment rows don't either — only the aggregate narrative outputs do.)

## 11. API additions

All under the existing `/api/projects/{project_id}` prefix, new router
`app/api/paper.py`:

```
POST   /figures                       (agent) generate a figure from a spec
GET    /figures                       list, with staleness recomputed
GET    /figures/{ref}
GET    /figures/{ref}/image?format=png|pdf
POST   /tables                        (agent) generate a table
GET    /tables
GET    /tables/{ref}
POST   /paper/outline                 (agent)
GET    /paper/outline
POST   /paper/sections/{section_key}  (agent) write/rewrite one section
GET    /paper/sections
GET    /paper/sections/{section_key}/history   (all artifact versions)
POST   /paper/draft                   deterministic assembly (no agent call)
GET    /paper/draft
POST   /paper/claims                  (agent) extract claims for a section
GET    /claims
POST   /reviews                       (agent) run a review (reviewer_mode param)
GET    /reviews
GET    /reviews/{ref}
GET    /reviews/{ref}/issues
POST   /reviews/{ref}/revision-tasks  user-triggered: issues → tasks
GET    /revision-tasks
PATCH  /revision-tasks/{ref}          user accept/reject/status change
POST   /paper/sections/{section_key}/revise   (agent) targeted revision
POST   /reviews/{ref}/re-review       (agent) targeted re-review
```

`target_venue` (already a `Project` column since Phase 1) is passed into
the writing/review prompts when set, but no venue-specific rules activate
automatically (§44) — it's inert metadata until Phase 4.

## 12. UI additions

Three new ArtifactsPanel-style tabs/workspaces, following the existing
`hypothesis-board.tsx`/`analysis-panel.tsx` pattern (a dedicated component
per structured-data type, not shoehorned into the generic artifact
viewer):

- `figure-board.tsx` — grid of figure cards (PNG preview via the image
  endpoint), a detail view with caption/interpretation/source
  result/code, Regenerate action.
- `paper-editor.tsx` — section list with status dots (spec §37's
  ✓/●/○), Markdown rendering (reuse `react-markdown`+`remark-gfm`
  already in the project) with math via `remark-math`/`rehype-katex`,
  per-section Generate/Rewrite actions, "Assemble Draft" button.
- `review-board.tsx` — review report (strengths/concerns/unsupported
  claims/missing evidence), issue list with severity badges, "Create
  Revision Tasks" button, revision task list with routing/status,
  clicking an issue jumps to the affected section/figure/claim.
- `claim-list.tsx` — claims with status icon + evidence refs (rendered
  inside the paper editor per section, and as a project-wide list).

`WorkflowPanel` gains a "Figures", "Writing", "Review" action group,
gated the same way Phase 2's groups are (`hasAnalyses`, `hasSections`,
`hasDraft`).

## 13. External skill integration (spec §43)

New skills, loaded the same way as the existing 9 (markdown files under
`backend/.claude/skills/`, listed in `client.py`'s `SKILL_NAMES`, invoked
via the same `/skill-name` prompt-prefix convention — no parallel skill
framework):

- `scientific-figure-making` — rewritten-in-our-words distillation of
  `figures4papers`' guidance (see §2/§3 above).
- `paper-writing` — academic writing rules (§19, §24, §51-56).
- `claim-extraction` — §20-23.
- `paper-review` — §26-30, §61 (reviewer mode passed as a prompt
  parameter/config, not a separate skill per mode — one skill, four
  framings, per spec §61's "may be configuration rather than separate
  agents").

`SKILL_NAMES` passed to `ClaudeAgentOptions(skills=...)` grows to 13; each
call still only invokes the one relevant skill via its `/skill-name`
prefix — no request loads all skills (§43's "do not load all skills on
every request" is already how the SDK's Skill tool works: `skills=` lists
what's *available* for the Skill tool to look up, not what's injected).

## 14. Testing strategy

Unit (fast, no live agent): figure/table metadata CRUD, figure-result
provenance/staleness, paper outline CRUD, claim CRUD + the empty-evidence
downgrade guard, review issue CRUD + status transitions, revision task
routing table, consistency-checker reference/numeric mismatch detection
against fixture data — all pure-Python/DB, same style as
`test_hypotheses.py`/`test_experiments.py`.

Agent-gated (`RUN_AGENT_TESTS=1`, mirrors `test_phase2_agent_workflow.py`):
figure generation from a real uploaded result, paper section generation
grounded in real artifacts, claim extraction, a full review producing
issues, revision + targeted re-review changing an issue's status.

Integration/e2e (`test_phase3_e2e.py`, mirrors `test_phase2_e2e.py`):
Result Analysis → Figure → Caption → Outline → Results section → Claims →
Review → (synthetic) unsupported claim detected → Revision Task → Revise →
Re-review, run against the Phase 2 synthetic demo project's existing
fixture data — never mixed with a real project (same rule as Phase 2).

## 15. Known limitations (stated up front, not discovered later)

- Table generation's "configuration-backed" mode (dataset stats,
  hyperparameters) accepts agent-typed values with a soft provenance
  warning, not a hard block — the one place this phase doesn't fully
  close the fabrication gap (see §5).
- The consistency checker only catches numeric-value and reference-ID
  mismatches; free-text factual contradictions (e.g. two prose sentences
  disagreeing about a dataset's size with no attached metric pattern) are
  left to the agent reviewer's judgment, not deterministically caught.
- No figure regeneration diffing — regenerating creates a new Figure row
  rather than showing a visual diff against the stale one.
- No venue-specific formatting/rules (explicitly deferred to Phase 4 per
  spec §44/§72).

## 16. Live verification findings (fixed before this doc was finalized)

Live end-to-end testing against a running backend/frontend (not just
pytest) surfaced two real gaps, both fixed:

- **Skills that need to read a paper section's actual text had no way
  to.** `get_paper_sections` only returns status metadata; the section's
  written content lives in an Artifact. `run_claim_extraction`,
  `run_paper_review`, `run_targeted_revision`, and `run_re_review` in
  `app/agent/client.py` now fetch and inject the real section text (via
  new `_get_section_content`/`_assemble_current_paper_text` helpers)
  directly into the prompt, the same way `build_context_brief` injects
  everything else — instead of asking the agent to work from metadata
  alone. Verified live: claim extraction initially self-reported this gap
  and worked around it by re-deriving claims from evidence rather than
  reading the actual drafted prose; after the fix it read the real text
  directly.
- **`ResearchState.paper` (draft_status/review_status) was defined but
  never written.** `assemble_paper_draft` now sets `draft_status`
  (`partial`/`complete`) and `save_review` now sets `review_status`
  (`reviewed`/`needs_major_revision`), and `create_tasks_from_review`
  advances `current_stage` to `revision`.
- A frontend layout bug was also caught live: the Artifacts panel's tab
  strip (6 tabs, several with count badges) overflowed the fixed 360px
  right column and got silently clipped rather than wrapping — not
  visible from `next build`'s type-check alone. Fixed by making the tab
  strip horizontally scrollable (`overflow-x-auto`, `flex-none` tabs)
  instead of forcing equal-width flex items.

## 17. Future Phase 4 integration points

`target_venue` on `Project` and the reviewer-mode parameter on `/reviews`
are the two extension seams: Phase 4 can add a Venue Router that (a) maps
`target_venue` to venue-specific writing/review rule sets loaded as
additional skill context, and (b) adds venue-specific `ReviewIssue` types
(formatting, page limits, anonymization) without touching the core
review/revision loop. `RevisionTask.routed_to` already anticipates a
Rebuttal Assistant (add `rebuttal` as a routing target). Artifact
immutability already gives cheap version history; a real Artifact
versioning UI (diff view) can be layered on without a schema change. The
`affected_ref` string convention on `ReviewIssue` is deliberately loose
(not a strict FK) so a future full Evidence Graph can supersede it by
resolving those refs into graph edges without a migration.
