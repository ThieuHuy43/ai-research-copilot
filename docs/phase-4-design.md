# Phase 4 Design — Evidence Graph, Research Integrity, Venue-Aware Writing, Submission Prep

Written before implementation (spec §77), kept accurate afterward. Assumes
familiarity with [`docs/architecture.md`](architecture.md),
[`docs/phase-2-design.md`](phase-2-design.md), and
[`docs/phase-3-design.md`](phase-3-design.md).

## 1. Current system (recap, verified before writing code)

Regression baseline before any Phase 4 change: **64 passed, 18 skipped**.

Phase 1–3 already give us, per project: `ResearchState` (stage + gaps/ideas/
selected idea), `Hypothesis` (ref `H1`, `source.based_on: [GAP-1, IDEA-2]`),
`Experiment` (ref `EXP-001`, `hypothesis_refs`), `ExperimentResult` (raw
uploaded rows, validated), `ResultAnalysis` (`hypothesis_assessments`),
`Figure`/`Table` (both carry `source_experiment_ref`/`source_result_id`/
`source_experiment_refs`), `PaperSection` (`figure_refs`/`table_refs`,
`latest_artifact_id`), `Claim` (`evidence: [{type, ref}]`), `Review`/
`ReviewIssue`/`RevisionTask`. **Every one of these already carries explicit
foreign keys or ref-lists pointing at what it's derived from.** This is the
single most important fact shaping Phase 4's design: the evidence graph
Phase 4 asks for already exists, latent, spread across nine tables' FK/JSON
columns. The question isn't "how do we build a graph" — it's "do we
materialize a tenth copy of it, or compute it from the nine we have."

## 2. Central architectural decision: the evidence graph is computed, not stored

Spec §64 lists `evidence_nodes`/`evidence_edges` as "potential" schema
additions and explicitly says "reuse existing artifact/project relationships
whenever practical. Do not redesign the whole database." Taking that
literally: **`app/services/evidence_graph.py` derives the full graph on
every call from the nine existing tables — there is no `evidence_nodes` or
`evidence_edges` table.**

Why this beats a materialized/agent-populated graph:

- **Zero fabrication risk.** An agent-authored graph could assert an edge
  that doesn't reflect reality (the exact failure mode Phase 1–3 spent most
  of their design effort preventing). A derived graph *cannot* disagree with
  the data — it's a projection of it.
- **Zero staleness/sync risk.** A materialized graph needs to be updated
  every time any of the nine source tables changes, or it silently drifts.
  A computed graph is correct by construction, every time.
- **Matches spec §74/§75 directly.** "Do not load the entire evidence graph
  into every agent context... use targeted retrieval" is exactly what a
  computed, traversable function gives you for free — `get_claim_subtree()`
  walks outward from one node without ever materializing the whole graph.

The same reasoning applies to **artifact dependencies** (§16): rather than
a hand-maintained `artifact_dependencies` table, dependency edges are the
subset of evidence-graph edges of type `derived_from`/`produces`/`tests`/
`visualized_by`/`depends_on` — traversing them *is* the dependency graph.
**Staleness** (§17) is computed the same way Phase 3 already computes
`Figure.status = needs_update`: walk a node's upstream dependencies, compare
timestamps, flag if an upstream is newer.

## 3. Node types and how each is derived

| Node type | Source | Stable ID |
|---|---|---|
| `research_problem` | `ResearchState.research_problem` (one node if non-empty) | `PROBLEM` |
| `research_gap` | `ResearchState.research_gaps[]` | `GAP-n` (existing) |
| `research_idea` | `ResearchState.research_ideas[]` | `IDEA-n` (existing) |
| `hypothesis` | `Hypothesis` | `H<n>` (existing) |
| `method` | the `methodology` Artifact, if any (one node — see §4's scope note on `method_component`) | `ARTIFACT-<id8>` |
| `experiment` | `Experiment` | `EXP-<n>` (existing) |
| `experiment_result` | `ExperimentResult` | `RESULT-<id8>` (new: 8 hex chars of its UUID) |
| `analysis` | `ResultAnalysis` | `ANALYSIS-<id8>` |
| `figure` | `Figure` | `FIG-<n>` (existing) |
| `table` | `Table` | `TAB-<n>` (existing) |
| `claim` | `Claim` | `C<n>` (existing) |
| `paper_section` | `PaperSection` | `SECTION-<key>` |
| `citation` | new `Citation` table (§9) | `CIT-<n>` |
| `review_issue` | `ReviewIssue` | `REV-<n>` (existing) |
| `revision_task` | `RevisionTask` | `TASK-<n>` (existing) |
| `document` | `Document` | `DOC-<id8>` |

**Scope cut:** `method_component` (fine-grained sub-parts of a methodology)
is not separately modeled — Phase 3's `methodology` artifact is narrative
Markdown, not a structured component list, and inventing structure that
isn't there would mean the agent asserting a decomposition the data doesn't
actually contain. One `method` node per methodology artifact is what the
data supports; documented here rather than discovered later.

## 4. Edge types and derivation rules

All edges are computed from real columns, no agent input:

```
idea            --derived_from-->  gap                (ResearchState.research_ideas[].research_gap)
hypothesis      --derived_from-->  gap | idea          (Hypothesis.source.based_on)
experiment      --tests-->         hypothesis          (Experiment.hypothesis_refs)
experiment      --produces-->      experiment_result   (ExperimentResult.experiment_id)
analysis        --derived_from-->  experiment_result   (ResultAnalysis.experiment_refs -> Experiment -> its results)
analysis        --updates-->       hypothesis          (ResultAnalysis.hypothesis_assessments[].hypothesis_ref)
figure          --visualized_by--> experiment_result   (Figure.source_result_id)   [edge drawn result->figure]
table           --derived_from-->  experiment          (Table.source_experiment_refs)
<evidence item> --supports-->      claim               (Claim.evidence[] - type dispatches to experiment/result/figure/table/hypothesis/document/citation)
claim           --mentioned_in-->  paper_section        (Claim.paper_section_key)
paper_section   --depends_on-->    figure | table       (PaperSection.figure_refs/table_refs)
review_issue    --flags-->         <affected_ref>        (ReviewIssue.affected_ref, prefix-parsed: "section:x"->paper_section, "FIG-x"->figure, "Cxxx"->claim, "EXP-x"->experiment, "Hx"->hypothesis)
revision_task   --derived_from-->  review_issue          (RevisionTask.review_issue_ref)
citation        --cites-->         document              (Citation.source_document_id, when the source is an uploaded doc)
```

`flags` is not in spec §7's example list, which is explicitly "at least" —
added because "a review issue about a claim" needs its own verb distinct
from evidence support; reusing `supports` would say the opposite of what's
true.

## 5. Claim lifecycle and verification

`CLAIM_STATUSES` extended with `contradicted`, `outdated`, `rejected`
(spec §9's full list). The existing empty-evidence-downgrade guard
(Phase 3) is kept and extended: `Claim` gains `created_by` (`user_input`/
`document`/`external_source`/`experiment_result`/`agent_inference`/
`agent_generated`), `provenance_quality`, and `overstated`/
`overstatement_notes`.

**Provenance quality is computed, not agent-asserted** (`app/services/
integrity.py::compute_provenance_quality`): for each evidence item, resolve
its `ref` against the real table its `type` implies (does `EXP-001` actually
exist? does `FIG-006` actually exist?). `verified` = every evidence item
resolves; `partially_verified` = some resolve; `unverified` = evidence
exists but none resolve; `insufficient_provenance` = no evidence at all.
This is pure existence-checking — the same "mechanical, not a quality
judgment" backstop philosophy as Phase 3's evidence-emptiness guard.

**Overstatement detection is a deterministic keyword scan**
(`_OVERSTATEMENT_PATTERNS`: "universally", "always outperforms", "in all
cases", "guarantees", "proves that", "perfect", "completely superior", …)
run against claim text, **plus** one concrete data-backed check from spec
§18's own example: if a claim's text matches an "outperforms all
baselines"-shaped pattern and it cites a `table` evidence item, the table's
actual rows are checked — if the top-scoring method doesn't win on every
row for every metric, the claim is flagged `overstated` with the specific
counter-row quoted. The agent is never asked to weaken a claim
automatically (§11) — flagging is code, revising the wording is the
researcher's or the writing skill's job on request.

## 6. Provenance

`Artifact` gains `created_by` (default `"agent"`; `"user"` for the handful
of deterministic backend-only creates like `selected_research_idea`) and
`parent_artifact_id`/`version`/`change_reason` (§14, versioning — see §7).
`source_references` (already existed since Phase 1) *is* the `based_on`
list spec §12 asks for — no new column needed for that part.

## 7. Artifact versioning

One mechanism, applied everywhere, in one place
(`app/services/artifact_versions.py::link_new_version`): whenever a new
`Artifact` is about to be inserted, look up the most recent existing
`Artifact` with the same `(project_id, type, title)`; if found, set the new
row's `parent_artifact_id` to it and `version = parent.version + 1`;
otherwise `version = 1`. Called from the two places artifacts get created —
the generic `save_artifact` tool (covers methodology, experiment_plan,
result_analysis, literature_survey, research_gap, paper_analysis, review,
paper_outline, table, figure_code/caption/interpretation) and
`save_paper_section` (which already had its own by-title matching logic;
now shares this helper instead of duplicating it).

`GET .../artifacts/{id}/versions` walks the `parent_artifact_id` chain in
both directions (root-find, then children-by-parent) to return the full
ordered history. `compare` is a plain `difflib` unified diff over
`.content` plus a set-diff over `.source_references` — text/JSON diffing,
not an LLM summarizing "what changed" (that would be an unverified
paraphrase of a diff we can compute exactly). `restore` creates a **new**
version whose content is copied from the target (never edits/deletes
anything — same immutability convention as everywhere else in this app).

**Scope note:** because matching is by `(type, title)`, artifacts whose
title varies run-to-run (none currently do — every generator uses a fixed
title per type) will not chain. If a future skill starts varying titles,
version chains would need an explicit `supersedes_artifact_id` passed by
the caller instead of title-matching; documented here as the extension
seam.

## 8. Staleness

`app/services/staleness.py::compute_staleness(db, project_id)` walks the
evidence graph's dependency edges (§4) for every downstream node and
compares its own timestamp against each upstream node's timestamp; if an
upstream is newer, the downstream is `stale`. Returned as
`{ref: {status, reason, stale_because: [...]}}`, exactly mirroring how
`Figure.status` staleness already worked in Phase 3 — Phase 4 generalizes
that one-table check into a graph-wide one.

**Found live, fixed before this doc was finalized:** the `produces`
edge (`experiment --produces--> result`) was initially included as a
freshness dependency, on the theory that if the experiment definition
changes, its already-uploaded result might not match anymore. Live testing
against a real project showed this backfires: `Experiment.status`
routinely advances (`planned` → `results_uploaded` → `analyzed`) *as a
direct consequence of* a result being uploaded/analyzed, so nearly every
result got flagged stale purely from normal workflow progression, not a
real signal. `produces` is excluded from the staleness dependency table
(it's still a structural edge in the evidence graph itself, just not used
for freshness comparison) — see `app/services/staleness.py`'s comment for
the full reasoning.

**Scope cut, stated up front:** Methodology → Experiment Plan is the one
pairing from spec §17's own example that is *not* automatically detected —
today's schema has no FK from `Experiment` back to "the methodology version
it was planned from" (Phase 2 never needed one). Adding a speculative link
here risks asserting a dependency that isn't real. Every pairing that *is*
explicitly linked in the schema — Hypothesis→Experiment→Result→Figure/
Table→Claim→PaperSection — is fully covered. Nothing is silently
regenerated (§17): staleness only *flags*; the user (or an explicit
revision-task creation, same as Phase 3's review→task flow) decides what
to do about it.

**Second found-live false positive (post-delivery re-verification, 2026-09-01):**
the same failure class recurred on the `mentioned_in` edge (claim →
section). `verify_claim` unconditionally reassigned
`provenance_quality`/`overstated`/`overstatement_notes` (and `status`/
`reasoning` when a judged status was passed) on every call, even when the
recomputed value was identical to what was already stored. SQLAlchemy marks
an attribute dirty on assignment regardless of whether the new value equals
the old one, so every idempotent re-verify bumped the claim's `updated_at`
— meaning clicking "Verify All Claims" (a routine, repeatable action the
Workflow panel explicitly offers) always flagged every paper section that
mentions any claim as stale, even seconds after verifying with zero actual
change. Fixed in `app/services/claims.py::verify_claim` by comparing
before assigning: a field is only written (and thus only bumps
`updated_at`) when the recomputed value actually differs. Regression test:
`test_verify_claim_idempotent_call_does_not_advance_updated_at` in
`tests/test_phase4_integrity.py`.

## 7a. Artifact versioning UI (added post-delivery, 2026-09-01)

The versioning *mechanism* (§7) and its three API endpoints shipped with
Phase 4, but no frontend component ever called them — a re-verification
pass found zero references to "version" anywhere under `frontend/src/
components`, meaning a researcher could not actually view history, compare,
or restore an artifact through the app despite the backend fully
supporting it. Closed with one shared component,
`frontend/src/components/version-history.tsx`, mounted in both the generic
Artifacts dialog (`artifacts-panel.tsx`) and the Paper section dialog
(`paper-editor.tsx`) — the two places `link_new_version` actually
produces chains. It renders nothing when an artifact has only one version
(no clutter for the common case), and otherwise lists each version with a
"Compare with current" (renders the same `difflib` diff the API already
computes) and "Restore" action. Live-verified end-to-end: rewrote a
section to create v2, confirmed the history list and diff rendered with
zero console errors, then restored v1 and confirmed it created a proper
v3 (`created_by="user"`, `change_reason="Restored from v1"`) without
touching v1/v2 — matching the immutable, never-overwrite convention used
everywhere else in this app.

## 7b. Audit log UI (added post-delivery, 2026-09-01)

Same gap, same fix pattern: `page.tsx` already fetched `GET .../audit-log`
into `Phase4State.auditLog` at delivery time, but nothing rendered it — a
researcher had no way to see the transparency trail the whole integrity
system is meant to provide. Added an "Activity Log" list to the bottom of
`integrity-panel.tsx` (latest 15 of N, newest first, event type badge +
actor + timestamp, no raw content per §46/§47). Live-verified: after the
versioning restore test above, the log's top entry correctly read
"Restored 'Title' to v1 (new v3)" with `actor=user` — confirming the
`artifact_restored` audit event fires correctly and is now actually
visible in the app, not just reachable via the API.

## 9. Citations

New table `citations` (ref `CIT-001`): `paper` (title string), `authors`
(list), `year`, `source_identifier` (DOI/URL/document id — whichever is
actually known), `relevant_passage`, `source_document_id` (FK to
`Document`, nullable — set only when the citation traces to an uploaded
paper), `verification_status`.

**Verification is retrieval-based, not similarity-based** (spec §19's
explicit instruction): `verify_citation` calls the existing
`search_documents` machinery against the cited passage/claim text within
the linked document (when `source_document_id` is set) and requires an
actual passage match, not a title-similarity heuristic. For a citation to
literature **not** uploaded to the project, verification is honestly
`unverified` — there is nothing in-project to check it against, and the
app does not call out to external bibliographic APIs in this phase (no new
external dependency; documented as a Phase 5-able extension, not silently
faked). A citation's `paper`/`authors`/`year`/`source_identifier` fields are
always agent/user-supplied text, never invented by matching-and-guessing —
if the agent doesn't know a DOI, the field stays empty rather than filled
with a plausible-looking fake (spec §20's explicit "never fabricate a DOI").

## 10. Cross-artifact consistency engine

Extends Phase 3's `consistency_check.py` (dangling refs + numeric
mismatches) with one new, concretely-scoped check directly from spec §18's
own example: **claim-vs-table overstatement** (§5 above) — a claim citing a
`table` evidence item that says "outperforms all baselines" is checked
against that table's actual rows. Free-text method-name/dataset-name
mismatch detection (spec §18's "Cross-Distillation" vs. "Cross Knowledge
Distillation" example) is **not** attempted with generic NLP string
matching — false positives from harmless paraphrasing would erode trust in
every other (precise) check this engine makes. Scoped here to what's
actually checkable without guessing: reference existence, numeric values,
and structured claim-vs-table logic.

## 11. Venue system

**`VenueRouter`** (`app/services/venue_router.py`) resolves a
`target_venue` string against a **registry** (`app/venue_registry.py`, a
plain Python constant — venues are a fixed catalog, not user-generated
data, so this isn't a database table). Each entry: `{key, display_name,
type, field, writing_skill, review_skill, source}`. `writing_skill`/
`review_skill` are `None` for the ~200 venues in `Awesome-Journal-Skills`
this phase does not author a local skill for — the router still recognizes
the venue name (so `venue_selected` is a meaningful, auditable action) but
reports "Venue skill unavailable... using generic academic writing/review"
(spec §51) rather than pretending compliance rules exist.

**Concretely authored venue skills** (rewritten in our own words from the
real repo content — see §12): a small number of venues, not all 200+ (spec
§23: "do not assume the exact metadata fields are final... inspect and
adapt" — the adaptation made here is *scope*, choosing depth over breadth
for the venues actually authored). Exact venue list and content finalized
after inspecting the repo (§12 below, filled in post-inspection).

**Conflict resolution** (§50) is enforced by *ordering*, not runtime
arbitration: the venue skill is appended as *additional* context after the
core `paper-writing`/`paper-review` skill instructions, framed explicitly
as "style/structure guidance that never overrides an evidence rule" in the
prompt — the same "Rules:" block in `client.py`'s `SYSTEM_PROMPT` that
already governs every skill continues to apply, and venue skills are never
given tool access or the ability to change what counts as evidence.

## 12. `Awesome-Journal-Skills` inspection

Cloned and inspected directly (`git show`/`git ls-tree`, working around a
Windows `MAX_PATH` checkout failure on one deeply-nested Chinese-journal
path by reading blobs instead of the working tree).

- **Commit pinned:** `36b2bbb357fa51c258311028af66721b5cf99347` (2026-08-27).
- **Real scale:** the README states 4166 skills / 300 packs / 744 venues —
  far more than the spec's "200+" estimate. `git ls-tree` confirms 510
  top-level directories.
- **Two organizational shapes**, both real Claude-Skill-format
  (YAML-frontmatter `SKILL.md`), not uniform "writing + review" pairs:
  - **"Depth" venues** get a whole top-level `<Venue>-Skills/` folder,
    pipeline-decomposed. `CVPR-Skills/` has 11 skills (`cvpr-submission`,
    `cvpr-writing-style`, `cvpr-review-process`, `cvpr-rebuttal`/
    `cvpr-author-response`, `cvpr-camera-ready`, `cvpr-experiments`,
    `cvpr-related-work`, `cvpr-reproducibility`, `cvpr-artifact-evaluation`,
    `cvpr-supplementary`, `cvpr-topic-selection`) plus a resources folder.
    Concrete, dated content: an 8-page limit including figures/tables, an
    explicit "arXiv posting is not an anonymity violation" rule, a
    desk-reject trigger table, and its own self-dating disclaimer ("as read
    on 2026-07-08... reopen the current Author Guidelines before acting on
    any number here") — a discipline this app's own venue skill inherits
    (see the `venue-cvpr` skill's dated-numbers caveat).
  - **"Breadth" venues** are grouped under a category folder, one lighter
    fit/positioning skill each, e.g.
    `English-NaturalScience-Journal-Skills/skills/nature/SKILL.md` — no
    top-level `Nature-Skills/` folder exists. Framed around scope fit and
    desk-reject triggers rather than a mechanical checklist ("Nature...
    publishes a tiny selection... a single, decisive conceptual or
    empirical advance of exceptional significance").
- **License:** MIT (root `LICENSE` and `CVPR-Skills/LICENSE`), Copyright
  Bryce Wang — permissive; this app still rewrites content into its own
  words rather than copying verbatim, for the same consistency-with-
  citation reason as the `figures4papers` integration in Phase 3, but the
  license means concrete facts (page limits, desk-reject criteria) can be
  stated with full confidence rather than hedged.

**Venues concretely authored this phase** (everything else routes to the
documented "recognized but no local skill" fallback, §11):

- **`venue-cvpr`** — adapted from `cvpr-submission`/`cvpr-writing-style`/
  `cvpr-review-process`: page limit, anonymization, structure expectations,
  reproducibility/artifact-evaluation framing, review-criteria emphasis
  (novelty, technical soundness, experimental rigor).
- **`venue-nature`** — adapted from the `nature` skill: significance/scope
  framing, desk-reject triggers, house style (concise, broad-audience
  framing over exhaustive technical detail).
- **generic fallback** (no local skill file — this *is* the "unavailable"
  path, §11) exercised by any other venue name, including ones present in
  the upstream registry's 744 (e.g. ECCV, ACL) that this phase didn't
  author a local skill for.

## 13. Submission readiness

New table `submission_checks` (ref `SUB-001`, a **persisted snapshot** —
same "Review is a snapshot you can look back on" precedent as Phase 3's
`Review`): `venue`, `readiness_status`
(`not_ready`/`needs_revision`/`review_ready`/`submission_ready`),
`blockers` (JSON list), `warnings` (JSON list), and four summary blocks
(`scientific_integrity`, `evidence_coverage`, `paper_consistency`,
`venue_compliance`) — each a small JSON object with the actual counts used,
not just a verdict, so the researcher can see the arithmetic (§62/§63).

`app/services/submission_readiness.py::compute_snapshot()` is the single
function computing both this persisted snapshot **and** the live
`/integrity-report` dashboard (§16) — one formula, two views (a point-in-
time record vs. an always-fresh read), avoiding two copies of "what counts
as a blocker" drifting apart.

**Blocker vs. warning**: a `critical`/`major` open review issue, an
`unsupported`/`contradicted` claim, or a numeric result mismatch is a
blocker; everything else (minor review issues, `needs_evidence` claims,
`unverified`-but-not-`missing` citations) is a warning. `submission_ready`
is never returned while unoverridden blockers remain (§31).

## 14. User overrides

New table `user_overrides` (`target_ref`, `reason`, `created_by="user"`,
`created_at`). Applied only inside `compute_snapshot()`: a blocker whose
`target_ref` has an override is still *listed* (so nothing disappears
silently) but no longer counts against `readiness_status`. Overrides are
user-only — there is no agent tool to create one, matching spec §32's
"the system should require explicit confirmation" (a human action, an
API call, not something the agent can decide for the user).

## 15. Rebuttal Assistant

New table `rebuttal_comments` (ref `RB-001`): `reviewer_label` (user-typed,
e.g. "Reviewer 2"), `comment_id` (user-typed, e.g. "R2C1"), `comment_text`,
`linked_review_issue_ref` (optional), `response_strategy`
(`already_addressed`/`can_address_through_revision`/`requires_new_experiment`/
`cannot_fully_address`), `response_draft`, `evidence` (JSON list, same
`{type, ref}` shape as `Claim.evidence`), `paper_change_required`, `status`
(`draft`/`reviewed`/`approved`/`implemented`).

Skill `rebuttal-assistant`: imports are plain user-typed text (no parsing
magic needed — reviewer comments come as free text pasted by the
researcher), and the skill's prompt explicitly repeats the hard
constraints from spec §36 (never fabricate an experiment/result/citation,
never claim a change was made that wasn't) because a rebuttal draft is the
single highest-stakes place in this app for confident-sounding fabrication
to slip through un-reviewed by a human before going out the door.

## 16. Research Integrity Dashboard & traceability UI

`GET /projects/{id}/integrity-report` returns the live `compute_snapshot()`
output (§13) shaped for the Integrity Panel — every percentage ships with
its numerator/denominator/formula string alongside the number, so the UI
never has to show a bare score (§62/§63's explicit "avoid arbitrary AI
quality scores... explain how calculated").

`GET /projects/{id}/evidence` (whole derived graph, capped/paginated) and
`GET /projects/{id}/evidence/{node_id}` (one node + its immediate edges) —
the traceability panel (§41) walks outward one hop at a time from this
endpoint rather than rendering the whole graph, keeping both the UI and
(when an agent tool wraps the same function for claim verification) the
agent context small, per §74/§75.

Frontend: a **Claim table with an evidence chain drill-down**, not a force-
directed graph canvas (spec §42: "do not overbuild... a simple interactive
dependency view is sufficient") — clicking a claim shows its resolved
evidence chain as a vertical list (claim → evidence → source → paper
section), reusing the same visual language as Phase 3's figure detail
dialog.

## 17. Audit log

New table `audit_events` (`event_type`, `summary` — a short human-readable
line, never raw content per spec §46 — `ref`, `actor`). **Honestly scoped,
not universal**: instrumented at the mutation points spec §46/§47
explicitly names plus their Phase 4 equivalents — idea selection,
hypothesis review, result upload, review creation, revision-task creation,
venue selection, override creation, claim verification. Not every single
database write in the app logs an audit event; the design intent is "the
decisions a human or reviewer would want a paper trail for," not exhaustive
CRUD logging. Documented as the exact instrumented list, not implied
completeness.

## 18. Database changes

New tables: `citations`, `submission_checks`, `user_overrides`,
`rebuttal_comments`, `audit_events`. New columns: `Artifact.created_by`/
`parent_artifact_id`/`version`/`change_reason`; `Claim.created_by`/
`provenance_quality`/`overstated`/`overstatement_notes`. **No**
`evidence_nodes`/`evidence_edges`/`artifact_dependencies` tables — computed
instead (§2). `ReviewIssue.status` gains `reopened` (spec §34).

## 19. API additions

```
GET    /projects/{id}/evidence                       derived graph (paginated)
GET    /projects/{id}/evidence/{node_id}              one node + edges
POST   /projects/{id}/claims/{ref}/verify              (agent) integrity check
GET    /projects/{id}/artifacts/{id}/versions
GET    /projects/{id}/artifacts/{id}/versions/compare?a=&b=
POST   /projects/{id}/artifacts/{id}/versions/restore
GET    /projects/{id}/staleness
GET    /projects/{id}/venues                           registry listing
POST   /projects/{id}/venue                            select target_venue (audited)
GET    /projects/{id}/citations
POST   /projects/{id}/paper/citations/verify            (agent)
POST   /projects/{id}/submission-check                  compute + persist snapshot
GET    /projects/{id}/submission-check                  history
POST   /projects/{id}/overrides
GET    /projects/{id}/rebuttal-comments
POST   /projects/{id}/rebuttal-comments                 import a comment (plain endpoint)
POST   /projects/{id}/rebuttal-comments/{ref}/draft      (agent)
PATCH  /projects/{id}/rebuttal-comments/{ref}
GET    /projects/{id}/integrity-report
GET    /projects/{id}/audit-log
```

## 20. Testing strategy

Fast: evidence-graph derivation against fixture data (correct nodes/edges
for a known small graph), claim provenance-quality computation, claim
overstatement detection (both keyword and table-backed), artifact
versioning (chain creation, compare, restore), staleness detection (a
result re-upload marks its figure stale), venue registry lookup + missing-
venue fallback, submission-readiness blocker/warning classification +
override suppression, audit log presence for each instrumented mutation.

Agent-gated: claim verification end-to-end, venue-aware review with a
concretely-authored venue skill, rebuttal drafting grounded in real
evidence (and refusing to fabricate efficiency numbers, mirroring spec
§68's exact demo scenario).

## 21. Known limitations (stated up front)

- Method/dataset-name free-text mismatch detection is not attempted
  (false-positive risk, §10).
- Methodology→Experiment-Plan staleness isn't auto-detected — no schema
  link exists for it yet (§8).
- Citation verification only works for citations traced to an uploaded
  document; literature not in the project stays honestly `unverified`.
- Venue skills are concretely authored for a handful of venues, not all
  ~200 in `Awesome-Journal-Skills`; every other venue routes to the
  documented "generic + venue name recognized" fallback (§51).
- No PDF export (no new rendering dependency added this phase); export is
  Markdown/JSON only, explicitly not claiming a PDF pipeline exists.
- Audit logging covers the mutation points explicitly named in the spec's
  own examples, not every database write.

## 22. Phase 5 extension points

Documented in `docs/architecture.md`'s extensibility section: a Secure
Experiment Sandbox (Docker/K8s/Slurm-backed) would plug into the *existing*
`ExperimentResult` ingestion path — `ingest_result_upload()` already
accepts parsed rows from anywhere; a sandboxed experiment runner would just
be a second producer of that same call, with the Evidence Graph and
staleness/versioning machinery in this phase requiring zero changes to
represent its output. `Citation.source_identifier` and `verification_status`
are the seam for a future external bibliographic-API integration (Semantic
Scholar/Crossref) without a schema change.
