import uuid

from app.services.evidence_graph import build_evidence_graph, get_node_subtree
from app.services.experiments import upsert_experiment
from app.services.hypotheses import upsert_hypothesis
from app.services.paper import save_paper_section
from app.services.staleness import compute_staleness


async def test_evidence_graph_derives_hypothesis_experiment_edge(db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "A claim"})
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison", "hypothesis_refs": [hyp.ref]})

    graph = await build_evidence_graph(db_session, pid)
    node_ids = {n.id for n in graph.nodes}
    assert hyp.ref in node_ids
    assert exp.ref in node_ids
    assert any(e.source == exp.ref and e.target == hyp.ref and e.type == "tests" for e in graph.edges)


async def test_evidence_graph_derives_claim_evidence_and_section_edges(db_session, project):
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})

    from app.services.claims import save_claims

    claims, _ = await save_claims(
        db_session, pid, "results",
        [{"text": "Our method wins.", "claim_type": "experimental_claim", "status": "supported", "evidence": [{"type": "experiment", "ref": exp.ref}]}],
    )
    claim_ref = claims[0].ref

    graph = await build_evidence_graph(db_session, pid)
    assert any(e.source == exp.ref and e.target == claim_ref and e.type == "supports" for e in graph.edges)
    assert any(e.source == claim_ref and e.target == "SECTION-results" and e.type == "mentioned_in" for e in graph.edges)


async def test_get_node_subtree_bounded_to_hops(db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "A claim"})
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison", "hypothesis_refs": [hyp.ref]})
    # An unrelated hypothesis should not appear in EXP's 1-hop subtree.
    other_hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "Unrelated claim"})

    subtree = await get_node_subtree(db_session, pid, exp.ref, hops=1)
    node_ids = {n.id for n in subtree.nodes}
    assert exp.ref in node_ids
    assert hyp.ref in node_ids
    assert other_hyp.ref not in node_ids


async def test_staleness_flags_experiment_after_hypothesis_edited(db_session, project):
    pid = uuid.UUID(project["id"])
    hyp, _ = await upsert_hypothesis(db_session, pid, {"statement": "Original"})
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison", "hypothesis_refs": [hyp.ref]})

    # No edits yet - nothing stale.
    entries = await compute_staleness(db_session, pid)
    assert not any(e.ref == exp.ref for e in entries)

    # Edit the hypothesis after the experiment was created.
    hyp.statement = "Revised statement"
    await db_session.commit()

    entries = await compute_staleness(db_session, pid)
    stale_refs = {e.ref for e in entries}
    assert exp.ref in stale_refs


async def test_staleness_not_flagged_by_routine_experiment_status_advance(db_session, project):
    """Regression: Experiment.status routinely advances (planned ->
    results_uploaded -> analyzed) as a direct consequence of its own
    result being uploaded/analyzed - that must not flag the result as
    stale (found live against a real project; see docs/phase-4-design.md §8)."""
    pid = uuid.UUID(project["id"])
    exp, _ = await upsert_experiment(db_session, pid, {"title": "Main comparison"})

    from app.database import async_session_factory
    from app.services.experiment_results import ingest_result_upload

    async with async_session_factory() as fresh_db:
        fresh_exp = await fresh_db.get(type(exp), exp.id)
        result = await ingest_result_upload(fresh_db, pid, fresh_exp, "r.csv", b"method,mIoU\nA,1.0\n")

    # Simulate the routine status advance that happens after analysis.
    exp.status = "analyzed"
    await db_session.commit()

    entries = await compute_staleness(db_session, pid)
    stale_refs = {e.ref for e in entries}
    assert f"RESULT-{str(result.id)[:8]}" not in stale_refs


async def test_staleness_flags_section_after_claim_added(db_session, project):
    pid = uuid.UUID(project["id"])
    await save_paper_section(db_session, pid, "results", "Initial text.")

    from app.services.claims import save_claims

    await save_claims(
        db_session, pid, "results",
        [{"text": "A late claim.", "claim_type": "method_claim", "status": "needs_evidence", "evidence": []}],
    )

    entries = await compute_staleness(db_session, pid)
    stale_refs = {e.ref for e in entries}
    assert "SECTION-results" in stale_refs
