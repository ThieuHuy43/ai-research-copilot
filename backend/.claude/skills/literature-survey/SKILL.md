---
name: literature-survey
description: Compare all processed papers in a project and produce a structured literature survey (research areas, method taxonomy, comparison table, trends, limitations). Use when the user asks to analyze/survey/compare all papers in the project.
---

# Literature Survey

Produce a synthesis across *all* processed papers in the project, not a
per-paper summary. Follow this sequence (adapted from a scoping →
investigation → synthesis pipeline shape):

## Procedure

1. **Scope**: call `get_research_state` (or use the state already given to
   you) to confirm the project's research topic and which documents are
   processed.
2. **Investigate**: use `search_documents` with several targeted queries
   (methods used, datasets used, problem framing, results, stated
   limitations) rather than one broad query, so you pull passages from every
   paper, not just the most similar one. Use `get_document_text` for papers
   that need closer reading.
3. **Synthesize**, producing each of these sections:

- **Research Areas** — the distinct sub-topics/themes the papers collectively cover
- **Method Taxonomy** — group the papers by methodological approach/family
- **Comparison Table** — a Markdown table with one row per paper: paper,
  method, dataset, key result, notable limitation
- **Research Trends** — what's changing across the papers (e.g. by year, by
  approach) — only state a trend if the evidence actually supports it
- **Limitations** — limitations of the body of work as a whole, not just
  individual papers (e.g. a dataset every paper reuses, an evaluation
  protocol nobody questions)

## Integrity rules

- Every claim must cite the specific paper(s) it comes from (by filename).
- If two papers disagree or use incompatible framings, say so explicitly —
  do not silently pick one paper's framing as ground truth.
- If there is only one processed paper, say so plainly and produce a
  single-paper analysis instead of fabricating a "comparison."

## Output

Save as Markdown via `save_artifact` (`type=literature_survey`,
`title="Literature Survey"`, `source_references` = all paper filenames
used). Then call `update_research_state` to advance `current_stage` to
`literature_survey` and record a concise `research_context` summarizing
what's now known.
