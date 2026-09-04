import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    research_topic: str = ""
    description: str = ""
    target_venue: str | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    research_topic: str
    description: str
    target_venue: str | None
    created_at: datetime
    updated_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    filename: str
    file_type: str
    processing_status: str
    error_message: str | None
    extracted_metadata: dict
    created_at: datetime
    updated_at: datetime


class ArtifactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    type: str
    title: str
    content: str
    source_references: list
    created_by: str
    parent_artifact_id: uuid.UUID | None
    version: int
    change_reason: str
    created_at: datetime
    updated_at: datetime


class ResearchStateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    project_id: uuid.UUID
    current_stage: str
    research_topic: str
    research_context: str
    research_problem: str
    research_gaps: list
    research_ideas: list
    selected_idea: dict | None
    open_questions: list
    paper: dict | None
    updated_at: datetime


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    created_at: datetime


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


class SelectIdeaRequest(BaseModel):
    idea_index: int


class ProjectDashboard(BaseModel):
    project: ProjectOut
    documents: list[DocumentOut]
    artifacts: list[ArtifactOut]
    research_state: ResearchStateOut


class HypothesisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    statement: str
    motivation: str
    assumptions: list
    independent_variables: list
    dependent_variables: list
    conditions: str
    expected_outcome: str
    potential_failure_scenario: str
    status: str
    testability_notes: str
    source: dict
    created_at: datetime
    updated_at: datetime


class HypothesisUpdate(BaseModel):
    """User review action: approve/reject/edit. All fields optional - only
    provided fields change."""

    status: str | None = None
    statement: str | None = None
    motivation: str | None = None
    expected_outcome: str | None = None


class HypothesisRefineRequest(BaseModel):
    feedback: str = Field(min_length=1)


class ExperimentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    title: str
    objective: str
    hypothesis_refs: list
    type: str
    dataset: str
    baselines: list
    variables: dict
    controlled_variables: dict
    metrics: list
    configuration: dict
    expected_observation: str
    quality_check_notes: str
    status: str
    created_at: datetime
    updated_at: datetime


class ExperimentResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    experiment_id: uuid.UUID
    project_id: uuid.UUID
    filename: str
    file_type: str
    detected_schema: dict
    raw_data: list
    validation_status: str
    validation_messages: list
    created_at: datetime


class ResultAnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    experiment_refs: list
    hypothesis_assessments: list
    observations: list
    interpretations: list
    supported_claims: list
    unsupported_claims: list
    recommended_experiments: list
    artifact_id: uuid.UUID | None
    created_at: datetime


class AgentRunResponse(BaseModel):
    response: str


class FigureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    title: str
    purpose: str
    research_question: str
    source_experiment_ref: str
    source_result_id: uuid.UUID | None
    visualization_type: str
    x_field: str
    y_field: str
    series_field: str
    dataset_field: str
    code_artifact_id: uuid.UUID | None
    caption_artifact_id: uuid.UUID | None
    interpretation_artifact_id: uuid.UUID | None
    status: str
    notes: str
    created_at: datetime
    updated_at: datetime


class TableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    title: str
    table_type: str
    source_experiment_refs: list
    columns: list
    rows: list
    provenance_warnings: list
    artifact_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class PaperSectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    section_key: str
    title: str
    order_index: int
    status: str
    latest_artifact_id: uuid.UUID | None
    figure_refs: list
    table_refs: list
    claim_refs: list
    created_at: datetime
    updated_at: datetime


class ClaimOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    paper_section_key: str
    text: str
    claim_type: str
    status: str
    evidence: list
    reasoning: str
    created_by: str
    provenance_quality: str
    overstated: bool
    overstatement_notes: str
    created_at: datetime
    updated_at: datetime


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    reviewer_mode: str
    summary: str
    strengths: list
    overall_assessment: str
    artifact_id: uuid.UUID | None
    created_at: datetime


class ReviewIssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    review_id: uuid.UUID
    project_id: uuid.UUID
    type: str
    severity: str
    description: str
    affected_ref: str
    recommended_action: str
    status: str
    created_at: datetime
    updated_at: datetime


class RevisionTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    review_issue_ref: str
    affected_ref: str
    recommended_action: str
    priority: str
    status: str
    routed_to: str
    created_at: datetime
    updated_at: datetime


class RevisionTaskUpdate(BaseModel):
    status: str = Field(min_length=1)


class ReviewRunRequest(BaseModel):
    reviewer_mode: str = "conference"


class ReReviewRequest(BaseModel):
    issue_refs: list[str] = Field(min_length=1)


class EvidenceNodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: str
    title: str
    status: str | None = None
    timestamp: datetime | None = None


class EvidenceEdgeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    target: str
    type: str


class EvidenceGraphOut(BaseModel):
    nodes: list[EvidenceNodeOut]
    edges: list[EvidenceEdgeOut]


class ArtifactVersionCompareOut(BaseModel):
    from_version: int
    to_version: int
    content_diff: str
    source_references_added: list[str]
    source_references_removed: list[str]
    unchanged: bool


class StaleEntryOut(BaseModel):
    ref: str
    type: str
    status: str
    stale_because: list[str]


class VenueOut(BaseModel):
    key: str
    display_name: str
    type: str
    field: str
    writing_skill: str | None
    review_skill: str | None
    source: str


class VenueSelectRequest(BaseModel):
    target_venue: str | None = None


class CitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    paper: str
    authors: list
    year: int | None
    source_identifier: str
    relevant_passage: str
    source_document_id: uuid.UUID | None
    verification_status: str
    created_at: datetime
    updated_at: datetime


class CitationCreate(BaseModel):
    ref: str | None = None
    paper: str = ""
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    source_identifier: str = ""
    relevant_passage: str = ""
    source_document_id: uuid.UUID | None = None


class SubmissionCheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    venue: str
    readiness_status: str
    blockers: list
    warnings: list
    scientific_integrity: dict
    evidence_coverage: dict
    paper_consistency: dict
    venue_compliance: dict
    created_at: datetime


class SubmissionCheckRequest(BaseModel):
    venue: str | None = None


class UserOverrideOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    target_type: str
    target_ref: str
    reason: str
    created_by: str
    created_at: datetime


class UserOverrideCreate(BaseModel):
    target_type: str = "warning"
    target_ref: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class RebuttalCommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ref: str
    project_id: uuid.UUID
    reviewer_label: str
    comment_id: str
    comment_text: str
    linked_review_issue_ref: str
    response_strategy: str
    response_draft: str
    evidence: list
    paper_change_required: str
    status: str
    created_at: datetime
    updated_at: datetime


class RebuttalCommentCreate(BaseModel):
    reviewer_label: str = ""
    comment_id: str = ""
    comment_text: str = Field(min_length=1)
    linked_review_issue_ref: str = ""


class RebuttalStatusUpdate(BaseModel):
    status: str = Field(min_length=1)


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    event_type: str
    summary: str
    ref: str
    actor: str
    created_at: datetime


class IntegrityReportOut(BaseModel):
    readiness_status: str
    blockers: list
    warnings: list
    scientific_integrity: dict
    evidence_coverage: dict
    citation_verification: dict
    paper_consistency: dict
    review_resolution: dict
    venue_compliance: dict
