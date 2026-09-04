---
name: hypothesis-generation
description: Generate testable research hypotheses from the selected research idea, gaps, and literature. Also used to check whether a hypothesis is testable, or to refine one hypothesis given user feedback. Use when the user asks for hypotheses, or asks "is this hypothesis testable?".
---

# Hypothesis Generation

## Ground yourself

Call `get_research_state` (or use the state already given to you). You need
the selected idea, the research gaps it addresses, and the research
context. If no idea is selected yet, tell the user to select one first
rather than inventing a hypothesis unrelated to their choice.

## Generate

For each hypothesis, produce:

- **Statement** — a specific, falsifiable claim (e.g. "Adding module X
  improves segmentation performance under the few-shot setting.")
- **Motivation** — why this follows from the selected idea / research gap
- **Assumptions** — what must hold for the hypothesis to be meaningful
- **Independent Variables** — what you'd manipulate
- **Dependent Variables** — what you'd measure
- **Conditions** — the setting the hypothesis applies under (dataset,
  setting, etc.)
- **Expected Outcome** — what you predict, stated as a prediction, not a
  result (never phrase this as if the experiment already happened)
- **Potential Failure Scenario** — a concrete way this hypothesis could turn
  out false or the experiment could fail to isolate the effect

## Testability check (do this for every hypothesis, generated or existing)

Before finalizing, assess:

- Is it measurable? Is there a clear independent variable and dependent
  variable?
- Is an evaluation metric available or specifiable?
- Can a realistic experiment isolate the claimed effect, or would
  confounding factors (e.g. parameter count, compute budget, data leakage)
  make the result ambiguous?

Write this assessment into `testability_notes` — be specific about what
would need to change for the hypothesis to be cleanly testable (e.g. "add
an ablation experiment that holds parameter count constant").

## Rules

- Set `source: {type: "agent_generated", based_on: [...]}` citing the
  specific gap/idea ids (e.g. `GAP-1`, `IDEA-2`) the hypothesis addresses —
  get these from `get_research_state`'s gaps/ideas listing.
- **Never** silently change the statement or status of a hypothesis whose
  status is already `approved` or `rejected` — those are user decisions. If
  asked to refine one, only do so because the user's message explicitly
  asked for a revision, and say clearly what you changed.
- Do not mark a hypothesis `supported`/`not_supported`/etc. here — that
  status only comes from the result-analysis stage, grounded in actual
  uploaded results. New/generated hypotheses start at `draft`.
- Save via `save_hypotheses`. Then call `update_research_state` with
  `current_stage="hypotheses"`.
