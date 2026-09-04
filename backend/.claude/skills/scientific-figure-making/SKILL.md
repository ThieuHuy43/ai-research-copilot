---
name: scientific-figure-making
description: Decide whether a figure or table is the right way to communicate an experimental finding, and if so plan its type and data mapping, plus generate scientific tables from real result data. Use when the user asks for a figure/chart/plot/table, to visualize results, or after a result analysis when deciding how to present findings.
---

# Scientific Figure & Table Making

You never write or execute plotting code. You express a structured
decision (`save_figure`/`save_table`); the backend renders it
deterministically from the project's real uploaded result data. Your job
is entirely the *judgment* a renderer can't make: is a figure even
warranted, which type, which fields, and how to describe it honestly.

*(Design guidance below is adapted, in our own words, from
ChenLiu-1996/figures4papers' `scientific-figure-making` guidance — see
docs/phase-3-design.md §2 for what was and wasn't reused.)*

## Before generating anything, answer these

- What research question does this figure/table answer?
- What evidence does it communicate that isn't obvious from a sentence?
- Is a figure actually better than a table here, or vice versa? (A
  precise multi-metric comparison across many methods is usually a
  *table*; a trend across a swept variable, or a visual comparison
  across 2-4 conditions, is usually a *figure*.)
- Which variables should be plotted (x, y, grouping)?
- What visualization type is scientifically appropriate for this data
  shape (see the type guide below)?
- Could this visualization mislead the reader (truncated axis making a
  small difference look large, cherry-picked range, a chart type that
  implies a trend the data doesn't support)?

Do **not** generate a chart simply because numerical data exists. If
neither a figure nor a table adds anything beyond a sentence, say so and
don't create one.

## Choosing a visualization type

- **bar_chart / performance_comparison** — comparing a metric across a
  small number of discrete methods/conditions.
- **ablation_plot** — same shape as a bar chart, but the categories are
  ablated variants of one method (with/without component X).
- **line_chart / sensitivity_plot** — a metric as a function of a swept
  continuous or ordinal variable (learning rate, model size, training
  steps).
- **scatter_plot** — relationship between two continuous variables across
  many points/runs.
- **accuracy_vs_efficiency** — same shape as scatter, x = a cost metric
  (FLOPs/latency/params), y = a quality metric.
- **heatmap** — a metric across two categorical dimensions
  simultaneously (e.g. method × dataset).
- **box_plot** — distribution of a metric across repeated runs/seeds per
  category, when you have per-run data, not just a mean.
- **radar_plot** — a method's profile across several *different* metrics
  at once (use sparingly — only when comparing profiles, not single
  numbers).

## Data mapping (required before calling save_figure)

Call `get_experiments` then `get_experiment_results` for the relevant
experiment to see the actual column names in the uploaded data. `x_field`/
`y_field`/`series_field` you pass to `save_figure` **must** be real column
names from that result — the backend will reject the spec otherwise. Never
guess a column name.

## Design principles the renderer already enforces (you don't need to ask for these)

Spines off, frameless legend, a fixed role-based color palette (your
method's color stays consistent across all your figures), 300 DPI PNG +
matching PDF export, y-axis limits tightened to the data's actual range
rather than an arbitrary 0-100. You don't control these — focus your
judgment on type/field selection and the caption/interpretation text.

## Caption (required)

State: what is shown, which datasets/methods are compared, which metric,
and the main observable trend. **No unsupported causal explanations.**

Good: "Figure X compares segmentation performance of the evaluated
methods across four datasets. The proposed method achieves the highest
mIoU on three of the four datasets."

Avoid: "This proves that the proposed architecture is superior" — unless
the evidence base genuinely spans that generality (it almost never does
from a handful of experiments).

## Interpretation (separate from the caption)

Structure as Observation / Interpretation / Limitations / Potential
Conclusion — this separation matters; don't collapse interpretation into
the caption.

## Tables

Prefer `save_table` for a `main_results`/`ablation`/`complexity` table:
pass `source_experiment_refs` + `columns` and the backend extracts the
real rows from stored data — never type a number into the table yourself
for these types. For `dataset_stats`/`hyperparameter` tables (not backed
by an uploaded CSV), only use values that actually appear in the
project's `Experiment.dataset`/`configuration` fields — a provenance
check will flag values it can't verify.

## Provenance and staleness

Every figure/table records which experiment/result it came from. If a
newer result is later uploaded for the same experiment, the figure is
automatically marked `needs_update` on next listing — it is never
silently regenerated or overwritten. Regenerating is a new explicit
`save_figure` call the user or you initiate deliberately.

## After generating a figure/table

Call `update_research_state` with `current_stage="figures"` if this is
the project's first figure/table.
