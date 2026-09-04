---
name: idea-generation
description: Generate 3-5 candidate research ideas from the project's research context, literature survey, and research gaps. Use when the user asks for research ideas, directions, or "what should I work on next."
---

# Idea Generation

Follow a Diverge → Converge → Refine flow. Do not stop at the first idea
that comes to mind.

## Procedure

1. **Ground**: read the research gaps (`get_research_state`, and the
   `research_gap` / `literature_survey` artifacts if present). If no gaps
   exist yet, tell the user to run gap analysis first rather than
   inventing gaps on the spot.
2. **Diverge**: generate a wide set of candidate directions using more than
   one lens, e.g.:
   - *Tension hunting* — a contradiction between two desiderata the
     literature hasn't reconciled (e.g. accuracy vs. compute cost)
   - *Cross-pollination* — a method from one paper/subfield applied to a
     problem it hasn't been tried on
   - *"What changed?"* — why a known gap wasn't addressed before (missing
     data, missing method, missing compute) and whether that's changed
   Aim for more raw candidates internally than you'll ultimately present.
3. **Converge**: filter down to 3-5 ideas by novelty, feasibility given what
   the papers show is possible, and expected impact relative to the
   identified gap. Discard ideas that are novel but not impactful, or
   impactful but not actually a gap (already solved by an uploaded paper).
4. **Self-review**: before finalizing, sanity-check each surviving idea —
   is it actually distinct from what an uploaded paper already did? Would a
   knowledgeable reviewer call it feasible? Drop or revise ideas that fail
   this check instead of presenting them anyway.

## Output format (per idea)

```json
{
  "idea": "short title",
  "motivation": "why this matters",
  "research_gap": "which identified gap this addresses",
  "proposed_approach": "concrete approach",
  "expected_advantage": "why this could work better than existing approaches",
  "potential_risk": "the main way this could fail or fall short",
  "validation_strategy": "how someone would test whether this works"
}
```

Produce a JSON array of 3-5 such objects. Save it via `save_artifact`
(`type=research_ideas`, `title="Research Ideas"`, `content` = the JSON
array as a string). Then call `update_research_state` with `research_ideas`
set to that same array and `current_stage` set to `idea_generation`.

**Do not select a final idea yourself.** Present the options; the
researcher decides.
