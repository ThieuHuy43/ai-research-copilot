# External Repository Survey

This document summarizes four external GitHub repositories inspected as reference
material for the AI Research Copilot. All content below is based on what was
actually retrieved via WebFetch (README, file tree, and select SKILL.md files).
Nothing here is guessed or fabricated; where detail could not be confirmed, that
is noted explicitly.

## 1. Overview of Each Repo

### academic-research-skills (Imbad0202)

A Claude Code skill suite covering the full academic pipeline — research, writing,
peer review, and publication — via a 10-stage orchestrator (`academic-pipeline`)
that coordinates several agent-based skills. Tagline from the README: *"AI is
your copilot, not the pilot."*

Four primary skills:
- **deep-research** (v2.12.1) — 13-agent research pipeline with 8 modes
  (full, quick, review, lit-review, three-way-scan, fact-check, socratic,
  systematic-review). Its 6-phase workflow (Scoping → Investigation → Analysis
  → Composition → Review → Revision) includes a bibliography agent (systematic
  search strategy, PRISMA-style inclusion/exclusion), a synthesis agent that
  performs "knowledge gap analysis," a source-verification agent using an
  evidence hierarchy (Levels I–VII) and predatory-journal screening, and an
  ethics-review agent that halts on fabrication, plagiarism, or missing AI
  disclosure.
- **academic-paper** (v3.3.1) — 12-agent writing pipeline, 11 modes (full,
  plan, outline-only, revision, abstract-only, lit-review, citation-check,
  disclosure, rebuttal-audit, etc.).
- **academic-paper-reviewer** (v1.11.1) — 7-agent multi-perspective peer
  review, 6 modes.
- **academic-pipeline** (v3.21.1) — orchestrates the above end-to-end with
  mandatory integrity checkpoints.

Structure: `.claude-plugin/`, `.claude/`, `academic-paper/`,
`academic-paper-reviewer/`, `academic-pipeline/`, `agents/`, `commands/`,
`deep-research/`, `docs/`, `evals/`, `examples/`, `hooks/`, `scripts/`
(verification utilities such as `temporal_integrity_audit.py`,
`claim_audit_pipeline.py`, `semantic_scholar_client.py`), `shared/`,
`skills/`, `tests/`, plus governance docs (`CONTRIBUTING.md`,
`GOVERNANCE.md`, `SECURITY.md`, `CITATION.cff`).

**License:** CC-BY-NC 4.0 (Creative Commons Attribution-NonCommercial 4.0),
confirmed via badge and LICENSE file. Requires attribution and prohibits
commercial use.

### AI-Research-SKILLs (Orchestra-Research)

A large, general-purpose skills library ("the most comprehensive open-source
skills library enabling AI agents to autonomously conduct AI research — from
idea to paper") with 98 skills across 23 numbered categories, mostly focused
on ML/AI *systems* engineering: model architectures, tokenization,
fine-tuning frameworks, distributed training, inference serving, RAG,
mechanistic interpretability, multimodal, and agent orchestration tooling
(e.g., skills wrapping LitGPT, Axolotl, vLLM, DeepSpeed, TransformerLens,
LangChain, etc.).

Two categories are directly relevant to Phase 1:
- **20-ml-paper-writing/** (2 skills)
- **21-research-ideation/** (2 skills): `brainstorming-research-ideas` and
  `creative-thinking-for-research`. The former defines a 3-phase
  Diverge → Converge → Refine workflow: Diverge generates 10–20 candidate
  ideas using ten ideation frameworks (tension hunting, boundary probing,
  cross-pollination, abstraction-ladder moves, failure analysis, stakeholder
  rotation, etc.); Converge filters by clarity/feasibility/impact down to
  3–5 ideas; Refine turns the top idea into a concrete plan with hypothesis
  and validation experiments. It also includes a "Framework Selection Guide"
  and a "Common Pitfalls" table (novelty-without-impact, premature
  convergence).

Installable as an npm package (`npx @orchestra-research/ai-research-skills`)
across multiple agent hosts (Claude Code, Cursor, OpenCode, Gemini CLI).
Structure also includes `0-autoresearch-skill/` (orchestration layer),
`packages/ai-research-skills/`, `demos/`, `docs/`, `scripts/`.

**License:** MIT, confirmed via badge and LICENSE file (individual skills may
reference third-party libraries under their own licenses).

### figures4papers (ChenLiu-1996)

A personal, much smaller repository: *"a centralized repository of my own
Python scripts for high-quality figures,"* maintained by a Yale PhD candidate,
containing reusable plotting code used in papers published at Nature Machine
Intelligence, ICML, NeurIPS, and ECCV. Not a general research-workflow skill
suite — it is a figure-generation code archive plus one Claude/Cursor-compatible
skill.

Structure:
- `scientific-figure-making/` — an LLM skill folder containing `SKILL.md` and
  a `references/` set (`api.md`, `common-patterns.md`, `demos.md`,
  `design-theory.md`, `tutorials.md`) covering figure design theory, API
  conventions, and reusable patterns for bar plots, 3D spheres, radar plots,
  line plots, concept plots, and trend plots.
- Per-paper figure folders: `figure_Brainteaser/`, `figure_CellSpliceNet/`,
  `figure_Cflows/`, `figure_Dispersion/`, `figure_ImmunoStruct/`,
  `figure_RNAGenScape/`, `figure_VIGIL/`, `figure_ophthal_review/`.
- `assets/` — miscellaneous figures.

Content is narrow and code/design-focused rather than a research-workflow or
literature-review skill set — nothing here addresses literature survey,
research gaps, or idea generation.

**License:** No LICENSE file or license badge was visible on the repo page —
recorded here as "no license visible" rather than assumed.

### Awesome-Journal-Skills (brycewang-stanford)

A collection of Claude Code/Codex "skill packs" tailored to specific academic
journals and conferences — 200+ venues including AER, QJE, Nature, Cell,
CVPR, ACL, and major Chinese economics/management journals (管理世界,
经济研究). Per the README, it assists with "选题、识别策略到表格规范与审稿回复全流程"
(topic selection, identification strategy, table formatting standards, and
peer-review response, end to end).

Structure: paired folders per venue, generally `<JOURNAL>-Skills/` (the skill
pack) alongside a parallel content folder (e.g. `AER-Skills/`, `QJE-Skills/`,
`Cell-Skills/`, `Nature-Skills/`), covering topic selection, empirical/causal
inference methodology, table/figure formatting conventions specific to that
venue, and referee-response protocols. Associated with the product
www.copaper.ai. ~1.0k stars / 135 forks at time of inspection.

**License:** MIT, indicated at the repository level.

## 2. Used in Phase 1

Phase 1 of the AI Research Copilot generates literature surveys, research
gaps, and research ideas from uploaded papers via a Claude agent. We are
**not copying files, code, or SKILL.md content from these repositories
verbatim or wholesale.** We are writing our own `SKILL.md`-style prompt
files from scratch, informed by specific patterns observed in two of the
four repos:

**From `academic-research-skills` (deep-research skill):**
- The **6-phase pipeline shape** (Scoping → Investigation → Analysis →
  Composition → Review → Revision) informs how our own literature-survey
  prompt sequences work: clarify the research question/scope first, then
  search/ingest, then synthesize, then draft, then self-critique.
- The **"knowledge gap analysis"** concept performed by their synthesis
  agent directly informs how our own research-gap-generation prompt is
  framed: after thematic synthesis of uploaded papers, explicitly instruct
  the agent to surface unaddressed questions and cross-paper contradictions
  rather than only summarizing.
- Their **source-verification / evidence-hierarchy discipline** ("every
  claim must have a citation — no unsupported assertions," explicit
  contradiction disclosure when sources disagree) informs the *research
  integrity guidance* we bake into our own prompts: require every claim in
  a generated survey to trace to an uploaded paper, and require the agent
  to flag disagreement between sources instead of silently picking one.
- Their **devil's-advocate / ethics-review checkpoint pattern** (a
  mandatory self-critique pass before finalizing output) informs a review
  step we add to our own idea-generation prompt, so generated research
  ideas get an internal feasibility/novelty sanity check before being shown
  to the user.

**From `Orchestra-Research/AI-Research-SKILLs` (`21-research-ideation`):**
- The **Diverge → Converge → Refine** three-phase structure from
  `brainstorming-research-ideas` directly shapes our own idea-generation
  prompt's control flow: generate a broad set of candidate ideas first,
  filter by clarity/feasibility/impact, then refine the strongest one into
  a concrete plan (hypothesis + suggested validation approach).
- A subset of their **ten ideation frameworks** — specifically tension
  hunting (contradictions between desiderata), cross-pollination (borrowing
  methods across subfields), and the "what changed?" lens (why a gap wasn't
  addressed before) — inform prompt instructions we write for turning an
  identified research gap into candidate research ideas.
- We are **not** adapting anything from their other 21 skill categories
  (model architecture, fine-tuning, distributed training, inference
  serving, etc.) — those are out of scope for Phase 1's literature/gap/idea
  focus, and the repo is otherwise a general ML-engineering skills library,
  not a research-methodology one.

Both adaptations are limited to *prompt structure and methodology* — the
phase sequencing, the named checkpoints, and the ideation heuristics — turned
into our own original instructions inside our own skill files (e.g. a
`literature-survey/SKILL.md`, `research-gap/SKILL.md`, and
`idea-generation/SKILL.md` under our app's skills directory). No text, code,
or file structure from either repository is reused as-is.

## 3. Future Integration Points (Not Phase 1)

Two of the four repos are earmarked for **later phases**, not Phase 1:

- **`figures4papers` → Visualization Skill — implemented in Phase 3.**
  This prediction held: Phase 3 added a `scientific-figure-making`
  Skill informed by this repo's `SKILL.md`/`references/` design guidance
  (palette, typography, layout rules), rewritten in our own words rather
  than copied (no LICENSE file was found on the repo, so verbatim reuse
  was avoided). Unlike the "Visualization Agent" framing anticipated
  here, it was implemented as one more Skill on the existing single
  orchestrator, not a separate agent — no capability gap required a
  second agent. See `docs/phase-3-design.md` §2-3 for the actual
  integration (what was reused, what wasn't, and why figure *generation*
  itself stayed deterministic backend code rather than agent-executed
  code, matching Phase 1/2's no-code-execution constraint).

- **`Awesome-Journal-Skills` → venue-specific writing assistance —
  implemented in Phase 4.** This prediction also held. The real repo turned
  out far larger than estimated here (4166 skills / 744 venues per its own
  README, not "200+"), organized as either a whole `<Venue>-Skills/` folder
  (pipeline-decomposed, e.g. `CVPR-Skills/`) or a single lighter skill
  nested under a category folder (e.g. Nature under
  `English-NaturalScience-Journal-Skills/skills/nature/`). Phase 4 pinned
  commit `36b2bbb357fa51c258311028af66721b5cf99347` (2026-08-27, MIT
  license) and authored two concrete venue skills from it
  (`venue-cvpr`, `venue-nature`, rewritten in our own words), routed
  through a `VenueRouter`/registry that recognizes many more venue names
  than it has local skills for — an unauthored venue is never presented as
  compliant, it explicitly reports "skill unavailable, using generic."
  See `docs/phase-4-design.md` §11-12 for the full integration design and
  what content was drawn from where.

Both are deferred because Phase 1's scope is intentionally narrow —
literature survey, research-gap identification, and idea generation from
uploaded papers — and neither figure generation nor venue-specific
formatting is needed to deliver that scope.
