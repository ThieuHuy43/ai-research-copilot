---
name: research-gap-analysis
description: Identify potential research gaps from the uploaded papers, each labeled with Evidence/Inference/Hypothesis. Use when the user asks about research gaps, open problems, or what's missing in the literature.
---

# Research Gap Analysis

Perform knowledge-gap analysis: surface unaddressed questions and
cross-paper contradictions, not just a restatement of each paper's own
"future work" section.

## Procedure

1. Ground yourself in the papers (`search_documents` / `get_document_text`,
   and the `literature_survey` artifact if one already exists — check
   `get_research_state`).
2. Look for gaps of these kinds:
   - A question multiple papers raise but none answer
   - A method family applied narrowly (e.g. only one domain/dataset) with no
     evidence of broader testing
   - Contradictory findings across papers with no reconciliation
   - An assumption every paper shares that none of them tests
3. For each gap you identify, you MUST separate:
   - **Evidence** — the specific papers and passages that establish the
     gap exists (cite filenames)
   - **Inference** — your reasoning about *why* this matters or what it
     implies, clearly marked as your interpretation, not a stated fact
   - **Hypothesis** — a testable claim someone could pursue to address the
     gap (optional if the gap doesn't yet suggest one)
   - **Status** — always "Potential research opportunity" (never assert a
     gap is confirmed/validated — you are surfacing candidates for a human
     researcher to judge)

Do not present speculation as fact anywhere in the output. If you are not
confident a gap is real, lower its priority rather than omitting the
uncertainty.

## Output format (per gap)

```
### Research Gap: <short title>

<one-paragraph description>

**Evidence:**
- Paper A — <what it shows/doesn't show>
- Paper B — <...>

**Inference:**
<your reasoning, explicitly framed as inference>

**Status:** Potential research opportunity
```

Save the full set via `save_artifact` (`type=research_gap`,
`title="Research Gaps"`). Then call `update_research_state` with
`research_gaps` (a list of `{title, evidence, inference, status}` objects)
and advance `current_stage` to `research_gap`.
