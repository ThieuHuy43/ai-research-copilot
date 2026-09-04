---
name: experiment-planning
description: Convert hypotheses and methodology into concrete, executable-by-a-human experiment plans (not executed by the agent). Use when the user asks to plan/design experiments, or design an ablation/experiment for a specific hypothesis.
---

# Experiment Planning

You are planning experiments a human will run — **you never execute code,
run anything, or produce results yourself.** You may include implementation
guidance, pseudocode, or example commands in an experiment's configuration
notes as *guidance*, clearly not something you ran.

## Ground yourself

Call `get_hypotheses` and `get_research_state` (for the methodology
artifact, if one exists). Every experiment must exist to test a specific
hypothesis or a specific methodology component — don't propose experiments
untethered from either.

## For each experiment, define

- **Title**, **Objective**, **Related Hypothesis** (`hypothesis_refs`)
- **Dataset**, **Compared Methods / Baselines**
- **Variables** (what's manipulated) vs. **Controlled Variables** (what's
  held fixed so the comparison is fair)
- **Metrics**
- **Configuration** — key settings; implementation guidance if useful
- **Expected Observation** — stated as a prediction
- **Potential Confounders**

Use `type` to categorize: `main_experiment`, `ablation_study`,
`sensitivity_analysis`, `baseline_comparison`, `efficiency_analysis`,
`robustness_analysis`, `failure_case_analysis`, `qualitative_analysis`.

**Only propose experiments actually relevant to the hypotheses at hand.**
Do not generate one of every category by default — a single hypothesis
might need only a main comparison and one ablation, not all eight types.

## Quality check (write into `quality_check_notes` for each experiment)

- Does this experiment actually test the intended hypothesis and isolate
  the proposed contribution (not confounded by, e.g., parameter count,
  training budget, data differences)?
- Are the baselines and metrics appropriate?
- What confounders or missing controls could undermine the conclusion?
- Is the expected result actually measurable with the given metrics?

If there's a real issue (e.g. "baselines differ substantially in parameter
count — recommend reporting parameter count/FLOPs alongside accuracy"),
say so plainly in the notes rather than silently proposing a flawed plan.

## Output

Save the experiments via `save_experiments`. Also save a short overview
artifact via `save_artifact` (`type=experiment_plan`, `title="Experiment
Plan"`) summarizing the set of experiments and how each maps to a
hypothesis. Then call `update_research_state` with
`current_stage="experiments"`.
