import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Artifact,
    ChatMessage,
    Citation,
    Claim,
    Document,
    Experiment,
    Figure,
    Hypothesis,
    PaperSection,
    Project,
    ResearchState,
    ResultAnalysis,
    Review,
    RevisionTask,
    Table,
)


def ensure_stable_ids(items: list, prefix: str) -> list:
    """Assign a stable `id` (e.g. "GAP-1", "IDEA-2") to any item missing one,
    numbered after the highest existing id with this prefix. Used so agent
    output that skips/duplicates ids doesn't break downstream references
    (hypotheses cite `based_on: ["GAP-1"]`) — ids are assigned server-side,
    not trusted from LLM output.
    """
    next_n = 1
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].startswith(f"{prefix}-"):
            try:
                next_n = max(next_n, int(item["id"].removeprefix(f"{prefix}-")) + 1)
            except ValueError:
                continue
    result = []
    for item in items:
        if not isinstance(item, dict):
            result.append(item)
            continue
        if not item.get("id"):
            item = {**item, "id": f"{prefix}-{next_n}"}
            next_n += 1
        result.append(item)
    return result


async def get_or_create_research_state(db: AsyncSession, project_id: uuid.UUID) -> ResearchState:
    state = await db.get(ResearchState, project_id)
    if state is None:
        project = await db.get(Project, project_id)
        state = ResearchState(
            project_id=project_id,
            research_topic=project.research_topic if project else "",
        )
        db.add(state)
        await db.commit()
        await db.refresh(state)
    return state


async def build_context_brief(db: AsyncSession, project_id: uuid.UUID) -> str:
    """A compact, always-current snapshot of project state for the agent.

    Gives the agent everything required by the research-state contract:
    current stage, known info, available documents, existing artifacts,
    outstanding questions — without it having to re-derive this via tools.
    """
    project = await db.get(Project, project_id)
    state = await get_or_create_research_state(db, project_id)

    docs_result = await db.execute(Document.__table__.select().where(Document.project_id == project_id))
    documents = docs_result.fetchall()

    artifacts_result = await db.execute(
        Artifact.__table__.select().where(Artifact.project_id == project_id).order_by(Artifact.created_at)
    )
    artifacts = artifacts_result.fetchall()

    doc_lines = (
        "\n".join(f"- [{d.processing_status}] {d.filename} (id={d.id})" for d in documents) or "(none uploaded yet)"
    )
    artifact_lines = (
        "\n".join(f"- {a.type}: \"{a.title}\" (id={a.id}, created={a.created_at.date()})" for a in artifacts)
        or "(none yet)"
    )
    gaps_lines = (
        "\n".join(
            f"- [{g.get('id', '?')}] {g.get('title', g) if isinstance(g, dict) else g}" for g in state.research_gaps
        )
        or "(none yet)"
    )
    ideas_lines = (
        "\n".join(
            f"- [{i.get('id', '?')}] {i.get('idea', i) if isinstance(i, dict) else i}" for i in state.research_ideas
        )
        or "(none yet)"
    )
    questions_lines = "\n".join(f"- {q}" for q in state.open_questions) or "(none)"
    selected_idea_line = (
        f"[{state.selected_idea.get('source_idea_id', '?')}] {state.selected_idea.get('idea', state.selected_idea)}"
        f" (selected_by={state.selected_idea.get('selected_by', '?')}, at={state.selected_idea.get('selected_at', '?')})"
        if state.selected_idea
        else "(none selected yet)"
    )

    hyp_result = await db.execute(
        select(Hypothesis).where(Hypothesis.project_id == project_id).order_by(Hypothesis.created_at)
    )
    hypotheses = hyp_result.scalars().all()
    hypothesis_lines = (
        "\n".join(f"- {h.ref} [{h.status}]: {h.statement}" for h in hypotheses) or "(none yet)"
    )

    exp_result = await db.execute(
        select(Experiment).where(Experiment.project_id == project_id).order_by(Experiment.created_at)
    )
    experiments = exp_result.scalars().all()
    experiment_lines = (
        "\n".join(
            f"- {e.ref} [{e.status}] ({e.type}) for {', '.join(e.hypothesis_refs) or 'no hypothesis'}: {e.title}"
            for e in experiments
        )
        or "(none yet)"
    )

    analysis_result = await db.execute(
        select(ResultAnalysis).where(ResultAnalysis.project_id == project_id).order_by(ResultAnalysis.created_at.desc())
    )
    analyses = analysis_result.scalars().all()
    analysis_lines = (
        "\n".join(
            f"- analysis {a.id} over {', '.join(a.experiment_refs)}: "
            f"{len(a.hypothesis_assessments)} hypothesis assessment(s)"
            for a in analyses
        )
        or "(none yet)"
    )

    fig_result = await db.execute(
        select(Figure).where(Figure.project_id == project_id).order_by(Figure.created_at)
    )
    figures = fig_result.scalars().all()
    figure_lines = (
        "\n".join(f"- {f.ref} [{f.status}] ({f.visualization_type}) from {f.source_experiment_ref}: {f.title}" for f in figures)
        or "(none yet)"
    )

    tab_result = await db.execute(select(Table).where(Table.project_id == project_id).order_by(Table.created_at))
    tables = tab_result.scalars().all()
    table_lines = "\n".join(f"- {t.ref} ({t.table_type}): {t.title}" for t in tables) or "(none yet)"

    section_result = await db.execute(
        select(PaperSection).where(PaperSection.project_id == project_id).order_by(PaperSection.order_index)
    )
    sections = section_result.scalars().all()
    section_lines = (
        "\n".join(f"- {s.section_key} [{s.status}]: {s.title}" for s in sections) or "(no outline yet)"
    )

    claim_result = await db.execute(select(Claim).where(Claim.project_id == project_id).order_by(Claim.created_at))
    claims = claim_result.scalars().all()
    claim_lines = (
        "\n".join(
            f"- {c.ref} [{c.status}]{' [OVERSTATED]' if c.overstated else ''} "
            f"(provenance={c.provenance_quality}, {c.claim_type}): {c.text}"
            for c in claims
        )
        or "(none yet)"
    )

    review_result = await db.execute(
        select(Review).where(Review.project_id == project_id).order_by(Review.created_at.desc())
    )
    reviews = review_result.scalars().all()
    review_lines = (
        "\n".join(f"- {r.ref} ({r.reviewer_mode})" for r in reviews) or "(none yet)"
    )

    task_result = await db.execute(
        select(RevisionTask).where(RevisionTask.project_id == project_id).order_by(RevisionTask.created_at)
    )
    tasks = task_result.scalars().all()
    task_lines = (
        "\n".join(f"- {t.ref} [{t.status}] -> {t.routed_to}: {t.recommended_action}" for t in tasks) or "(none yet)"
    )

    cit_result = await db.execute(select(Citation).where(Citation.project_id == project_id))
    citations = cit_result.scalars().all()
    verified_citations = sum(1 for c in citations if c.verification_status == "verified")
    citation_summary = (
        f"{len(citations)} citation(s), {verified_citations} verified" if citations else "(none yet)"
    )

    return f"""## Project Research State

Project: {project.name if project else project_id}
Research topic: {project.research_topic if project else "(unset)"}
Target venue: {project.target_venue if project and project.target_venue else "(unset)"}
Current stage: {state.current_stage}

Research context so far:
{state.research_context or "(not yet established)"}

Research problem:
{state.research_problem or "(not yet established)"}

### Documents
{doc_lines}

### Existing artifacts
{artifact_lines}

### Research gaps identified so far
{gaps_lines}

### Research ideas generated so far
{ideas_lines}

### Selected idea
{selected_idea_line}

### Hypotheses
{hypothesis_lines}

### Experiments
{experiment_lines}

### Result analyses
{analysis_lines}

### Figures
{figure_lines}

### Tables
{table_lines}

### Paper outline / sections
{section_lines}

### Claims
{claim_lines}

### Reviews
{review_lines}

### Revision tasks
{task_lines}

### Citations
{citation_summary}

### Open questions
{questions_lines}
"""


async def get_recent_chat_history(db: AsyncSession, project_id: uuid.UUID, limit: int = 12) -> str:
    """Recent chat turns, formatted for inclusion in a fresh agent prompt.

    Each agent call runs as a standalone SDK session (see app/agent/client.py),
    so this is what gives multi-turn chat its continuity instead of SDK-level
    session resume.
    """
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.project_id == project_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(limit)
    )
    messages = list(reversed((await db.execute(stmt)).scalars().all()))
    if not messages:
        return ""
    lines = [f"{'Researcher' if m.role == 'user' else 'You'}: {m.content}" for m in messages]
    return "## Recent conversation\n" + "\n".join(lines)
