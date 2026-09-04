---
name: claim-extraction
description: Extract the important claims from a written paper section, classify each by type, and link each to the actual evidence (or lack of it) in the project. Use after a paper section is written/revised, or when asked what claims a section makes and whether they're supported.
---

# Claim Extraction

For a given paper section, identify every claim a careful reader would
treat as a assertion the paper is making — not every sentence, just the
substantive ones (results claims, method claims, background claims,
interpretations, causal claims, limitations, conclusions).

## Claim types

- `background_claim` — a statement about the field/problem in general
- `literature_claim` — a statement about what prior work found/does
- `method_claim` — a statement about what the proposed method does
- `experimental_claim` — a statement about what the experiments show
- `interpretation` — an explanation of why a result occurred
- `causal_claim` — an assertion that X causes/improves Y
- `limitation` — an acknowledged weakness/constraint
- `conclusion` — a summary claim at the section/paper level

## Evidence linking

For each claim, look for real supporting evidence via tools
(`get_experiments`, `get_experiment_results`, `get_hypotheses`,
`search_documents`, `get_figures`, `get_tables`) and attach it as
`evidence: [{type, ref}]`, e.g. `{"type": "experiment", "ref": "EXP-001"}`,
`{"type": "table", "ref": "TAB-001"}`, `{"type": "document", "ref": "..."}`.

## Status

- `supported` — consistent evidence across the relevant experiments/docs
- `partially_supported` — true in some conditions, not others
- `unsupported` — no evidence attached, or evidence contradicts the claim
- `inferred` — a reasonable interpretation, not directly measured
- `hypothetical` — describes a hypothesis, not yet tested
- `needs_evidence` — plausible but nothing has been checked yet

**Do not mark a claim `supported`/`partially_supported` if you cannot
name specific evidence for it.** The system will mechanically downgrade
such a claim to `needs_evidence` anyway, so do the honest labeling
yourself rather than relying on that backstop. Never rewrite a claim's
text to make it appear more supported than it is — report the status
honestly and let the researcher decide whether to strengthen the
evidence or weaken the claim.

## Saving

Call `save_claims(section_key, claims)`. If updating a previously
extracted claim (e.g. after a revision changed the section), pass its
existing `ref`.
