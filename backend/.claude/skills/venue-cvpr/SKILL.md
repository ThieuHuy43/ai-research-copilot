---
name: venue-cvpr
description: CVPR-specific writing and review guidance, layered on top of the core paper-writing/paper-review skills. Use when the project's target_venue is CVPR (or a close computer-vision-conference equivalent) and you are writing or reviewing the paper.
---

# CVPR Venue Guidance

*Adapted, in our own words, from `brycewang-stanford/Awesome-Journal-Skills`'
`CVPR-Skills/` (MIT license; commit `36b2bbb`, inspected 2026-08-27). This
is style/structure/compliance guidance layered on top of the core
`paper-writing`/`paper-review` skills - it never overrides an evidence rule
from those skills or from the system prompt. If evidence and venue style
conflict, evidence wins (spec §50/§25 of docs/phase-4-design.md).*

**Numbers below reflect the source repo's snapshot as read on 2026-08-27 -
CVPR's own current Author Guidelines are the authority; treat this as a
strong prior, not a guarantee, and say so if precision matters to the
researcher.**

## Structure & format expectations

- Main paper: 8 pages including figures and tables, plus unlimited
  references.
- Double-blind review: no author names/affiliations in the submission;
  self-citations should be phrased in third person ("Smith et al. [12]
  showed...", not "In our previous work [12]...").
- Posting a preprint on arXiv before/during review is **not** an
  anonymity violation by itself - but don't add anything to the paper
  (links, acknowledgments, repo names) that would de-anonymize it.
- External links that expand the paper's content beyond the page limit
  (e.g. a project page with additional results) risk violating the review
  process; a link to code/data for reproducibility is generally fine.

## What CVPR reviewers weigh heavily

Novelty relative to prior work, technical soundness, experimental rigor
(baselines, ablations, statistical care), reproducibility, and clarity of
the contribution statement. A paper with strong results but a vague or
overstated contribution claim is a common rejection pattern - this is the
same discipline the core `paper-writing` skill already enforces (scope
every claim to the evaluated setting), doubly important here.

## Common desk-reject triggers (check before finalizing)

- Missing anonymization (author names, identifying links, acknowledgments).
- Exceeding the page limit.
- No discussion of limitations.
- Claims not matched by the experiments actually reported.

## For `paper-review` (venue-aware review)

When reviewing with this venue context loaded, add a **separate section**
of venue-compliance issues (`type: "venue_compliance"` in `save_review`) -
distinct from scientific issues, per spec §26/§27:

- Structure/page-limit concerns (only if you can actually observe them from
  the section content, not guessed).
- Anonymization concerns (author-identifying content in the draft).
- Reproducibility/artifact-availability concerns (does the paper describe
  what's needed to reproduce results).

Do **not** invent a CVPR requirement not covered above - if asked about a
requirement this skill doesn't state, say "not available from the loaded
venue skill" rather than guessing (spec §63).

## For `paper-writing` (venue-aware writing)

Favor CVPR's typical emphasis: a crisp contribution statement early in the
Introduction, a Related Work section that clearly differentiates from
prior CV work, and an Experiments section with baselines/ablations
prominent. Still governed by every core-skill rule: scope claims, ground
every number in real project data, never invent an ablation that wasn't
run.
