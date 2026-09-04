"""The Execution Plane (docs/phase-5-design.md §1): the only part of the
backend allowed to talk to the Docker daemon. Nothing in app/agent or
app/api imports docker directly - they only read/write ExperimentRun rows.
"""
