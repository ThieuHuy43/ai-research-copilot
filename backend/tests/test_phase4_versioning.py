import uuid

from app.models import Artifact
from app.services.artifact_versions import (
    compare_versions,
    find_latest_of_same_type,
    get_version_history,
    link_new_version,
    restore_version,
)


async def test_link_new_version_first_artifact_stays_v1(db_session, project):
    pid = uuid.UUID(project["id"])
    artifact = Artifact(project_id=pid, type="methodology", title="Methodology", content="v1 content")
    await link_new_version(db_session, artifact)
    assert artifact.version == 1
    assert artifact.parent_artifact_id is None


async def test_link_new_version_chains_onto_previous(db_session, project):
    pid = uuid.UUID(project["id"])
    first = Artifact(project_id=pid, type="methodology", title="Methodology", content="v1")
    await link_new_version(db_session, first)
    db_session.add(first)
    await db_session.commit()

    second = Artifact(project_id=pid, type="methodology", title="Methodology", content="v2")
    await link_new_version(db_session, second, change_reason="Regenerated")
    db_session.add(second)
    await db_session.commit()

    assert second.version == 2
    assert second.parent_artifact_id == first.id
    assert second.change_reason == "Regenerated"

    latest = await find_latest_of_same_type(db_session, pid, "methodology", "Methodology")
    assert latest.id == second.id


async def test_get_version_history_full_chain_from_any_version(db_session, project):
    pid = uuid.UUID(project["id"])
    versions = []
    for i in range(3):
        a = Artifact(project_id=pid, type="methodology", title="Methodology", content=f"v{i + 1}")
        await link_new_version(db_session, a)
        db_session.add(a)
        await db_session.commit()
        versions.append(a)

    # Asking about the FIRST version should still return the full chain.
    history = await get_version_history(db_session, pid, versions[0].id)
    assert [a.content for a in history] == ["v1", "v2", "v3"]
    assert [a.version for a in history] == [1, 2, 3]


async def test_compare_versions_diff_and_ref_changes(db_session, project):
    a = Artifact(project_id=uuid.uuid4(), type="methodology", title="X", content="line one\nline two\n", source_references=["A"], version=1)
    b = Artifact(project_id=a.project_id, type="methodology", title="X", content="line one\nline three\n", source_references=["A", "B"], version=2)
    diff = compare_versions(a, b)
    assert diff["unchanged"] is False
    assert "line three" in diff["content_diff"]
    assert diff["source_references_added"] == ["B"]
    assert diff["source_references_removed"] == []


async def test_restore_version_creates_new_artifact_preserving_history(db_session, project):
    pid = uuid.UUID(project["id"])
    v1 = Artifact(project_id=pid, type="methodology", title="Methodology", content="original")
    await link_new_version(db_session, v1)
    db_session.add(v1)
    await db_session.commit()

    v2 = Artifact(project_id=pid, type="methodology", title="Methodology", content="changed")
    await link_new_version(db_session, v2)
    db_session.add(v2)
    await db_session.commit()

    restored = await restore_version(db_session, pid, v2.id, v1.id)
    assert restored.content == "original"
    assert restored.version == 3
    assert restored.created_by == "user"
    assert "Restored from v1" in restored.change_reason

    # Nothing was deleted or mutated.
    history = await get_version_history(db_session, pid, v1.id)
    assert [a.content for a in history] == ["original", "changed", "original"]
