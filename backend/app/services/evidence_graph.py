"""The Evidence Graph - computed on every call from the nine tables that
already carry the real relationships, never a separately-stored/agent-
populated graph. See docs/phase-4-design.md §2 for why: a derived graph
cannot disagree with the data it's derived from, and needs no sync step.

Each node carries a `timestamp` (its most relevant updated_at/created_at) -
used by staleness.py to detect "an upstream node changed after this one was
made" without a second pass over the source tables.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Artifact,
    Citation,
    Claim,
    Document,
    Experiment,
    ExperimentResult,
    Figure,
    Hypothesis,
    PaperSection,
    ResearchState,
    ResultAnalysis,
    ReviewIssue,
    RevisionTask,
    Table,
)


@dataclass
class EvidenceNode:
    id: str
    type: str
    title: str
    status: str | None = None
    timestamp: datetime | None = None


@dataclass
class EvidenceEdge:
    source: str
    target: str
    type: str


@dataclass
class EvidenceGraph:
    nodes: list[EvidenceNode] = field(default_factory=list)
    edges: list[EvidenceEdge] = field(default_factory=list)


def _short(id_: uuid.UUID) -> str:
    return str(id_)[:8]


def resolve_ref_node_id(ref: str) -> str | None:
    """Best-effort: given a free-form ref (as found in Claim.evidence,
    ReviewIssue.affected_ref, etc.), return the evidence-graph node id it
    points at, or None if the shape isn't recognized. No fabrication risk:
    an unrecognized ref simply produces no edge, not a guessed one."""
    if not ref:
        return None
    if ref.startswith("section:"):
        return f"SECTION-{ref.removeprefix('section:')}"
    if ref.startswith(("FIG-", "TAB-", "EXP-", "H", "C", "GAP-", "IDEA-", "REV-", "TASK-", "CIT-")):
        return ref
    return None


async def build_evidence_graph(db: AsyncSession, project_id: uuid.UUID) -> EvidenceGraph:
    nodes: list[EvidenceNode] = []
    edges: list[EvidenceEdge] = []

    state = await db.get(ResearchState, project_id)

    if state and state.research_problem:
        nodes.append(EvidenceNode("PROBLEM", "research_problem", state.research_problem[:120], timestamp=state.updated_at))

    gap_ids = set()
    idea_ids = set()
    if state:
        for gap in state.research_gaps or []:
            if isinstance(gap, dict) and gap.get("id"):
                nodes.append(EvidenceNode(gap["id"], "research_gap", str(gap.get("title", gap["id"]))[:120], timestamp=state.updated_at))
                gap_ids.add(gap["id"])
        for idea in state.research_ideas or []:
            if isinstance(idea, dict) and idea.get("id"):
                nodes.append(EvidenceNode(idea["id"], "research_idea", str(idea.get("idea", idea["id"]))[:120], timestamp=state.updated_at))
                idea_ids.add(idea["id"])
                gap_ref = idea.get("research_gap")
                if gap_ref and gap_ref in gap_ids:
                    edges.append(EvidenceEdge(idea["id"], gap_ref, "derived_from"))

    hyp_result = await db.execute(select(Hypothesis).where(Hypothesis.project_id == project_id))
    hypotheses = hyp_result.scalars().all()
    for h in hypotheses:
        nodes.append(EvidenceNode(h.ref, "hypothesis", h.statement[:120], status=h.status, timestamp=h.updated_at))
        for based_on in (h.source or {}).get("based_on", []) if isinstance(h.source, dict) else []:
            if based_on in gap_ids or based_on in idea_ids:
                edges.append(EvidenceEdge(h.ref, based_on, "derived_from"))

    methodology_stmt = (
        select(Artifact)
        .where(Artifact.project_id == project_id, Artifact.type == "methodology")
        .order_by(Artifact.version.desc())
        .limit(1)
    )
    methodology = (await db.execute(methodology_stmt)).scalar_one_or_none()
    if methodology:
        nodes.append(
            EvidenceNode(f"ARTIFACT-{_short(methodology.id)}", "method", methodology.title[:120], timestamp=methodology.updated_at)
        )

    exp_result = await db.execute(select(Experiment).where(Experiment.project_id == project_id))
    experiments = exp_result.scalars().all()
    exp_by_id: dict[uuid.UUID, Experiment] = {}
    for e in experiments:
        nodes.append(EvidenceNode(e.ref, "experiment", e.title[:120], status=e.status, timestamp=e.updated_at))
        exp_by_id[e.id] = e
        for href in e.hypothesis_refs or []:
            edges.append(EvidenceEdge(e.ref, href, "tests"))

    result_result = await db.execute(select(ExperimentResult).where(ExperimentResult.project_id == project_id))
    results = result_result.scalars().all()
    result_node_by_id: dict[str, str] = {}
    for r in results:
        rid = f"RESULT-{_short(r.id)}"
        result_node_by_id[str(r.id)] = rid
        nodes.append(EvidenceNode(rid, "experiment_result", r.filename[:120], status=r.validation_status, timestamp=r.created_at))
        exp = exp_by_id.get(r.experiment_id)
        if exp:
            edges.append(EvidenceEdge(exp.ref, rid, "produces"))

    analysis_result = await db.execute(select(ResultAnalysis).where(ResultAnalysis.project_id == project_id))
    analyses = analysis_result.scalars().all()
    exp_ref_to_experiment = {e.ref: e for e in experiments}
    for a in analyses:
        aid = f"ANALYSIS-{_short(a.id)}"
        nodes.append(EvidenceNode(aid, "analysis", f"Analysis over {', '.join(a.experiment_refs)}"[:120], timestamp=a.created_at))
        for exp_ref in a.experiment_refs or []:
            exp = exp_ref_to_experiment.get(exp_ref)
            if exp is None:
                continue
            for r in results:
                if r.experiment_id == exp.id:
                    edges.append(EvidenceEdge(aid, result_node_by_id[str(r.id)], "derived_from"))
        for assessment in a.hypothesis_assessments or []:
            href = assessment.get("hypothesis_ref") if isinstance(assessment, dict) else None
            if href:
                edges.append(EvidenceEdge(aid, href, "updates"))

    fig_result = await db.execute(select(Figure).where(Figure.project_id == project_id))
    figures = fig_result.scalars().all()
    for fig in figures:
        nodes.append(EvidenceNode(fig.ref, "figure", fig.title[:120], status=fig.status, timestamp=fig.updated_at))
        if fig.source_result_id and str(fig.source_result_id) in result_node_by_id:
            edges.append(EvidenceEdge(result_node_by_id[str(fig.source_result_id)], fig.ref, "visualized_by"))
        elif fig.source_experiment_ref:
            edges.append(EvidenceEdge(fig.ref, fig.source_experiment_ref, "derived_from"))

    tab_result = await db.execute(select(Table).where(Table.project_id == project_id))
    tables = tab_result.scalars().all()
    for tab in tables:
        nodes.append(EvidenceNode(tab.ref, "table", tab.title[:120], timestamp=tab.updated_at))
        for exp_ref in tab.source_experiment_refs or []:
            edges.append(EvidenceEdge(tab.ref, exp_ref, "derived_from"))

    doc_result = await db.execute(select(Document).where(Document.project_id == project_id))
    documents = doc_result.scalars().all()
    doc_node_by_id: dict[str, str] = {}
    for d in documents:
        did = f"DOC-{_short(d.id)}"
        doc_node_by_id[str(d.id)] = did
        nodes.append(EvidenceNode(did, "document", d.filename[:120], status=d.processing_status, timestamp=d.updated_at))

    cit_result = await db.execute(select(Citation).where(Citation.project_id == project_id))
    citations = cit_result.scalars().all()
    for c in citations:
        nodes.append(EvidenceNode(c.ref, "citation", (c.paper or c.ref)[:120], status=c.verification_status, timestamp=c.updated_at))
        if c.source_document_id and str(c.source_document_id) in doc_node_by_id:
            edges.append(EvidenceEdge(c.ref, doc_node_by_id[str(c.source_document_id)], "cites"))

    claim_result = await db.execute(select(Claim).where(Claim.project_id == project_id))
    claims = claim_result.scalars().all()
    known_experiment_refs = {e.ref for e in experiments}
    known_hypothesis_refs = {h.ref for h in hypotheses}
    known_figure_refs = {f.ref for f in figures}
    known_table_refs = {t.ref for t in tables}
    known_citation_refs = {c.ref for c in citations}
    for c in claims:
        nodes.append(EvidenceNode(c.ref, "claim", c.text[:120], status=c.status, timestamp=c.updated_at))
        if c.paper_section_key:
            edges.append(EvidenceEdge(c.ref, f"SECTION-{c.paper_section_key}", "mentioned_in"))
        for item in c.evidence or []:
            if not isinstance(item, dict):
                continue
            ref = item.get("ref", "")
            if (
                ref in known_experiment_refs
                or ref in known_hypothesis_refs
                or ref in known_figure_refs
                or ref in known_table_refs
                or ref in known_citation_refs
                or ref in result_node_by_id.values()
            ):
                edges.append(EvidenceEdge(ref, c.ref, "supports"))

    section_result = await db.execute(select(PaperSection).where(PaperSection.project_id == project_id))
    sections = section_result.scalars().all()
    for s in sections:
        sid = f"SECTION-{s.section_key}"
        section_timestamp = s.updated_at
        if s.latest_artifact_id:
            latest_artifact = await db.get(Artifact, s.latest_artifact_id)
            if latest_artifact:
                section_timestamp = latest_artifact.updated_at
        nodes.append(EvidenceNode(sid, "paper_section", s.title[:120], status=s.status, timestamp=section_timestamp))
        for ref in [*(s.figure_refs or []), *(s.table_refs or [])]:
            edges.append(EvidenceEdge(sid, ref, "depends_on"))

    issue_result = await db.execute(select(ReviewIssue).where(ReviewIssue.project_id == project_id))
    issues = issue_result.scalars().all()
    known_ids = {n.id for n in nodes}
    for issue in issues:
        nodes.append(EvidenceNode(issue.ref, "review_issue", issue.description[:120], status=issue.status, timestamp=issue.updated_at))
        target = resolve_ref_node_id(issue.affected_ref)
        if target and target in known_ids:
            edges.append(EvidenceEdge(issue.ref, target, "flags"))

    task_result = await db.execute(select(RevisionTask).where(RevisionTask.project_id == project_id))
    tasks = task_result.scalars().all()
    for task in tasks:
        nodes.append(EvidenceNode(task.ref, "revision_task", task.recommended_action[:120], status=task.status, timestamp=task.updated_at))
        if task.review_issue_ref:
            edges.append(EvidenceEdge(task.ref, task.review_issue_ref, "derived_from"))

    return EvidenceGraph(nodes=nodes, edges=edges)


async def get_node_subtree(db: AsyncSession, project_id: uuid.UUID, node_id: str, *, hops: int = 2) -> EvidenceGraph:
    """Targeted retrieval (spec §74/§75): walk outward `hops` steps from one
    node instead of ever materializing/returning the whole graph."""
    graph = await build_evidence_graph(db, project_id)
    frontier = {node_id}
    visited: set[str] = set()
    for _ in range(hops):
        next_frontier = set()
        for edge in graph.edges:
            if edge.source in frontier and edge.target not in visited:
                next_frontier.add(edge.target)
            if edge.target in frontier and edge.source not in visited:
                next_frontier.add(edge.source)
        visited |= frontier
        frontier = next_frontier - visited
        if not frontier:
            break
    visited |= frontier
    sub_nodes = [n for n in graph.nodes if n.id in visited]
    sub_edges = [e for e in graph.edges if e.source in visited and e.target in visited]
    return EvidenceGraph(nodes=sub_nodes, edges=sub_edges)


__all__ = ["EvidenceNode", "EvidenceEdge", "EvidenceGraph", "build_evidence_graph", "get_node_subtree", "resolve_ref_node_id"]
