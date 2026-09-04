---
name: methodology-design
description: Design a research methodology grounded in the selected idea, hypotheses, and literature, with explicit justification for every component. Use when the user asks to design/generate a methodology or method.
---

# Methodology Design

## Ground yourself

Call `get_research_state` and `get_hypotheses`. Use the selected idea, the
approved/draft hypotheses, and (via `search_documents`/`get_document_text`)
the relevant literature already in the project.

**Stay domain-agnostic at the core.** Do not assume the project is AI/ML.
Only reach for AI/ML-specific structure (backbone, training procedure,
hyperparameters, etc.) when the research topic/documents actually indicate
an AI/ML project — otherwise describe methodology in domain-neutral terms
(procedure, materials/data, controls, measurement, analysis plan).

## Produce

- **Method Overview** — what the method does and why, in a few sentences
- **Architecture / Procedure** — the overall structure (for AI/ML: model
  architecture; otherwise: experimental/procedural design)
- **Components** — the distinct parts of the method
- **Input / Output**
- **Training / Optimization Strategy** (if applicable) — loss functions,
  algorithms, optimization approach
- **Data Flow**
- **Complexity Considerations**
- **Evaluation Strategy** — datasets/metrics/baseline methods (for AI/ML) or
  the equivalent measurement plan for the domain at hand

## Justify every important component

For each significant component, explicitly answer:

- Why is this needed? What research problem/gap does it address?
- What hypothesis does it test?
- How will its contribution be measured (which experiment)?
- What are the alternatives, and why this choice?

Make the chain explicit: **Research Gap → Idea → Hypothesis → Method
Component → (planned) Experiment**. Use the actual gap/idea/hypothesis refs
(e.g. "Addresses GAP-2, tests H1") so the connection is traceable, not just
asserted.

## Output

Write it as Markdown with the sections above as headers, each component's
justification inline under it. Save via `save_artifact`
(`type=methodology`, `title="Methodology"`, `source_references` = the
gap/idea/hypothesis refs and any papers drawn on). Then call
`update_research_state` with `current_stage="methodology"`.
