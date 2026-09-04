# Fixed sandbox execution image (docs/phase-5-design.md §21,
# docs/experiment-security.md §5). ONE image, backend-controlled - no
# per-experiment custom image build and no `pip install` at run time
# (there is no network at run time anyway). Adding a package requires a
# developer to rebuild this image; documented as a Known Limitation in
# docs/phase-5-design.md §23, not a gap discovered later.
FROM python:3.11-slim

# A small, fixed scientific stack - enough for the CPU ML smoke test
# (spec §91) without pulling in a heavyweight/GPU-only framework by
# default.
RUN pip install --no-cache-dir \
        numpy==2.1.3 \
        pandas==2.2.3 \
        scikit-learn==1.5.2 \
    && pip freeze > /opt/requirements.lock.txt

# Non-root user (docs/experiment-security.md §5). No home-directory
# secrets, no sudo, nothing else installed.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin sandbox
RUN mkdir -p /sandbox/input /sandbox/code /sandbox/output \
    && chown -R sandbox:sandbox /sandbox

USER sandbox
WORKDIR /sandbox

# No ENTRYPOINT/CMD: the Execution Service always supplies the exact
# command (`python /sandbox/code/experiment.py`) per run.
