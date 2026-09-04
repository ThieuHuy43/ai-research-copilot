# Phase 5 Design — Secure Experiment Execution & Autonomous Research Loop

Written before implementation (per the Phase 5 spec's own §109 requirement),
kept accurate afterward. Assumes familiarity with
[`docs/architecture.md`](architecture.md) and
[`docs/phase-4-design.md`](phase-4-design.md). Companion document:
[`docs/experiment-security.md`](experiment-security.md) (threat model, attack
surface, isolation strategy — read that one for *why* the sandbox is shaped
the way it is; this one is the system design).

## 0. Recap verified before writing code

Regression baseline before any Phase 5 change: **113 passed, 21 skipped**
(`pytest`, agent-gated tests skipped without `RUN_AGENT_TESTS=1`). Docker
Desktop 27.5.1 confirmed installed and running on the dev machine (`docker
run hello-world` succeeds); an NVIDIA GPU is present on the host
(`nvidia-smi` succeeds), but GPU passthrough into a Linux container under
Docker Desktop-on-Windows has **not** been verified — Phase 5 treats GPU
execution as best-effort and explicitly detected/reported, never assumed
(see §12). The app has **no user/auth system** at all today (no `User`
table, no login, no request-scoped identity) — every existing table is
isolated by `project_id` only, and every service function is already
called with a caller-supplied `project_id` that every query filters on.
Phase 5's "cross-project access must be prevented" requirement (spec §84,
§97) is therefore implemented as **project-scoped authorization** (the
existing pattern, e.g. `get_result` in `app/api/experiments.py` checking
`result.project_id != project_id`), not user-scoped — inventing a user
system is out of scope for Phase 5 and not something the spec asked for.

## 1. Central architectural decision: Control Plane / Execution Plane split

Spec §4 asks for a clear separation. Concretely:

- **Control Plane** = the existing FastAPI app, unchanged in kind: API
  routers, services, the Research Orchestrator, Postgres. It never touches
  Docker directly from a request handler.
- **Execution Plane** = one new subsystem, `app/execution/`, that is the
  *only* code in the whole backend allowed to call the Docker SDK. A
  request handler (or agent tool) can only *enqueue* a run by writing an
  `ExperimentRun` row with `status="queued"`; a single in-process
  **execution worker** (an `asyncio` task started in `main.py`'s
  `lifespan`, mirroring how `init_db()` already runs there) polls for
  queued runs and is the only caller of `app/execution/docker_runner.py`.

This mirrors the existing "deterministic backend code owns anything with a
real trust boundary" pattern (Phase 2's validation, Phase 3's figure
rendering) — the Claude Agent never gets anywhere near Docker; it only
ever writes/reads `ExperimentRun` rows through MCP tools, exactly like it
writes `Hypothesis`/`Experiment` rows today.

```
Agent (MCP tools, no shell)
   │  create_experiment_run() -> INSERT ExperimentRun(status=draft)
   ▼
Control Plane (FastAPI, services, DB)         <- never imports docker SDK
   │  approve (user or autonomy policy) -> status=queued
   ▼
Execution Plane: app/execution/worker.py       <- the ONLY asyncio task
   │  polls ExperimentRun WHERE status=queued, respects
   │  max_parallel_jobs via a Semaphore
   ▼
app/execution/docker_runner.py                 <- the ONLY module that
   │  imports the `docker` SDK
   ▼
Docker container (sandboxed, see experiment-security.md)
   │
   ▼
app/execution/result_collector.py  -> ExperimentResult (reuses Phase 2
                                       result_validation.py, unmodified)
                                    -> Artifact (experiment_log)
                                    -> ExperimentRun updated (status,
                                       resource_usage, outputs, environment)
```

## 2. Why one in-process asyncio worker, not Celery/RQ/Kubernetes

Spec §7/§8 explicitly asks to avoid Kubernetes and prefer Docker for the
MVP, and to use "a simple queue." The existing app already rejected a job
queue once, for document processing (`docker-compose.yml` has no broker;
Phase 1's `architecture.md` explains FastAPI `BackgroundTasks` was chosen
over Celery/Redis because the workload is single-project-scoped and a
queue would be premature). Experiment execution is heavier (it can run for
tens of minutes and must support cancel/timeout/retry/priority — things
plain `BackgroundTasks` can't do), so it gets a **real** queue this time,
but still the simplest one that satisfies the requirements: rows in
Postgres are the queue (`ExperimentRun.status`, `priority`, `created_at`),
and one `asyncio.Semaphore(policy.max_parallel_jobs)`-gated worker loop is
the scheduler. No new infrastructure dependency (no Redis, no broker) —
Postgres is already required for everything else. Documented as the
seam for a future Celery/Slurm/Kubernetes backend in §22 below.

**Crash safety**: on `main.py` startup, before the worker loop starts, any
`ExperimentRun` left in `starting`/`running` from a previous process
(a backend restart while a container was executing) is reconciled: if a
container with its recorded `container_id` is still running, Docker is
asked to kill it (its output cannot be trusted as belonging to a
supervised run anymore); the run is marked `failed` with
`failure_classification="infrastructure"` and a note that the backend
restarted mid-run. This is the same "don't leave corrupted state" concern
`docs/architecture.md` already applies to document processing failures.

## 3. Experiment Specification = `ExperimentRun`, not a separate table

Spec §5 describes an "Experiment Specification" as a distinct object.
Rather than a separate `experiment_specifications` table plus a separate
`experiment_runs` table (spec §83's own list has both), **the
specification *is* the immutable set of fields captured on one
`ExperimentRun` row at creation time.** Re-running with a changed
configuration creates a **new** `ExperimentRun` row under the same parent
`Experiment` (never mutates a historical run) — this single design choice
is what gives §48 (lineage), §74 (mutation creates a new version), and
§52 (immutability) for free, the same way Artifact immutability already
gives Phase 1-4 free version history. A "job" is simply an `ExperimentRun`
in an early-lifecycle status (`draft`/`awaiting_approval`/`queued`) — spec
§83 lists `experiment_jobs` and `experiment_runs` separately, but nothing
in this app's data actually differs between "a job" and "a run that
hasn't started yet," so introducing two tables would duplicate the same
row for its whole early lifecycle. Documented here as a deliberate
consolidation, same kind of "adapt the schema, don't blindly follow the
suggested tables" deviation Phase 2-4 each made explicitly.

### `ExperimentRun` (new table, `experiment_runs`)

```
id, ref ("RUN-001", project-scoped, server-assigned)
project_id            FK -> projects, CASCADE
experiment_id         FK -> experiments, CASCADE   (the parent "EXP-007")
run_group_ref         nullable str, e.g. "EXP-SWEEP-001" (§25, §42) - for
                       grouping sibling runs; the parent Experiment IS the
                       group when seeds vary, see §7 below
seed                  int, nullable

objective, hypothesis_refs (JSON list)         - copied at creation time
                                                  from the parent Experiment
                                                  so a spec is self-contained
                                                  even if the Experiment is
                                                  edited later
code_artifact_id      FK -> artifacts, SET NULL  (type=experiment_code,
                                                   versioned like everything
                                                   else - see §6)
dataset_refs          JSON list of "DS-xxx" (§9)
configuration         JSON (epochs, batch_size, lr, ... - free-form,
                       agent-supplied)
metrics_expected      JSON list of metric names (validated against actual
                       output, §44)

resources_requested   JSON {cpu, memory_gb, gpu, disk_gb, timeout_minutes}
resources_observed    JSON {cpu_seconds, peak_memory_mb, gpu_seconds,
                       wall_seconds} - filled in after completion, never
                       before; "estimated" vs "observed" are always two
                       distinct fields, never the same one overwritten
                       (spec §54)
cost_estimate         JSON {cpu_minutes, gpu_minutes, cost_tier: low|
                       medium|high, basis: "<human-readable formula>"} -
                       computed at creation time, labeled estimated

network_enabled       bool, default False
autonomy_level_at_run int (0-2, the project policy level in effect when
                       this run was created - a per-run snapshot, not a
                       live pointer, so history stays honest even if policy
                       changes later)
approval_required     bool - computed from cost_estimate vs. policy
                       thresholds at creation time
approved_by           str, nullable ("user" | "autonomy_policy")
approved_at           datetime, nullable
requested_by          str ("user" | "agent")

status                see §5 below
priority              "low" | "normal" | "high"
retry_of_run_ref      nullable str - set when this run is a retry of a
                       failed run (§31); the failed run is never mutated
retry_count           int, default 0

container_id          str, nullable (Docker container id, for crash
                       reconciliation / cancel)
started_at, completed_at   datetime, nullable
exit_code             int, nullable
failure_classification    str, nullable: "infrastructure" | "code" |
                       "configuration" | "data" | "resource" | "timeout" |
                       "cancelled"
failure_notes          text - the Agent's post-hoc reasoning about cause
                        (§30, §73), NOT auto-generated by the container

environment            JSON {python_version, os, framework_versions,
                       cuda_version, gpu_model, package_versions,
                       git_commit, git_dirty, container_image, image_digest}
                       - captured by OUR code inspecting the image/container,
                       never trusted from container-reported stdout (§21/§22)
logs_artifact_id       FK -> artifacts, SET NULL (type=experiment_log,
                       content = combined stdout+stderr, secrets scrubbed
                       - see experiment-security.md §Credential Policy)
outputs                JSON list of {path, size_bytes, kind} - a manifest
                       of files found under /sandbox/output at completion
                       (§26)
result_id              FK -> experiment_results, SET NULL - set once the
                       Result Collector ingests metrics.json/results.csv
                       through the *existing* Phase 2 pipeline (§9 below)

reproducibility_status  str, nullable: "complete" | "partial" |
                        "insufficient" (§46, computed after completion)

created_at, updated_at
```

`ExperimentResult` gains a nullable `run_id` FK (`SET NULL`) so a result
ingested from a sandboxed run can be traced back to the exact run that
produced it, in addition to its existing `experiment_id`. This is the only
change to an existing Phase 1-4 table's shape (besides the new FK
`ExperimentRun.result_id`, symmetric for convenient joins in both
directions).

## 4. Run groups and aggregation — computed, not stored

Spec §24/§25 wants a parent experiment with multiple seeded runs, with
`mean`/`std`/`min`/`max`. **The parent is the existing `Experiment` row**
(`EXP-010`); its children are `ExperimentRun` rows sharing
`experiment_id` with different `seed` values. Aggregation is a pure
function over the child runs' `result_id -> ExperimentResult.raw_data`,
computed on read (`app/services/run_aggregation.py::aggregate_runs()`),
never persisted — same "computed, not a tenth copy of the data" philosophy
as the Evidence Graph (`docs/phase-4-design.md` §2) and staleness. It only
reports statistics for metrics present in *every* contributing run's
result (spec §25's "never calculate statistics that are unsupported by
the available runs") and always states `n` (the sample count) alongside
any mean/std, never silently treating a partial set as complete (see §17
Statistical Reasoning below).

A parameter sweep (§42, `EXP-SWEEP-001`) is the same shape: one parent
`Experiment` whose `configuration` is a template, with one child
`ExperimentRun` per sweep point (varying `configuration` explicitly per
run, no shared seed requirement). No new table.

## 5. `ExperimentRun.status` state machine

```
draft -> awaiting_approval -> queued -> starting -> running
      -> collecting_results -> completed
                             -> failed
                             -> timeout
running/starting -> cancelled (user- or policy-triggered)
awaiting_approval -> blocked (policy rejects, e.g. over budget)
any terminal state can be followed by a NEW run with retry_of_run_ref set
"needs_review" -- a completed run whose result metrics don't match
                  metrics_expected (spec §44) lands here instead of
                  "completed"
```

Transitions are enforced server-side in
`app/services/experiment_runs.py::transition()` (a small explicit table of
legal `(from, to)` pairs, same defensive style as
`HYPOTHESIS_USER_LOCKED_STATUSES`) — an illegal transition (e.g. approving
an already-`running` run) is rejected with a 409, not silently accepted.

## 6. Code as a versioned Artifact, not a new table

Spec §16 lets the Experiment Agent generate Python/config/env-requirement
text. This is saved via the **existing** `save_artifact` tool
(`type="experiment_code"`, added to `ARTIFACT_TYPES`) — it gets the
existing version-chain-by-`(project_id, type, title)` mechanism
(`docs/phase-4-design.md` §7) for free, so "CODE-014 v1 / v2" (spec §49)
is just an artifact's `version` field, and `ExperimentRun.code_artifact_id`
pins the *exact* version a run used (a real FK to one immutable row, not a
"latest" pointer) — satisfying §49 without inventing a parallel versioning
system.

## 7. Datasets — one small new table, deliberately minimal

Nothing in Phase 1-4 models an "input dataset" (uploaded `Document`s are
papers for retrieval; `ExperimentResult` is *output* data). Spec §19/§20
need a mountable, versioned, project-scoped input. New table `datasets`:

```
id, ref ("DS-001"), project_id, kind ("dataset"|"model"|"checkpoint"),
filename, storage_path, version, parent_dataset_id (SET NULL - same
version-chain shape as Artifact, reused for models/checkpoints too so
this is one table, not three - spec §83's "do not duplicate entities"),
size_bytes, created_at
```

Uploaded via a plain endpoint (`POST /datasets`, multipart, mirrors
`upload_experiment_result`), stored under
`backend/storage/<project_id>/datasets/<ref>-v<version>/`. Re-uploading
under the same `ref` creates a new version (§51) rather than overwriting.
At run time the Execution Service resolves each `dataset_refs` entry to
its **current latest** version's file (unless a run pins an exact
version — `dataset_refs` entries may be `"DS-001"` for latest or
`"DS-001@2"` for pinned) and bind-mounts it **read-only** into
`/sandbox/input/<ref>/`. **Scope cut, stated up front:** no dataset
registry browsing UI beyond a simple list, no external dataset-source
integration (Kaggle/HuggingFace download) — network is disabled by
default anyway (§11), so a Phase 5 experiment can only use data the
researcher has explicitly uploaded to the project.

## 8. Execution policy and budget — one new table, project-scoped

New table `experiment_policies`, one row per project (created lazily,
same 1:1-with-project pattern as `ResearchState`):

```
project_id (PK, FK->projects)
autonomy_level          int, default 0   (§70 - default Level 0, always)
network_enabled_default bool, default False
max_parallel_jobs       int, default 1
max_gpu_hours           float, default 0.0   (0 = GPU forbidden until set)
max_cpu_hours           float, default 20.0
gpu_hours_used          float, default 0.0   (running total, updated only
cpu_hours_used          float, default 0.0    by the Result Collector from
                                               OBSERVED resource usage,
                                               never from the estimate)
autonomous_execution    JSON {enabled: false, max_cpu_minutes: 30,
                         max_gpu_minutes: 5}   (§15)
expensive_thresholds    JSON {gpu: true, cpu_minutes: 5, gpu_minutes: 0}
                         (§13 - "a GPU experiment or one running longer
                         than N CPU-minutes needs approval"; configurable,
                         not hard-coded, with these as the documented
                         conservative defaults)
max_loop_iterations     int, default 3   (§67)
updated_at
```

`GET/PATCH /projects/{id}/execution-policy` — user-only, mirrors
`UserOverride`'s "no agent tool to set this" precedent (§14 of Phase 4):
there is no MCP tool that lets the agent raise its own autonomy level or
budget. **Budget enforcement** happens in exactly one place,
`app/services/experiment_policy.py::check_budget()`, called both when a
run is approved (reject if the *estimate* would clearly exceed remaining
budget) and, authoritatively, when a run completes (reject scheduling any
*new* run once `*_hours_used` has reached the cap — the estimate check is
a courtesy, the observed-usage check is the real enforcement, since
estimates can be wrong).

## 9. Result ingestion reuses Phase 2 validation verbatim

Per spec §29's explicit instruction and `docs/architecture.md`'s own
Phase 5 extension note: `app/execution/result_collector.py` reads
`/sandbox/output/metrics.json` or `/sandbox/output/results.csv` (whichever
exists; `metrics.json` preferred) as raw `bytes` and calls the **existing,
unmodified** `app.services.experiment_results.ingest_result_upload()` —
literally the same function the manual upload endpoint calls — with
`filename="metrics.json"` (or `results.csv`). This means Phase 2's
`result_validation.py` (missing values, duplicates, type/range checks,
declared-metric coverage) runs on sandboxed output with **zero new
validation code**, and the resulting `ExperimentResult` is
indistinguishable in every downstream system (analysis, figures, claims,
evidence graph) from a manually-uploaded one — it only carries the extra
`run_id` FK back to its `ExperimentRun`. If neither expected output file
exists, the run's `outputs` manifest still records whatever *was* written
(logs, checkpoints, predictions/) and `status` becomes `needs_review`
rather than `completed` (spec §44 — missing expected metrics is never
silently treated as zero rows).

**Metric validation** (§44) is a thin wrapper around the same
`validate_parsed_result(expected_metrics=experiment.metrics)` call —
already exists, already does exactly this check.

**Result sanity check** (§45: NaN/Inf/impossible ranges/duplicate
runs/identical-across-methods) extends `result_validation.py` with one
new, narrowly-scoped check function `check_sanity()` that:
- flags NaN/Inf in any numeric column (metric-agnostic, always invalid),
- flags values outside `[0, 1]` **only** for columns whose name matches a
  small known bounded-metric vocabulary (`accuracy`, `precision`,
  `recall`, `f1`, `miou`, `iou`, `auc`, `auroc` — case-insensitive
  substring match, extensible list, documented), never asserting a range
  for a metric name it doesn't recognize (spec §45's explicit "do not
  assume all metrics have the same valid ranges"),
- flags exact-duplicate rows,
- flags a metric column whose value is identical across every row when
  more than one distinct method/series is present (the "suspiciously
  identical" case).
This reuses `result_validation.py`'s existing `ValidationOutcome`
messages list — new messages, same mechanism, not a parallel validator.

## 10. Reproducibility checker

`app/services/reproducibility.py::assess()` — a pure function over one
`ExperimentRun`, checking presence (not correctness) of: `code_artifact_id`
set, `configuration` non-empty, `dataset_refs` non-empty (or explicitly
N/A if the run declares no dataset need), `seed` set (or explicitly N/A),
`environment` populated, `metrics_expected` non-empty and all present in
the ingested result, `logs_artifact_id` set. `complete` = every applicable
field present; `partial` = some; `insufficient` = code or environment
missing (the two that make re-running impossible even in principle).
Stated explicitly in the UI and API as "a provenance assessment, not a
guarantee of exact reproducibility" (spec §46's own wording, kept
verbatim in the response schema's docstring).

## 11. Evidence Graph integration

`app/services/evidence_graph.py` gains one new node type,
`experiment_run` (`RUN-<n>`, stable ref), and reuses existing edge types:

```
experiment      --produces-->        experiment_run     (Experiment.id == ExperimentRun.experiment_id)
experiment_run  --produces-->        experiment_result   (ExperimentRun.result_id)
```

No new edge types needed — `produces` already exists and already carries
the same "structural, not used for staleness" exemption Phase 4 gave the
`experiment --produces--> experiment_result` edge (`docs/phase-4-design.md`
§8's found-live fix): a run completing is *expected* to change downstream
freshness in a meaningful way (new evidence), unlike routine status
churn, so `produces` edges remain excluded from the staleness dependency
table for the same documented reason. Everything downstream of
`experiment_result` (`analysis`, `figure`, `table`, `claim`) already
works unmodified because `ExperimentRun` produces a completely ordinary
`ExperimentResult` row (§9 above) — this is the whole point of reusing
the existing ingestion path rather than inventing a parallel one.

## 12. GPU handling — detected, never faked

`app/execution/docker_runner.py::gpu_available()` checks, once at backend
startup, whether the Docker daemon can actually satisfy
`device_requests=[docker.types.DeviceRequest(count=1, capabilities=[["gpu"]])]`
(a real capability probe: attempt a trivial container run with a GPU
request; on Docker Desktop this requires the NVIDIA Container Toolkit
inside the Docker Desktop Linux VM, which may or may not be present even
though the Windows host has a driver). The result (`True`/`False` and,
when possible, the error string on failure) is cached and exposed via
`GET /projects/{id}/execution-policy` (`gpu_available` field) and
surfaced in the UI verbatim as "GPU unavailable: <reason>" rather than
ever showing a GPU progress bar that isn't backed by a real container
(spec §92). If unavailable, any run requesting `resources_requested.gpu >
0` is rejected at creation time with a clear message, not silently run on
CPU.

## 13. Approval and autonomy — Level 0 is the only behavior at ship time

Spec §70 mandates three levels, defaulting to 0, and explicitly forbids
unrestricted Level 3. This phase implements Level 0 and Level 1 fully;
Level 2 is implemented as "the same auto-execution path as Level 1, gated
additionally by `autonomous_execution.max_cpu_minutes` /
`max_gpu_minutes` and the loop iteration cap" — there isn't a
meaningfully different mechanism for Level 2 versus Level 1 other than
"how many consecutive automatic runs are allowed before the loop must
stop and ask" (`max_loop_iterations` in §8's policy table already governs
that), so both share one code path
(`app/services/experiment_policy.py::requires_approval()`), parameterized
by level rather than three separate branches:

- **Level 0** (default): `requires_approval()` always returns `True`.
  Nothing ever auto-transitions `awaiting_approval -> queued`.
- **Level 1**: a run auto-approves *only* if its `cost_estimate.cost_tier
  == "low"` (per the configurable `expensive_thresholds`, §8) **and**
  `autonomous_execution.enabled` is `True` for the project **and** the
  run's estimated cost fits within
  `autonomous_execution.max_cpu_minutes`/`max_gpu_minutes`.
- **Level 2**: same check as Level 1, plus the run must be part of an
  active, user-started research loop (§14) that hasn't exceeded
  `max_loop_iterations` or its budget.

`request_execution_approval` (the MCP tool, §63) never itself flips
`awaiting_approval -> queued` — it only computes and returns whether
approval is required and why; only a human `POST .../runs/{ref}/approve`
call or the autonomy-policy check inside the worker's own dequeue step can
make that transition. This keeps "the agent proposes, a human or an
explicit, bounded, opt-in policy approves" (spec §100) structurally true
rather than relying on the agent's good behavior.

## 14. The autonomous research loop

New table `research_loop_iterations`:

```
id, project_id, loop_id (uuid, groups one loop's iterations),
iteration_index, hypothesis_ref, proposed_run_ref (nullable until a run
is created), decision (text - the Agent's stated next-step reasoning),
status ("proposed"|"approved"|"executed"|"analyzed"|"stopped"),
stop_reason (nullable - one of spec §68's conditions, set only when the
loop actually stops on this iteration), created_at
```

`ResearchState` gains one small field, `active_research_loop` (JSON:
`{loop_id, status: running|paused|stopped, hypothesis_ref, iteration,
max_iterations}` or `null`) — a live pointer, not a duplicate of the
iteration history (which lives in `research_loop_iterations`), matching
the existing "small denormalized pointer + query the real table" pattern
`ResearchState` already uses for everything else.

`app/services/research_loop.py::run_iteration()` implements the exact
sequence from spec §67: analyze current evidence (via `evidence_graph`) →
identify uncertainty → propose next experiment (agent call, via a new
`/experiment-execution` skill invocation) → estimate cost → check policy
→ approve-or-request → execute-or-wait → (if executed) wait for
completion → analyze (agent call to `result-analysis`, reused unmodified)
→ update evidence (automatic, §11) → decide continue/stop (agent call,
producing one of `continue`/`refine_method`/`run_more_experiments`/
`revisit_hypothesis`/`stop_experiment`/`write_up_result`, §36). Each step
writes one `research_loop_iterations` row. The loop is driven by the
**worker's** asyncio loop, not a separate process — after a run it
started completes, the worker checks whether that run belongs to an
active loop and, if so, invokes the next iteration step instead of idling.
Loop control (`pause`/`resume`/`stop`) is a plain field flip on
`ResearchState.active_research_loop.status`, checked before every
iteration step (§69, §99) — a paused/stopped loop's in-flight run is
**not** killed (that's a separate, explicit cancel action), but no new
iteration starts.

**Hard caps, always enforced regardless of autonomy level**
(spec §99, §68): `max_loop_iterations` (policy, default 3),
remaining budget (§8), and a fixed absolute ceiling of **10** iterations
per loop even if a project's policy is misconfigured with a larger
`max_loop_iterations` — a code-level backstop, not just a configurable
one, so a policy misconfiguration cannot produce a truly unbounded loop.

## 15. Contradictory results and comparative analysis

No new table — this is agent reasoning over data the Evidence Graph and
`run_aggregation.py` (§4) already expose. `app/services/run_aggregation.py`
additionally provides `compare_runs(run_refs)` (spec §47/§75): returns,
per run, its configuration diff against the first run in the list (reused
`difflib`-based diff, same tool Phase 4's artifact-version-compare already
uses — no new diffing logic), dataset ref, seed, metrics, duration,
resource usage — structured data the agent's own judgment then narrates
(scientific-value/uncertainty framing, §104-106) rather than the backend
attempting to auto-detect "contradictory" itself, which would require
domain judgment this app doesn't have. The `research-decision` guidance
(when to recommend stopping, how to reason about information gain) lives
in the skill prompt, not code — consistent with "judgment is the agent,
mechanical checks are code" everywhere else in this app.

## 16. New Skill: `experiment-execution`

One new skill, `backend/.claude/skills/experiment-execution/SKILL.md`,
added to `SKILL_NAMES`. Covers: turning a hypothesis/methodology into an
`ExperimentRun` specification (objective, configuration, resources,
dataset refs, metrics), writing the experiment's Python code as an
`experiment_code` artifact (plain script, no shell/network calls — the
skill explicitly repeats the constraint that this code will be
mechanically scanned and sandboxed, so it must not attempt filesystem
access outside `/sandbox`, subprocess calls, or network I/O), requesting
resource estimation, and — after a run completes — reasoning about the
next experiment (§104-106) and drafting the `experiment_report.md`
artifact (§81, `type="experiment_report"`, one per completed run,
containing Objective/Hypothesis/Configuration/Environment/Resources/
Observed Results/Analysis/Limitations/Hypothesis Assessment/Recommended
Next Step — assembled by the agent from real fields it has tool access to,
never fabricated). `result-analysis` (existing skill) is reused unmodified
for the actual evidence-status judgment after ingestion — this new skill
does not duplicate that reasoning, it hands off to it.

## 17. Statistical reasoning guardrails

`run_aggregation.py::aggregate_runs()` always returns `n` (contributing
run count) alongside `mean`/`std`; when `n < 2`, `std` is omitted (not
computed as 0) and a `note` field states a single run cannot establish
variance. The skill prompt (and `SYSTEM_PROMPT` in `client.py`, extended
with one new rule) explicitly forbids the agent from asserting statistical
significance from descriptive statistics alone, and requires it to state
`n` whenever citing a mean — enforced by instruction, same trust model
already used for "never say proved/disproved," which held up under live
testing in Phases 1-4.

## 18. API additions

All under the existing `/api/projects/{project_id}` prefix. New router
`app/api/execution.py`:

```
POST   /experiments/{experiment_ref}/runs              create a run (draft)
GET    /experiments/{experiment_ref}/runs               list runs for an experiment
GET    /runs/{run_ref}                                   one run, full detail
POST   /runs/{run_ref}/estimate                          (re)compute cost_estimate
POST   /runs/{run_ref}/approve                            user: draft/awaiting_approval -> queued
POST   /runs/{run_ref}/reject                             user: -> blocked
POST   /runs/{run_ref}/cancel                             graceful, then forced
GET    /runs/{run_ref}/logs                               stdout+stderr artifact content
GET    /runs/{run_ref}/artifacts                          outputs manifest
POST   /runs/{run_ref}/retry                              creates a NEW run, retry_of_run_ref set
GET    /runs                                              list all runs for the project (?status=)
GET    /runs/{run_ref}/compare?with=RUN-x,RUN-y           run_aggregation.compare_runs

GET    /datasets
POST   /datasets                                          upload (new version if ref matches)
GET    /datasets/{ref}

GET    /execution-policy
PATCH  /execution-policy                                  user-only

GET    /budget                                            usage vs. limits (the Cost Dashboard's data)
GET    /security-status                                   sandbox/network/resource-limit config +
                                                            recent policy violations (§56)

POST   /research-loop/start                               {hypothesis_ref, max_iterations?}
POST   /research-loop/pause
POST   /research-loop/resume
POST   /research-loop/stop
GET    /research-loop                                     current status + iteration history
```

## 19. Agent tools (new, in `app/agent/tools.py`)

Per spec §63/§102, restricted, structured-JSON-only:

```
create_experiment_run   -> ExperimentRun(status=draft), server-validates
                            hypothesis/experiment/dataset refs exist in
                            THIS project (never trusts an agent-supplied
                            project_id - the tool is built per-project
                            exactly like every other tool, see tools.py's
                            existing build_research_tools(project_id)
                            closure pattern)
estimate_run_resources  -> cost_estimate (deterministic formula, §Cost
                            Estimation below)
request_run_approval    -> {approval_required, reason} - NEVER itself
                            transitions status (§13)
run_experiment           -> transitions draft/awaiting_approval -> queued
                            IF already approved or the run is genuinely
                            auto-approvable under current policy;
                            otherwise returns why it can't and leaves
                            status untouched
get_run_status           -> current status/resources_observed/exit_code
get_run_results          -> ingested metrics + reproducibility_status
cancel_run                -> graceful cancel request
recommend_next_experiment -> pure agent reasoning tool wrapper: fetches
                            evidence subtree + run_aggregation.compare_runs
                            for context, returns nothing itself (this "tool"
                            is really just get_evidence_subtree +
                            run_aggregation exposed together for
                            convenience - the recommendation itself is the
                            agent's text response, not a database write)
```

`host_shell` is never exposed — there is no tool, at any point in this
design, that accepts a shell command string. Every existing
`DISALLOWED_TOOLS` entry (`Bash`, `Read`, `Write`, etc.) remains
disallowed; nothing in Phase 5 adds to `allowed_tools` beyond these new
`mcp__research__*` functions.

**Cost estimation formula** (spec §54, explicitly labeled `estimated`):
`cpu_minutes = resources_requested.cpu * resources_requested.timeout_minutes`
(worst case — assumes full requested time, since we cannot know actual
runtime in advance), `gpu_minutes` analogous when `gpu > 0`. `cost_tier`
= `"high"` if `gpu > 0` and `timeout_minutes > expensive_thresholds
.gpu_minutes`, or `cpu_minutes > expensive_thresholds.cpu_minutes * 6`
(a sustained, large CPU job); `"medium"` if `gpu > 0` or
`cpu_minutes > expensive_thresholds.cpu_minutes`; else `"low"`. This is a
simple, explainable heuristic — never presented as a guaranteed cost,
always alongside the word "estimated" per spec §54.

## 20. Database changes (summary)

New tables: `experiment_runs`, `datasets`, `experiment_policies`,
`research_loop_iterations`. New columns: `ExperimentResult.run_id` (FK,
`SET NULL`); `ResearchState.active_research_loop` (JSON, nullable).
New `ARTIFACT_TYPES` values: `experiment_code`, `experiment_log`,
`experiment_report`. `Base.metadata.create_all` picks these up
automatically on next backend start, same as every prior phase — no
migration tooling needed. No `experiment_jobs` / `experiment_environments`
/ `experiment_resources` / `experiment_outputs` / `experiment_budgets`
tables — folded into `experiment_runs`/`experiment_policies` as JSON
columns or computed values, per §3/§8's consolidation reasoning.

## 21. Frontend additions

New `experiment-workspace.tsx` (spec §59-62): run creation form seeded
from an experiment's plan, resource/estimate display, Approve/Edit/Cancel
actions (awaiting_approval state), a live view while `running` (elapsed
time, latest metrics polled the same way document-processing status is
already polled — no WebSocket infrastructure exists or is added; a
5-second poll of `GET /runs/{ref}` is consistent with the existing
polling pattern noted in `docs/architecture.md`), a result view after
completion, and a run history tree (`EXP-007 > RUN-001/002/003`) — same
component-per-structured-type convention as `hypothesis-board.tsx`/
`figure-board.tsx`. A `budget-dashboard.tsx` renders `GET /budget` (spec
§55) and a `security-status.tsx` panel (developer-facing, spec §56, not
shown to a casual user by default — gated behind a "Security" tab next to
"Integrity") renders `GET /security-status`. `WorkflowPanel` gains a
"Run Experiment" action once an `Experiment` row exists, gated the same
way existing action groups already are (`hasExperiments`).

## 22. Testing strategy

Fast (DB-backed, no Docker, no live agent): `ExperimentRun` state-machine
transition legality, cost-estimation formula, budget check arithmetic,
autonomy-level approval-requirement logic (all four levels' branches),
dataset versioning (re-upload creates v2, doesn't overwrite v1),
reproducibility-status computation, run aggregation math (mean/std/n,
including the `n<2` no-std case), sanity-check detection (NaN/Inf/
out-of-range/duplicate rows) against fixture data, code-policy validator
(each forbidden pattern individually: `subprocess`, `os.system`, raw
`socket`, absolute-path `open()` outside `/sandbox`, `eval`/`exec`).

Docker-backed (skipped automatically if the Docker daemon is unreachable,
mirroring `RUN_AGENT_TESTS`'s opt-in gating but the other direction —
these run by default *when Docker is available* since Docker Desktop is
already a stated prerequisite for this dev machine, but must not hard-fail
CI environments without Docker): the full `draft -> queued -> running ->
completed` path with a trivial `print("hello")`-equivalent script;
timeout enforcement (a `time.sleep(999)` script against a 3-second
timeout); resource-limit rejection (a request exceeding project budget is
rejected before any container starts); network-disabled enforcement (a
script that attempts an HTTP request and must fail/hang, never succeed);
filesystem-isolation (a script attempting to read `/etc/passwd` or write
outside `/sandbox/output` must fail); cross-project isolation (Project A's
run cannot resolve Project B's `dataset_refs`, verified at the
`create_experiment_run` tool/API layer, not just "the container happens to
not have it mounted" — the rejection must happen before a container is
even created).

Agent-gated (`RUN_AGENT_TESTS=1`): the Experiment Agent proposing a run
from a hypothesis, requesting approval, and (after manual approval in the
test) reading back results and recommending a next experiment; a
2-iteration research loop against a project seeded with a hypothesis and
Level 1 autonomy enabled with a trivially small budget, verifying it stops
at the iteration cap.

Integration (`test_phase5_e2e.py`, mirrors `test_phase3_e2e.py`/
`test_phase4_...`): create experiment → run (tiny synthetic script,
deterministic arithmetic, no ML) → approve → execute → collect →
ingest → analyze (reusing existing analysis) → evidence graph shows the
new `experiment_run`/`experiment_result` nodes → claim status can change
based on the new evidence — run against a fresh synthetic project, not a
real one, same isolation rule every prior phase's e2e test already
follows.

ML smoke test (`test_phase5_ml_smoke.py`, opt-in like agent tests — real
wall-clock cost even on CPU): a tiny scikit-learn model (few hundred
samples, no GPU) trained inside the sandbox against an uploaded synthetic
CSV dataset, verifying dataset mount → training → `metrics.json` →
ingestion → figure generation on the ingested result, end to end.

GPU test: only runs if `gpu_available()` (§12) returns `True` on the test
machine; otherwise skipped with an explicit reason string, never faked.

## 23. Known limitations (stated up front)

- Job queue is a single in-process asyncio worker over Postgres rows, not
  a distributed queue — matches the stated MVP scope (spec §7/§8) but
  means the queue does not survive a full machine reboot mid-run without
  the reconciliation pass in §2 marking the interrupted run `failed`
  (never silently "still running" against a container the backend no
  longer knows about).
- Only one container image (Python 3.11-slim + a small fixed scientific
  stack) is provided; there is no per-experiment custom image build or
  arbitrary `pip install` at run time (no network anyway) — an experiment
  needing an unlisted package must have it added to the base image by a
  developer, documented as a Phase 5-and-later extension seam, not a gap
  discovered later.
- GPU support is detection-and-passthrough only, not verified working
  end-to-end on the dev machine at design time (§12) — the UI/API report
  what's actually true rather than assuming Docker Desktop's GPU story
  works.
- Network-enabled experiments (spec §11's escape hatch) get Docker's
  default bridge network with no further per-domain allowlisting in this
  phase — coarse-grained, and gated behind explicit per-run approval
  (never a project-wide always-on setting) — a real allowlist proxy is a
  documented future extension, not attempted now.
- Free-text "why did these three experiments disagree" root-causing is
  agent reasoning over structured comparison data (§15), not a
  deterministic contradiction-detector — same scope-cut reasoning Phase 4
  already applied to free-text consistency checking
  (`docs/phase-4-design.md` §10).
- Dataset management is upload-only, single-file-or-archive, versioned by
  full re-upload — no diffing, no external dataset sources, no partial
  updates.

## 24. Future integration points (documented, not built)

Slurm/Kubernetes/cloud GPU (AWS/GCP/Azure) backends would each implement
the same `app/execution/docker_runner.py` interface (`start(spec) ->
handle`, `poll(handle) -> status`, `cancel(handle)`, `collect(handle) ->
outputs`) as an alternative runner selected by config, without touching
`ExperimentRun`'s schema or the worker's scheduling logic — the interface
is deliberately narrow for this reason. Weights & Biases/MLflow would
consume the same `resources_observed`/`environment`/metrics data this
phase already computes and stores, as an additional sink from the Result
Collector, not a replacement for it. GitHub Actions / CI integration and
distributed multi-node training are out of scope and not stubbed.
