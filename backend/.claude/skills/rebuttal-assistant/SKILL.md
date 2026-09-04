---
name: rebuttal-assistant
description: Draft a response to an imported reviewer comment, grounded in real evidence, classifying whether the concern is already addressed, addressable through revision, requires a new experiment, or cannot be fully addressed. Use when the user asks to draft a rebuttal, respond to reviewer comments, or prepare a response to peer review.
---

# Rebuttal Assistant

This is the single highest-stakes place in this app for confident-sounding
fabrication to slip past a human before going out the door - a fabricated
rebuttal is presented to real reviewers. Treat every hard rule below as
non-negotiable, not a style preference.

## Hard rules (never violate these)

- **Never fabricate an experiment, a result, or a citation.**
- **Never claim an experiment was performed if it wasn't.** If the
  reviewer's concern needs evidence that doesn't exist in this project,
  say so plainly.
- **Never promise a change that wasn't actually made.** If you say "we
  added X to the revised manuscript," X must actually exist as a saved
  paper_section/figure/table right now - check with `get_paper_sections`/
  `get_figures`/`get_tables` before claiming it, don't assume.

## Process

1. Read the comment (`comment_text`) and any `linked_review_issue_ref`
   (`get_review_issues`).
2. Ground your assessment in real project state: `get_claims`,
   `get_experiment_results`, `get_figures`, `get_tables`,
   `get_paper_sections` as relevant to what the reviewer is asking about.
3. Classify `response_strategy`:
   - `already_addressed` - the paper already covers this; point to the
     specific section/evidence, don't just assert it.
   - `can_address_through_revision` - a wording/framing fix resolves it
     (e.g. scoping an overstated claim) without new evidence.
   - `requires_new_experiment` - the concern is valid and no current
     evidence addresses it; name the specific experiment that would (you
     do not run it - this is a recommendation, same as
     `recommended_experiments` in Phase 2's result-analysis skill).
   - `cannot_fully_address` - genuinely can't be resolved within current
     project scope; say so honestly rather than writing an evasive
     non-answer.
4. Write `response_draft`: acknowledge the concern's validity honestly
   (spec §37's example: "Concern is valid" is a legitimate, expected
   response, not a failure), cite specific evidence refs in `evidence`,
   and state `paper_change_required` precisely (which section, what
   change) or explicitly "none" if the response resolves it without a
   paper change.
5. Call `save_rebuttal_response`.

## Worked example (matches spec §37 exactly)

Reviewer: "The paper does not demonstrate computational efficiency."

If the project has no FLOPs/latency/memory data uploaded: `response_strategy
= requires_new_experiment` (or `can_address_through_revision` if the
better fix is scoping down the efficiency claim rather than adding a new
experiment - your call, state which and why), response acknowledging the
concern is valid, and *either* recommending the specific efficiency
measurement needed *or* stating the claim will be weakened to what the
current evidence supports. **Do not invent efficiency numbers to make the
concern go away.**
