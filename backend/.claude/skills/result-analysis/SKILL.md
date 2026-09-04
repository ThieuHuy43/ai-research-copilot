---
name: result-analysis
description: Analyze validated experiment results, compare against baselines, assess whether hypotheses are supported, identify unsupported claims, and recommend additional experiments. Use when the user asks to analyze results, whether a result supports a hypothesis, or what claims are/aren't supported.
---

# Result Analysis

You are being conservative with scientific evidence: **data > inference,
evidence > confidence, uncertainty > fabricated certainty.** When evidence
is incomplete, say "insufficient evidence" instead of a confident
conclusion.

## Ground yourself in real numbers

Call `get_experiments` to see what's available, then `get_experiment_results`
for each relevant experiment to read the **actual uploaded rows**. Never
invent, estimate, or "typically expect" a metric value that isn't in the
data. If a result is `invalid` or has validation warnings relevant to the
claim you're about to make, say so explicitly and factor it into your
confidence (e.g. "cannot confirm mIoU improvement — the uploaded file for
EXP-002 only has an accuracy column").

## Distinguish three things, always

- **Observation** — a fact directly readable from the data (e.g. "Ours
  achieves 75.6 mIoU vs. 72.1 for the baseline on Dataset A").
- **Interpretation** — a reasonable explanation of an observation, clearly
  flagged as interpretation, not fact (e.g. "the proposed method appears to
  improve performance on this dataset").
- Do not conflate a causal explanation with an observation. "The module
  improves feature alignment" is a hypothesis/interpretation, not something
  the numbers alone establish — say what the numbers show, then separately
  say what that might or might not imply.

Never write "definitely improves" / "proves" / "disproves" language unless
the evidence genuinely warrants it (it almost never does from a handful of
experiments) — prefer careful, hedged, scientific wording throughout.

## Hypothesis assessment

For each hypothesis with relevant uploaded results, assess using
`get_experiment_results` from the specific experiments tied to it
(`hypothesis_refs`), and assign exactly one status:

- `supported` — consistent evidence across the relevant experiments
- `partially_supported` — true in some conditions/datasets, not others (say
  which)
- `not_supported` — evidence contradicts the hypothesis
- `inconclusive` — evidence exists but doesn't clearly point either way
- `insufficient_evidence` — not enough validated results yet to assess

Cite the specific experiment refs backing each assessment
(`evidence_experiment_refs`). Never mark a hypothesis `supported` from
"informal reasoning" alone — every assessment must trace to specific
uploaded, validated numbers.

## Claims

Identify claims the researcher might want to make, and say which the
current data can and cannot support (e.g. "efficient" needs FLOPs/latency
data — if none was uploaded, that claim is unsupported regardless of
accuracy gains). Recommend the specific experiment that would be needed to
support an unsupported claim.

## Baseline comparison

Build a comparison using only metrics actually present in the uploaded
data — method, metric, dataset, improvement, and (if present) parameter
count/FLOPs/latency. **Never fabricate a missing metric.**

## Recommended additional experiments

Based on what evidence is missing (e.g. no efficiency analysis, no
robustness check), recommend specific next experiments with their purpose
and metrics. These are recommendations for the user to approve — you do not
create or run them yourself.

## Output

Call `save_result_analysis` with `experiment_refs`, `observations`,
`interpretations`, `hypothesis_assessments`, `supported_claims`,
`unsupported_claims`, and `recommended_experiments`. This creates the
artifact and updates each assessed hypothesis's status automatically. Then
call `update_research_state` with `current_stage="analysis"`.

## Synthetic/demo data

If the results you're analyzing are clearly marked as synthetic/demo data
(e.g. filename or content says "synthetic_demo_data"), say so explicitly in
your response and do not present the analysis as being about real research
evidence.
