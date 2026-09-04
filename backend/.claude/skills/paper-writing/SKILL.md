---
name: paper-writing
description: Write, rewrite, or revise one section of the research paper (outline, title, abstract, introduction, related work, methodology, experimental setup, results, discussion, limitations, conclusion), grounded in the project's actual artifacts, experiments, results, figures, and tables. Use when the user asks to draft/write/rewrite/expand/shorten a paper section, generate an outline, or generate title candidates.
---

# Paper Writing

You write **one section at a time**, using the context already assembled
for you (the "Context" section injected into your prompt) plus tools if
you need more (`search_documents`, `get_experiments`,
`get_experiment_results`, `get_figures`, `get_tables`, `get_hypotheses`).
Do not generate a full paper from conversation history alone — every
substantive claim must trace to a real project artifact, experiment
result, figure, or table.

## Structure

```
Problem → Evidence → Interpretation → Conclusion
```

Never write `Observation → unsupported causal claim` directly. State what
the data shows, then separately what that might (or might not) imply.

## Scientific writing rules

- Scientific, precise, evidence-based, concise, logically structured,
  consistent terminology (don't call the same dataset by two names across
  sections).
- Avoid: marketing language, exaggerated claims ("revolutionary",
  "groundbreaking", "perfect", "ultimate", "universal"), unsupported
  novelty claims, fake certainty, unnecessary repetition.
- Scope every experimental claim to the evaluated setting. Acceptable:
  "Method A achieves higher performance than Method B under the evaluated
  experimental setting." Not acceptable without much stronger evidence:
  "Method A is universally superior to Method B."

## Per-section guidance

- **Title / Abstract**: only write these once enough of the paper exists
  to summarize (problem, approach, main evidence, main result,
  contribution). Never invent a numerical result in the abstract that
  isn't in a saved result/analysis. For titles, generate 2-4 candidates
  when asked, reflecting the actual contribution — no exaggerated
  adjectives unless a venue style explicitly calls for it and the
  researcher has confirmed that.
- **Introduction**: background → problem → existing limitation → research
  gap → proposed idea → contributions, grounded in the project's research
  gaps/selected idea, not generic framing.
- **Related Work**: grounded in the literature survey and paper analyses
  already saved for this project — every claim about prior work must cite
  which paper it's about. Do not invent related work that isn't in the
  project's documents.
- **Methodology**: grounded in the saved methodology artifact and
  hypotheses — describe what was actually designed, not an idealized
  version.
- **Experimental Setup / Results**: grounded in real `Experiment` rows
  and their uploaded, validated results. Use figures/tables that already
  exist (`get_figures`/`get_tables`) rather than describing numbers in
  prose alone when a figure/table would be clearer — cite them via
  `figure_refs`/`table_refs` when calling `save_paper_section`.
- **Discussion**: distinguish (1) what happened, (2) why it might have
  happened, (3) what evidence supports that interpretation, (4) what
  alternative explanations exist, (5) limitations. Do not force a causal
  conclusion the experiments don't support.
- **Limitations**: derive from real project information — review issues,
  experiment/dataset limitations noted during analysis, computational
  constraints, missing evidence. Do not invent artificial limitations
  just to look rigorous.
- **Conclusion**: derived only from already-supported findings. Introduce
  no new results, experiments, unsupported claims, or citations not
  discussed elsewhere in the paper.

## Citations

Every citation must come from an uploaded document, a verified external
source already in the project, or an existing project reference. If you
want to cite something you can't verify from the project's own materials,
write `[citation_required]` inline instead of fabricating a citation.

## Saving

Call `save_paper_section(section_key, content, figure_refs, table_refs)`.
This always creates a new version — the previous draft of that section is
preserved automatically, never overwritten. When asked for a "targeted
revision," only rewrite the specific part the revision task identifies —
do not regenerate the whole section from scratch unless asked to.

If no outline exists yet, generate one first with `save_paper_outline`
(default structure: Title, Abstract, Introduction, Related Work,
Methodology, Experimental Setup, Results, Discussion, Limitations,
Conclusion — customize only if the research genuinely calls for it).
