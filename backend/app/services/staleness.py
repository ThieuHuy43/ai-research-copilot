"""Staleness detection (spec §17): generalizes the exact mechanism Phase 3
already used for Figure.status="needs_update" (compare an upstream
timestamp to a downstream one) across the whole evidence graph instead of
just Figure->ExperimentResult.

Never regenerates anything automatically - only flags. What to do about a
stale artifact (accept, regenerate, create a revision task) is a human or
an explicit follow-up action, same as Phase 3's review->revision-task flow.
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.evidence_graph import EvidenceGraph, build_evidence_graph

# For each edge type, which side is upstream (the thing the other side
# depends on) - see docs/phase-4-design.md §8. Edge types not listed here
# aren't freshness dependencies and are ignored:
# - "flags" doesn't represent a content dependency.
# - "produces" (experiment->result) is deliberately excluded: an
#   experiment's status routinely advances (planned -> results_uploaded ->
#   analyzed) *because* a result was uploaded/analyzed, so treating that as
#   "upstream changed after the result was created" would flag nearly
#   every result stale as an artifact of normal workflow progression, not
#   a real signal that the result needs attention. Found live while
#   testing against a real project - see docs/phase-4-design.md §8.
_UPSTREAM_SIDE = {
    "derived_from": "target",
    "tests": "target",
    "visualized_by": "source",
    "supports": "source",
    "mentioned_in": "source",  # claim --mentioned_in--> section: section depends on the claim, not vice versa
    "depends_on": "target",
    "updates": "source",
    "cites": "target",
}


@dataclass
class StaleEntry:
    ref: str
    type: str
    status: str
    stale_because: list[str] = field(default_factory=list)


async def compute_staleness(db: AsyncSession, project_id: uuid.UUID) -> list[StaleEntry]:
    graph = await build_evidence_graph(db, project_id)
    return compute_staleness_from_graph(graph)


def compute_staleness_from_graph(graph: EvidenceGraph) -> list[StaleEntry]:
    node_by_id = {n.id: n for n in graph.nodes}
    upstream_of: dict[str, set[str]] = {}

    for edge in graph.edges:
        upstream_side = _UPSTREAM_SIDE.get(edge.type)
        if upstream_side is None:
            continue
        if upstream_side == "target":
            downstream, upstream = edge.source, edge.target
        else:
            downstream, upstream = edge.target, edge.source
        upstream_of.setdefault(downstream, set()).add(upstream)

    stale: list[StaleEntry] = []
    for downstream_id, upstream_ids in upstream_of.items():
        downstream_node = node_by_id.get(downstream_id)
        if downstream_node is None or downstream_node.timestamp is None:
            continue
        reasons = []
        for upstream_id in upstream_ids:
            upstream_node = node_by_id.get(upstream_id)
            if upstream_node is None or upstream_node.timestamp is None:
                continue
            if upstream_node.timestamp > downstream_node.timestamp:
                reasons.append(f"{upstream_node.type} {upstream_id} changed more recently")
        if reasons:
            stale.append(StaleEntry(ref=downstream_id, type=downstream_node.type, status="stale", stale_because=reasons))

    return stale


__all__ = ["StaleEntry", "compute_staleness", "compute_staleness_from_graph"]
