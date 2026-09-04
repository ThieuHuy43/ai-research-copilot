import uuid

from app.services.claims import save_claims
from app.services.paper import (
    assemble_paper_draft,
    get_section_history,
    list_paper_sections,
    save_paper_outline,
    save_paper_section,
)


async def test_save_paper_outline_seeds_default_sections(db_session, project):
    pid = uuid.UUID(project["id"])
    artifact, warnings = await save_paper_outline(db_session, pid, {"markdown": "# Outline"})
    assert artifact.type == "paper_outline"
    assert warnings == []

    sections = await list_paper_sections(db_session, pid)
    assert [s.section_key for s in sections] == [
        "title", "abstract", "introduction", "related_work", "methodology",
        "experimental_setup", "results", "discussion", "limitations", "conclusion",
    ]
    assert all(s.status == "not_started" for s in sections)


async def test_save_paper_section_creates_versions_without_destroying_previous(db_session, project):
    pid = uuid.UUID(project["id"])
    await save_paper_outline(db_session, pid, {})

    artifact1, section1 = await save_paper_section(db_session, pid, "introduction", "First draft.")
    assert section1.status == "drafted"

    artifact2, section2 = await save_paper_section(db_session, pid, "introduction", "Revised draft.")
    assert section2.status == "revised"
    assert section2.latest_artifact_id == artifact2.id
    assert artifact2.id != artifact1.id

    history = await get_section_history(db_session, pid, "introduction")
    assert len(history) == 2
    contents = {a.content for a in history}
    assert contents == {"First draft.", "Revised draft."}


async def test_assemble_paper_draft_concatenates_sections_in_order(db_session, project):
    pid = uuid.UUID(project["id"])
    await save_paper_outline(db_session, pid, {})
    await save_paper_section(db_session, pid, "title", "My Great Paper")
    await save_paper_section(db_session, pid, "abstract", "This paper does X.")
    await save_paper_section(db_session, pid, "introduction", "We study X because Y.")

    draft, warnings = await assemble_paper_draft(db_session, pid)
    assert draft.type == "paper_draft"
    assert "My Great Paper" in draft.content
    assert "This paper does X." in draft.content
    assert "We study X because Y." in draft.content
    assert draft.content.index("My Great Paper") < draft.content.index("This paper does X.")
    assert draft.content.index("This paper does X.") < draft.content.index("We study X because Y.")
    # 7 of 10 default sections have no content yet.
    assert len(warnings) == 7


async def test_assemble_paper_draft_empty_when_no_sections(db_session, project):
    pid = uuid.UUID(project["id"])
    draft, warnings = await assemble_paper_draft(db_session, pid)
    assert draft.content == ""
    assert "No sections have content" in warnings[0]


async def test_save_claims_downgrades_unsupported_status_with_no_evidence(db_session, project):
    pid = uuid.UUID(project["id"])
    claims, warnings = await save_claims(
        db_session, pid, "results",
        [{"text": "Our method is significantly better.", "claim_type": "experimental_claim", "status": "supported", "evidence": []}],
    )
    assert claims[0].status == "needs_evidence"
    assert len(warnings) == 1
    assert "downgraded" in warnings[0]


async def test_save_claims_keeps_supported_status_with_real_evidence(db_session, project):
    pid = uuid.UUID(project["id"])
    claims, warnings = await save_claims(
        db_session, pid, "results",
        [{
            "text": "Our method achieves higher mIoU on Dataset A.",
            "claim_type": "experimental_claim",
            "status": "supported",
            "evidence": [{"type": "experiment", "ref": "EXP-001"}],
        }],
    )
    assert claims[0].status == "supported"
    assert warnings == []
    assert claims[0].ref == "C001"


async def test_save_claims_update_by_ref(db_session, project):
    pid = uuid.UUID(project["id"])
    claims, _ = await save_claims(
        db_session, pid, "results",
        [{"text": "Draft claim.", "claim_type": "method_claim", "status": "needs_evidence", "evidence": []}],
    )
    ref = claims[0].ref
    updated, _ = await save_claims(
        db_session, pid, "results",
        [{"ref": ref, "text": "Refined claim.", "claim_type": "method_claim", "status": "needs_evidence", "evidence": []}],
    )
    assert updated[0].id == claims[0].id
    assert updated[0].text == "Refined claim."
