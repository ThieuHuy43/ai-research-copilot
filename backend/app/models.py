import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import get_settings
from app.database import Base

settings = get_settings()


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255))
    research_topic: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    target_venue: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    documents: Mapped[list["Document"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    artifacts: Mapped[list["Artifact"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    chat_messages: Mapped[list["ChatMessage"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    research_state: Mapped["ResearchState"] = relationship(
        back_populates="project", cascade="all, delete-orphan", uselist=False
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(500))
    file_type: Mapped[str] = mapped_column(String(20))
    storage_path: Mapped[str] = mapped_column(String(1000))
    processing_status: Mapped[str] = mapped_column(String(20), default="uploaded")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    project: Mapped["Project"] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column()
    page_number: Mapped[int | None] = mapped_column(nullable=True)
    section: Mapped[str | None] = mapped_column(String(255), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(settings.embedding_dim))

    document: Mapped["Document"] = relationship(back_populates="chunks")

    __table_args__ = (
        Index(
            "ix_document_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text)
    source_references: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(20), default="agent")
    parent_artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    version: Mapped[int] = mapped_column(default=1)
    change_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    project: Mapped["Project"] = relationship(back_populates="artifacts")


class ResearchState(Base):
    __tablename__ = "research_states"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    current_stage: Mapped[str] = mapped_column(String(50), default="document_analysis")
    research_topic: Mapped[str] = mapped_column(Text, default="")
    research_context: Mapped[str] = mapped_column(Text, default="")
    research_problem: Mapped[str] = mapped_column(Text, default="")
    research_gaps: Mapped[list] = mapped_column(JSON, default=list)
    research_ideas: Mapped[list] = mapped_column(JSON, default=list)
    selected_idea: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    open_questions: Mapped[list] = mapped_column(JSON, default=list)
    agent_session_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    paper: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    # Phase 5: a live pointer to at most one active autonomous research loop
    # ({loop_id, status, hypothesis_ref, iteration, max_iterations} or None).
    # History lives in ResearchLoopIteration rows, not duplicated here - see
    # docs/phase-5-design.md §14.
    active_research_loop: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    project: Mapped["Project"] = relationship(back_populates="research_state")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=_now)

    project: Mapped["Project"] = relationship(back_populates="chat_messages")

class Hypothesis(Base):
    __tablename__ = "hypotheses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    statement: Mapped[str] = mapped_column(Text)
    motivation: Mapped[str] = mapped_column(Text, default="")
    assumptions: Mapped[list] = mapped_column(JSON, default=list)
    independent_variables: Mapped[list] = mapped_column(JSON, default=list)
    dependent_variables: Mapped[list] = mapped_column(JSON, default=list)
    conditions: Mapped[str] = mapped_column(Text, default="")
    expected_outcome: Mapped[str] = mapped_column(Text, default="")
    potential_failure_scenario: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="draft")
    testability_notes: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_hypothesis_project_ref"),)


class Experiment(Base):
    __tablename__ = "experiments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    objective: Mapped[str] = mapped_column(Text, default="")
    hypothesis_refs: Mapped[list] = mapped_column(JSON, default=list)
    type: Mapped[str] = mapped_column(String(50), default="main_experiment")
    dataset: Mapped[str] = mapped_column(String(255), default="")
    baselines: Mapped[list] = mapped_column(JSON, default=list)
    variables: Mapped[dict] = mapped_column(JSON, default=dict)
    controlled_variables: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[list] = mapped_column(JSON, default=list)
    configuration: Mapped[dict] = mapped_column(JSON, default=dict)
    expected_observation: Mapped[str] = mapped_column(Text, default="")
    quality_check_notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="planned")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_experiment_project_ref"),)


class ExperimentResult(Base):
    __tablename__ = "experiment_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    experiment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # Phase 5: set when this result was produced by a sandboxed ExperimentRun
    # rather than a manual upload - see docs/phase-5-design.md §3.
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("experiment_runs.id", ondelete="SET NULL"), nullable=True
    )
    filename: Mapped[str] = mapped_column(String(500))
    storage_path: Mapped[str] = mapped_column(String(1000))
    file_type: Mapped[str] = mapped_column(String(20))
    detected_schema: Mapped[dict] = mapped_column(JSON, default=dict)
    raw_data: Mapped[list] = mapped_column(JSON, default=list)
    validation_status: Mapped[str] = mapped_column(String(30), default="pending")
    validation_messages: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=_now)


class ResultAnalysis(Base):
    __tablename__ = "result_analyses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    experiment_refs: Mapped[list] = mapped_column(JSON, default=list)
    hypothesis_assessments: Mapped[list] = mapped_column(JSON, default=list)
    observations: Mapped[list] = mapped_column(JSON, default=list)
    interpretations: Mapped[list] = mapped_column(JSON, default=list)
    supported_claims: Mapped[list] = mapped_column(JSON, default=list)
    unsupported_claims: Mapped[list] = mapped_column(JSON, default=list)
    recommended_experiments: Mapped[list] = mapped_column(JSON, default=list)
    artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(default=_now)


class Figure(Base):
    __tablename__ = "figures"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    purpose: Mapped[str] = mapped_column(Text, default="")
    research_question: Mapped[str] = mapped_column(Text, default="")
    source_experiment_ref: Mapped[str] = mapped_column(String(20), default="")
    source_result_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("experiment_results.id", ondelete="SET NULL"), nullable=True
    )
    source_result_created_at: Mapped[datetime | None] = mapped_column(nullable=True)
    visualization_type: Mapped[str] = mapped_column(String(50))
    x_field: Mapped[str] = mapped_column(String(255), default="")
    y_field: Mapped[str] = mapped_column(String(255), default="")
    series_field: Mapped[str] = mapped_column(String(255), default="")
    dataset_field: Mapped[str] = mapped_column(String(255), default="")
    png_path: Mapped[str] = mapped_column(String(1000), default="")
    pdf_path: Mapped[str] = mapped_column(String(1000), default="")
    code_artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    caption_artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    interpretation_artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="current")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_figure_project_ref"),)


class Table(Base):
    __tablename__ = "tables"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    table_type: Mapped[str] = mapped_column(String(50), default="main_results")
    source_experiment_refs: Mapped[list] = mapped_column(JSON, default=list)
    columns: Mapped[list] = mapped_column(JSON, default=list)
    rows: Mapped[list] = mapped_column(JSON, default=list)
    provenance_warnings: Mapped[list] = mapped_column(JSON, default=list)
    artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_table_project_ref"),)


class PaperSection(Base):
    __tablename__ = "paper_sections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    section_key: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(255), default="")
    order_index: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="not_started")
    latest_artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    figure_refs: Mapped[list] = mapped_column(JSON, default=list)
    table_refs: Mapped[list] = mapped_column(JSON, default=list)
    claim_refs: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "section_key", name="uq_papersection_project_key"),)


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    paper_section_key: Mapped[str] = mapped_column(String(100), default="")
    text: Mapped[str] = mapped_column(Text)
    claim_type: Mapped[str] = mapped_column(String(50), default="method_claim")
    status: Mapped[str] = mapped_column(String(30), default="needs_evidence")
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    reasoning: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(30), default="agent_generated")
    provenance_quality: Mapped[str] = mapped_column(String(30), default="insufficient_provenance")
    overstated: Mapped[bool] = mapped_column(default=False)
    overstatement_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_claim_project_ref"),)


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    reviewer_mode: Mapped[str] = mapped_column(String(30), default="conference")
    summary: Mapped[str] = mapped_column(Text, default="")
    strengths: Mapped[list] = mapped_column(JSON, default=list)
    overall_assessment: Mapped[str] = mapped_column(Text, default="")
    artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(default=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_review_project_ref"),)


class ReviewIssue(Base):
    __tablename__ = "review_issues"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    review_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(50), default="other")
    severity: Mapped[str] = mapped_column(String(20), default="minor")
    description: Mapped[str] = mapped_column(Text)
    affected_ref: Mapped[str] = mapped_column(String(100), default="")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_reviewissue_project_ref"),)


class RevisionTask(Base):
    __tablename__ = "revision_tasks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    review_issue_ref: Mapped[str] = mapped_column(String(20), default="")
    affected_ref: Mapped[str] = mapped_column(String(100), default="")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(20), default="medium")
    status: Mapped[str] = mapped_column(String(20), default="open")
    routed_to: Mapped[str] = mapped_column(String(50), default="writing")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_revisiontask_project_ref"),)


class Citation(Base):
    __tablename__ = "citations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    paper: Mapped[str] = mapped_column(String(500), default="")
    authors: Mapped[list] = mapped_column(JSON, default=list)
    year: Mapped[int | None] = mapped_column(nullable=True)
    source_identifier: Mapped[str] = mapped_column(String(500), default="")
    relevant_passage: Mapped[str] = mapped_column(Text, default="")
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    verification_status: Mapped[str] = mapped_column(String(30), default="missing")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_citation_project_ref"),)


class SubmissionCheck(Base):
    __tablename__ = "submission_checks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    venue: Mapped[str] = mapped_column(String(255), default="")
    readiness_status: Mapped[str] = mapped_column(String(30), default="not_ready")
    blockers: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    scientific_integrity: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_coverage: Mapped[dict] = mapped_column(JSON, default=dict)
    paper_consistency: Mapped[dict] = mapped_column(JSON, default=dict)
    venue_compliance: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_submissioncheck_project_ref"),)


class UserOverride(Base):
    __tablename__ = "user_overrides"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(20), default="warning")
    target_ref: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(20), default="user")
    created_at: Mapped[datetime] = mapped_column(default=_now)


class RebuttalComment(Base):
    __tablename__ = "rebuttal_comments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    reviewer_label: Mapped[str] = mapped_column(String(100), default="")
    comment_id: Mapped[str] = mapped_column(String(100), default="")
    comment_text: Mapped[str] = mapped_column(Text)
    linked_review_issue_ref: Mapped[str] = mapped_column(String(20), default="")
    response_strategy: Mapped[str] = mapped_column(String(40), default="")
    response_draft: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    paper_change_required: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_rebuttal_project_ref"),)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(50))
    summary: Mapped[str] = mapped_column(Text)
    ref: Mapped[str] = mapped_column(String(100), default="")
    actor: Mapped[str] = mapped_column(String(20), default="user")
    created_at: Mapped[datetime] = mapped_column(default=_now)


# --- Phase 5: secure experiment execution & autonomous research loop ---
# See docs/phase-5-design.md for the full rationale behind each field.


class Dataset(Base):
    """An input dataset/model/checkpoint a researcher has uploaded to a
    project, mounted read-only into sandboxed experiment runs. `kind`
    distinguishes datasets from models/checkpoints so this one table
    covers spec §19/§20 without three near-identical tables. Re-uploading
    under the same ref creates a new version (parent_dataset_id chain),
    same shape as Artifact versioning - never overwrites."""

    __tablename__ = "datasets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="dataset")
    filename: Mapped[str] = mapped_column(String(500))
    storage_path: Mapped[str] = mapped_column(String(1000))
    version: Mapped[int] = mapped_column(default=1)
    parent_dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True
    )
    size_bytes: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", "version", name="uq_dataset_project_ref_version"),)


class ExperimentPolicy(Base):
    """One row per project (created lazily, same 1:1 pattern as
    ResearchState). Every field the execution layer enforces server-side -
    there is no agent tool that writes to this table (spec §14/§39/§71)."""

    __tablename__ = "experiment_policies"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    autonomy_level: Mapped[int] = mapped_column(default=0)
    network_enabled_default: Mapped[bool] = mapped_column(default=False)
    max_parallel_jobs: Mapped[int] = mapped_column(default=1)
    max_gpu_hours: Mapped[float] = mapped_column(default=0.0)
    max_cpu_hours: Mapped[float] = mapped_column(default=20.0)
    gpu_hours_used: Mapped[float] = mapped_column(default=0.0)
    cpu_hours_used: Mapped[float] = mapped_column(default=0.0)
    autonomous_execution: Mapped[dict] = mapped_column(
        JSON, default=lambda: {"enabled": False, "max_cpu_minutes": 30, "max_gpu_minutes": 5}
    )
    expensive_thresholds: Mapped[dict] = mapped_column(
        JSON, default=lambda: {"gpu": True, "cpu_minutes": 5, "gpu_minutes": 0}
    )
    max_loop_iterations: Mapped[int] = mapped_column(default=3)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class ExperimentRun(Base):
    """The Experiment Specification AND the job/run record are the same
    row (docs/phase-5-design.md §3) - a 'job' is simply a run in an early
    lifecycle status. Re-running with changed configuration always creates
    a NEW row; a historical run is never mutated after it starts."""

    __tablename__ = "experiment_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    ref: Mapped[str] = mapped_column(String(20))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    experiment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    run_group_ref: Mapped[str | None] = mapped_column(String(20), nullable=True)
    seed: Mapped[int | None] = mapped_column(nullable=True)

    objective: Mapped[str] = mapped_column(Text, default="")
    hypothesis_refs: Mapped[list] = mapped_column(JSON, default=list)
    code_artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    dataset_refs: Mapped[list] = mapped_column(JSON, default=list)
    configuration: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics_expected: Mapped[list] = mapped_column(JSON, default=list)

    resources_requested: Mapped[dict] = mapped_column(JSON, default=dict)
    resources_observed: Mapped[dict] = mapped_column(JSON, default=dict)
    cost_estimate: Mapped[dict] = mapped_column(JSON, default=dict)

    network_enabled: Mapped[bool] = mapped_column(default=False)
    autonomy_level_at_run: Mapped[int] = mapped_column(default=0)
    approval_required: Mapped[bool] = mapped_column(default=True)
    approved_by: Mapped[str | None] = mapped_column(String(30), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(nullable=True)
    requested_by: Mapped[str] = mapped_column(String(20), default="agent")

    status: Mapped[str] = mapped_column(String(30), default="draft")
    priority: Mapped[str] = mapped_column(String(20), default="normal")
    retry_of_run_ref: Mapped[str | None] = mapped_column(String(20), nullable=True)
    retry_count: Mapped[int] = mapped_column(default=0)

    container_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    exit_code: Mapped[int | None] = mapped_column(nullable=True)
    failure_classification: Mapped[str | None] = mapped_column(String(30), nullable=True)
    failure_notes: Mapped[str] = mapped_column(Text, default="")

    environment: Mapped[dict] = mapped_column(JSON, default=dict)
    logs_artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True
    )
    outputs: Mapped[list] = mapped_column(JSON, default=list)
    result_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("experiment_results.id", ondelete="SET NULL"), nullable=True
    )
    reproducibility_status: Mapped[str | None] = mapped_column(String(20), nullable=True)

    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)

    __table_args__ = (UniqueConstraint("project_id", "ref", name="uq_experimentrun_project_ref"),)


class ResearchLoopIteration(Base):
    """One row per iteration of an autonomous research loop run (spec
    §67/§82). loop_id groups a single loop's iterations."""

    __tablename__ = "research_loop_iterations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    loop_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    iteration_index: Mapped[int] = mapped_column()
    hypothesis_ref: Mapped[str] = mapped_column(String(20), default="")
    proposed_run_ref: Mapped[str | None] = mapped_column(String(20), nullable=True)
    decision: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="proposed")
    stop_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_now)


DATASET_KINDS = ["dataset", "model", "checkpoint"]

# spec §6 - explicit state machine; legal transitions enforced in
# app/services/experiment_runs.py::transition().
EXPERIMENT_RUN_STATUSES = [
    "draft",
    "awaiting_approval",
    "queued",
    "starting",
    "running",
    "collecting_results",
    "completed",
    "failed",
    "timeout",
    "cancelled",
    "blocked",
    "needs_review",
]

EXPERIMENT_RUN_PRIORITIES = ["low", "normal", "high"]

# spec §30/§73 - who/what is judged to have caused a failure.
EXPERIMENT_RUN_FAILURE_CLASSES = [
    "infrastructure",
    "code",
    "configuration",
    "data",
    "resource",
    "timeout",
    "cancelled",
]

REPRODUCIBILITY_STATUSES = ["complete", "partial", "insufficient"]

RESEARCH_LOOP_ITERATION_STATUSES = ["proposed", "approved", "executed", "analyzed", "stopped"]

# spec §68 - every reason a loop is allowed to stop; recorded verbatim on
# the iteration where the loop actually stopped.
RESEARCH_LOOP_STOP_REASONS = [
    "hypothesis_sufficiently_tested",
    "budget_exhausted",
    "max_iterations_reached",
    "researcher_stopped",
    "evidence_contradictory",
    "repeated_failure",
    "no_useful_next_experiment",
]

# Hard, code-level backstop independent of any project's configured
# max_loop_iterations - see docs/phase-5-design.md §14.
ABSOLUTE_MAX_LOOP_ITERATIONS = 10

STAGES = [
    "document_analysis",
    "literature_survey",
    "research_gap",
    "idea_generation",
    "idea_selected",
    "hypotheses",
    "methodology",
    "experiments",
    "results",
    "analysis",
    "figures",
    "writing",
    "review",
    "revision",
    "integrity",
    "venue_review",
    "submission",
    "execution",
]

DOCUMENT_STATUSES = ["uploaded", "processing", "processed", "failed"]

ARTIFACT_TYPES = [
    "paper_analysis",
    "literature_survey",
    "research_gap",
    "research_ideas",
    "selected_research_idea",
    "methodology",
    "experiment_plan",
    "result_analysis",
    "experiment_recommendation",
    "paper_outline",
    "paper_section",
    "paper_draft",
    "figure_code",
    "figure_caption",
    "figure_interpretation",
    "table",
    "review",
    # Phase 5
    "experiment_code",
    "experiment_log",
    "experiment_report",
]

HYPOTHESIS_STATUSES = [
    "draft",
    "reviewed",
    "approved",
    "rejected",
    "tested",
    "supported",
    "partially_supported",
    "not_supported",
    "inconclusive",
    "insufficient_evidence",
]

# Statuses a human has explicitly set; agent tools must not silently overwrite
# the statement or status of a hypothesis in one of these without the user's
# message asking for a revision (see docs/phase-2-design.md).
HYPOTHESIS_USER_LOCKED_STATUSES = ["approved", "rejected"]

EXPERIMENT_TYPES = [
    "main_experiment",
    "ablation_study",
    "sensitivity_analysis",
    "baseline_comparison",
    "efficiency_analysis",
    "robustness_analysis",
    "failure_case_analysis",
    "qualitative_analysis",
]

EXPERIMENT_STATUSES = [
    "planned",
    "awaiting_results",
    "results_uploaded",
    "validated",
    "analyzed",
    "needs_revision",
    "archived",
]

RESULT_VALIDATION_STATUSES = ["pending", "valid", "valid_with_warnings", "invalid"]

RESULT_FILE_EXTENSIONS = {".csv": "csv", ".xlsx": "xlsx", ".json": "json", ".txt": "txt", ".md": "md"}

# --- Phase 3: visualization, writing, review, revision ---

FIGURE_TYPES = [
    "bar_chart",
    "line_chart",
    "scatter_plot",
    "heatmap",
    "box_plot",
    "radar_plot",
    "performance_comparison",
    "ablation_plot",
    "sensitivity_plot",
    "accuracy_vs_efficiency",
]

FIGURE_STATUSES = ["current", "needs_update"]

TABLE_TYPES = [
    "main_results",
    "ablation",
    "dataset_stats",
    "complexity",
    "hyperparameter",
]

PAPER_SECTION_KEYS = [
    "title",
    "abstract",
    "introduction",
    "related_work",
    "methodology",
    "experimental_setup",
    "results",
    "discussion",
    "limitations",
    "conclusion",
]

PAPER_SECTION_STATUSES = ["not_started", "drafted", "reviewed", "revised"]

CLAIM_TYPES = [
    "background_claim",
    "literature_claim",
    "method_claim",
    "experimental_claim",
    "interpretation",
    "causal_claim",
    "limitation",
    "conclusion",
]

CLAIM_STATUSES = [
    "draft",
    "supported",
    "partially_supported",
    "unsupported",
    "inferred",
    "hypothetical",
    "needs_evidence",
    "contradicted",
    "outdated",
    "rejected",
]

# A claim reported as (partially_)supported with no evidence attached is
# mechanically inconsistent - downgraded server-side regardless of what the
# agent claims (see docs/phase-3-design.md §7).
CLAIM_STATUSES_REQUIRING_EVIDENCE = {"supported", "partially_supported"}

# Where a claim's text originated - spec §12 (docs/phase-4-design.md §6).
CLAIM_PROVENANCE_TYPES = [
    "user_input",
    "document",
    "external_source",
    "experiment_result",
    "agent_inference",
    "agent_generated",
]

# Computed (not agent-asserted) from whether a claim's evidence refs
# actually resolve to real rows - see docs/phase-4-design.md §5.
CLAIM_PROVENANCE_QUALITIES = ["verified", "partially_verified", "unverified", "insufficient_provenance"]

REVIEWER_MODES = ["friendly", "strict", "conference", "adversarial"]

REVIEW_ISSUE_TYPES = [
    "novelty",
    "unsupported_claim",
    "missing_evidence",
    "missing_experiment",
    "methodology_concern",
    "visualization_concern",
    "writing_problem",
    "reference_error",
    "result_mismatch",
    "citation_required",
    "clarity",
    "reproducibility",
    "venue_compliance",
    "other",
]

REVIEW_ISSUE_SEVERITIES = ["critical", "major", "moderate", "minor", "suggestion"]

REVIEW_ISSUE_STATUSES = ["open", "accepted", "rejected", "in_progress", "resolved", "reopened", "wont_fix"]

REVISION_TASK_STATUSES = ["open", "in_progress", "done", "wont_fix"]

REVISION_TASK_PRIORITIES = ["critical", "high", "medium", "low"]

# spec §32 - which subsystem a given review issue type routes to.
REVISION_TASK_ROUTING = {
    "unsupported_claim": "claim_verification",
    "missing_evidence": "claim_verification",
    "result_mismatch": "claim_verification",
    "reference_error": "writing",
    "missing_experiment": "experiment_planning",
    "methodology_concern": "methodology",
    "visualization_concern": "visualization",
    "writing_problem": "writing",
    "clarity": "writing",
    "citation_required": "literature",
    "novelty": "writing",
    "reproducibility": "methodology",
    "venue_compliance": "writing",
    "other": "writing",
}

# --- Phase 4: evidence graph, integrity, venue, submission, rebuttal ---

EVIDENCE_NODE_TYPES = [
    "research_problem",
    "research_gap",
    "research_idea",
    "hypothesis",
    "method",
    "experiment",
    "experiment_result",
    "analysis",
    "figure",
    "table",
    "claim",
    "paper_section",
    "citation",
    "document",
    "review_issue",
    "revision_task",
]

EVIDENCE_EDGE_TYPES = [
    "supports",
    "derived_from",
    "tests",
    "produces",
    "visualized_by",
    "mentioned_in",
    "cites",
    "contradicts",
    "refines",
    "depends_on",
    "invalidates",
    "updates",
    "flags",
]

CITATION_VERIFICATION_STATUSES = ["verified", "partially_verified", "unverified", "missing"]

SUBMISSION_READINESS_STATUSES = ["not_ready", "needs_revision", "review_ready", "submission_ready"]

REBUTTAL_RESPONSE_STRATEGIES = [
    "already_addressed",
    "can_address_through_revision",
    "requires_new_experiment",
    "cannot_fully_address",
]

REBUTTAL_STATUSES = ["draft", "reviewed", "approved", "implemented"]

# spec §46 - the mutation points this app actually instruments (not every
# database write; see docs/phase-4-design.md §17).
AUDIT_EVENT_TYPES = [
    "idea_selected",
    "hypothesis_reviewed",
    "hypothesis_approved",
    "hypothesis_rejected",
    "experiment_result_uploaded",
    "review_created",
    "revision_task_created",
    "revision_tasks_created",
    "venue_selected",
    "override_created",
    "claim_verified",
    "submission_check_run",
    "artifact_restored",
    # Phase 5
    "experiment_run_created",
    "experiment_run_approved",
    "experiment_run_blocked",
    "experiment_run_cancelled",
    "execution_policy_updated",
    "budget_exceeded",
    "dataset_uploaded",
    "research_loop_started",
    "research_loop_stopped",
]
