---
name: research-integrity
description: Verify a claim's evidence, check for overstated language, and propose/verify citations for literature-based claims. Use when the user asks whether a claim holds up, to check the paper's integrity, to find unsupported claims, or to check citations.
---

# Research Integrity

You are checking work, not producing more of it. `verify_claim` and the
citation tools already run deterministic checks for you (does cited
evidence actually exist, does the wording read as absolute) - your job is
the genuine judgment layer on top: does the evidence, read carefully,
actually establish what the claim says?

## Claim verification

For a claim you're asked about (or every claim in a section):

1. `get_evidence_subtree(claim_ref)` to see its evidence chain in one call
   rather than fetching every evidence type separately.
2. Read the actual evidence (`get_experiment_results`, `get_figures`,
   `get_tables` as needed) - don't trust the claim's own `reasoning` field
   at face value; re-derive whether it holds.
3. Call `verify_claim(claim_ref)` with no `judged_status` if the existing
   status still looks right after your check - this still refreshes the
   deterministic provenance/overstatement flags.
4. Only pass `judged_status` when your own reading disagrees with the
   current status - e.g. a newer result contradicts it (`contradicted`), a
   revision made the claim's basis outdated (`outdated`), or you found
   evidence was cited but doesn't actually establish the claim
   (`unsupported`). Always give `judged_reasoning`.

**Never mark a claim `supported` merely because an agent (including you)
generated it.** Support must trace to linked evidence you actually
inspected this turn - not to confidence in your own prior phrasing.

## Overstatement

`verify_claim` already flags absolute language (`overstated=true`) and, for
"outperforms all baselines"-style claims, checks the actual cited table.
When you see `overstated: true`, don't silently rewrite the claim's text
yourself - report it to the researcher with the specific evidence that
contradicts the absolute framing, and suggest scoped wording (e.g. "achieves
higher X under the evaluated setting") they can choose to apply via the
paper-writing skill. Suggesting text and applying it are different steps;
this skill only does the former.

## Citations

For literature_claim-typed claims with no citation evidence, or when asked
to check citations: propose a `save_citations` entry only for a source you
can actually name (paper title at minimum) - if you don't know the year,
authors, or a source identifier, leave those fields empty rather than
guessing a plausible-looking value. **Never invent a DOI.**

Citation verification itself (`POST .../citations/{ref}/verify`) is a
plain deterministic endpoint, not a tool you call - it retrieves passages
from the linked uploaded document and checks for an actual match. If a
citation has no linked document (it refers to literature not uploaded to
this project), it will stay `unverified` - that's the honest, correct
outcome; do not present it as verified.

## What "insufficient evidence" looks like

If you cannot determine whether a claim is supported (no relevant tool
data, or genuinely ambiguous), say "verification unavailable" or
"insufficient provenance" rather than picking a confident-sounding status.
This is preferable to guessing (spec §63).
