export type DocumentStatus = "uploaded" | "processing" | "processed" | "failed";

export type ArtifactType =
  | "paper_analysis"
  | "literature_survey"
  | "research_gap"
  | "research_ideas"
  | "selected_research_idea"
  | "methodology"
  | "experiment_plan"
  | "result_analysis"
  | "experiment_recommendation"
  | "paper_outline"
  | "paper_section"
  | "paper_draft"
  | "figure_code"
  | "figure_caption"
  | "figure_interpretation"
  | "table"
  | "review";

export type ResearchStage =
  | "document_analysis"
  | "literature_survey"
  | "research_gap"
  | "idea_generation"
  | "idea_selected"
  | "hypotheses"
  | "methodology"
  | "experiments"
  | "results"
  | "analysis"
  | "figures"
  | "writing"
  | "review"
  | "revision"
  | "integrity"
  | "venue_review"
  | "submission";

export type FigureType =
  | "bar_chart"
  | "line_chart"
  | "scatter_plot"
  | "heatmap"
  | "box_plot"
  | "radar_plot"
  | "performance_comparison"
  | "ablation_plot"
  | "sensitivity_plot"
  | "accuracy_vs_efficiency";

export type FigureStatus = "current" | "needs_update";

export type TableType = "main_results" | "ablation" | "dataset_stats" | "complexity" | "hyperparameter";

export type PaperSectionStatus = "not_started" | "drafted" | "reviewed" | "revised";

export type ClaimType =
  | "background_claim"
  | "literature_claim"
  | "method_claim"
  | "experimental_claim"
  | "interpretation"
  | "causal_claim"
  | "limitation"
  | "conclusion";

export type ClaimStatus =
  | "draft"
  | "supported"
  | "partially_supported"
  | "unsupported"
  | "inferred"
  | "hypothetical"
  | "needs_evidence"
  | "contradicted"
  | "outdated"
  | "rejected";

export type ClaimProvenanceQuality = "verified" | "partially_verified" | "unverified" | "insufficient_provenance";

export type ReviewerMode = "friendly" | "strict" | "conference" | "adversarial";

export type ReviewIssueSeverity = "critical" | "major" | "moderate" | "minor" | "suggestion";

export type ReviewIssueStatus = "open" | "accepted" | "rejected" | "in_progress" | "resolved" | "reopened" | "wont_fix";

export type RevisionTaskStatus = "open" | "in_progress" | "done" | "wont_fix";

export type HypothesisStatus =
  | "draft"
  | "reviewed"
  | "approved"
  | "rejected"
  | "tested"
  | "supported"
  | "partially_supported"
  | "not_supported"
  | "inconclusive"
  | "insufficient_evidence";

export type ExperimentStatus =
  | "planned"
  | "awaiting_results"
  | "results_uploaded"
  | "validated"
  | "analyzed"
  | "needs_revision"
  | "archived";

export type ValidationStatus = "pending" | "valid" | "valid_with_warnings" | "invalid";

export interface Project {
  id: string;
  name: string;
  research_topic: string;
  description: string;
  target_venue: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectDocument {
  id: string;
  project_id: string;
  filename: string;
  file_type: string;
  processing_status: DocumentStatus;
  error_message: string | null;
  extracted_metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface Artifact {
  id: string;
  project_id: string;
  type: ArtifactType;
  title: string;
  content: string;
  source_references: string[];
  created_by: string;
  parent_artifact_id: string | null;
  version: number;
  change_reason: string;
  created_at: string;
  updated_at: string;
}

export interface ResearchIdea {
  id?: string;
  idea: string;
  motivation: string;
  research_gap: string;
  proposed_approach: string;
  expected_advantage: string;
  potential_risk: string;
  validation_strategy: string;
}

export interface SelectedIdea extends ResearchIdea {
  selected_by?: string;
  selected_at?: string;
  source_idea_id?: string;
}

export interface Hypothesis {
  id: string;
  ref: string;
  project_id: string;
  statement: string;
  motivation: string;
  assumptions: string[];
  independent_variables: string[];
  dependent_variables: string[];
  conditions: string;
  expected_outcome: string;
  potential_failure_scenario: string;
  status: HypothesisStatus;
  testability_notes: string;
  source: { type?: string; based_on?: string[] };
  created_at: string;
  updated_at: string;
}

export interface Experiment {
  id: string;
  ref: string;
  project_id: string;
  title: string;
  objective: string;
  hypothesis_refs: string[];
  type: string;
  dataset: string;
  baselines: string[];
  variables: Record<string, unknown>;
  controlled_variables: Record<string, unknown>;
  metrics: string[];
  configuration: Record<string, unknown>;
  expected_observation: string;
  quality_check_notes: string;
  status: ExperimentStatus;
  created_at: string;
  updated_at: string;
}

export interface ExperimentResult {
  id: string;
  experiment_id: string;
  project_id: string;
  filename: string;
  file_type: string;
  detected_schema: { columns?: string[] };
  raw_data: Record<string, unknown>[];
  validation_status: ValidationStatus;
  validation_messages: string[];
  created_at: string;
}

export interface HypothesisAssessment {
  hypothesis_ref: string;
  status: string;
  reasoning: string;
  evidence_experiment_refs: string[];
}

export interface RecommendedExperiment {
  title: string;
  purpose: string;
  metrics: string[];
}

export interface ResultAnalysis {
  id: string;
  project_id: string;
  experiment_refs: string[];
  hypothesis_assessments: HypothesisAssessment[];
  observations: string[];
  interpretations: string[];
  supported_claims: string[];
  unsupported_claims: string[];
  recommended_experiments: RecommendedExperiment[];
  artifact_id: string | null;
  created_at: string;
}

export interface Figure {
  id: string;
  ref: string;
  project_id: string;
  title: string;
  purpose: string;
  research_question: string;
  source_experiment_ref: string;
  source_result_id: string | null;
  visualization_type: FigureType;
  x_field: string;
  y_field: string;
  series_field: string;
  dataset_field: string;
  code_artifact_id: string | null;
  caption_artifact_id: string | null;
  interpretation_artifact_id: string | null;
  status: FigureStatus;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface ResearchTable {
  id: string;
  ref: string;
  project_id: string;
  title: string;
  table_type: TableType;
  source_experiment_refs: string[];
  columns: string[];
  rows: Record<string, unknown>[];
  provenance_warnings: string[];
  artifact_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaperSection {
  id: string;
  project_id: string;
  section_key: string;
  title: string;
  order_index: number;
  status: PaperSectionStatus;
  latest_artifact_id: string | null;
  figure_refs: string[];
  table_refs: string[];
  claim_refs: string[];
  created_at: string;
  updated_at: string;
}

export interface ClaimEvidence {
  type: string;
  ref: string;
}

export interface Claim {
  id: string;
  ref: string;
  project_id: string;
  paper_section_key: string;
  text: string;
  claim_type: ClaimType;
  status: ClaimStatus;
  evidence: ClaimEvidence[];
  reasoning: string;
  created_by: string;
  provenance_quality: ClaimProvenanceQuality;
  overstated: boolean;
  overstatement_notes: string;
  created_at: string;
  updated_at: string;
}

export interface Review {
  id: string;
  ref: string;
  project_id: string;
  reviewer_mode: ReviewerMode;
  summary: string;
  strengths: string[];
  overall_assessment: string;
  artifact_id: string | null;
  created_at: string;
}

export interface ReviewIssue {
  id: string;
  ref: string;
  review_id: string;
  project_id: string;
  type: string;
  severity: ReviewIssueSeverity;
  description: string;
  affected_ref: string;
  recommended_action: string;
  status: ReviewIssueStatus;
  created_at: string;
  updated_at: string;
}

export interface RevisionTask {
  id: string;
  ref: string;
  project_id: string;
  review_issue_ref: string;
  affected_ref: string;
  recommended_action: string;
  priority: string;
  status: RevisionTaskStatus;
  routed_to: string;
  created_at: string;
  updated_at: string;
}

export interface ResearchState {
  project_id: string;
  current_stage: ResearchStage;
  research_topic: string;
  research_context: string;
  research_problem: string;
  research_gaps: Record<string, unknown>[];
  research_ideas: ResearchIdea[];
  selected_idea: SelectedIdea | null;
  open_questions: string[];
  paper: { draft_status?: string; review_status?: string } | null;
  updated_at: string;
}

export interface ProjectDashboard {
  project: Project;
  documents: ProjectDocument[];
  artifacts: Artifact[];
  research_state: ResearchState;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export type ChatStreamEvent =
  | { type: "text"; content: string }
  | { type: "tool_use"; tool: string }
  | { type: "error"; content: string }
  | { type: "done"; full_text: string };

// --- Phase 4: evidence graph, integrity, venue, submission, rebuttal ---

export interface EvidenceNode {
  id: string;
  type: string;
  title: string;
  status: string | null;
  timestamp: string | null;
}

export interface EvidenceEdge {
  source: string;
  target: string;
  type: string;
}

export interface EvidenceGraph {
  nodes: EvidenceNode[];
  edges: EvidenceEdge[];
}

export interface StaleEntry {
  ref: string;
  type: string;
  status: string;
  stale_because: string[];
}

export interface Venue {
  key: string;
  display_name: string;
  type: string;
  field: string;
  writing_skill: string | null;
  review_skill: string | null;
  source: string;
}

export type CitationVerificationStatus = "verified" | "partially_verified" | "unverified" | "missing";

export interface Citation {
  id: string;
  ref: string;
  project_id: string;
  paper: string;
  authors: string[];
  year: number | null;
  source_identifier: string;
  relevant_passage: string;
  source_document_id: string | null;
  verification_status: CitationVerificationStatus;
  created_at: string;
  updated_at: string;
}

export type SubmissionReadinessStatus = "not_ready" | "needs_revision" | "review_ready" | "submission_ready";

export interface RatioMetric {
  value: number | null;
  numerator: number;
  denominator: number;
  formula: string;
}

export interface SubmissionCheck {
  id: string;
  ref: string;
  project_id: string;
  venue: string;
  readiness_status: SubmissionReadinessStatus;
  blockers: Record<string, string>[];
  warnings: Record<string, string>[];
  scientific_integrity: Record<string, unknown>;
  evidence_coverage: RatioMetric;
  paper_consistency: RatioMetric;
  venue_compliance: Record<string, unknown>;
  created_at: string;
}

export interface IntegrityReport {
  readiness_status: SubmissionReadinessStatus;
  blockers: Record<string, string>[];
  warnings: Record<string, string>[];
  scientific_integrity: { claims_total: number; by_status: Record<string, number> };
  evidence_coverage: RatioMetric;
  citation_verification: RatioMetric;
  paper_consistency: RatioMetric;
  review_resolution: RatioMetric;
  venue_compliance: Record<string, unknown>;
}

export interface UserOverride {
  id: string;
  project_id: string;
  target_type: string;
  target_ref: string;
  reason: string;
  created_by: string;
  created_at: string;
}

export type RebuttalResponseStrategy =
  | "already_addressed"
  | "can_address_through_revision"
  | "requires_new_experiment"
  | "cannot_fully_address"
  | "";

export type RebuttalStatus = "draft" | "reviewed" | "approved" | "implemented";

export interface RebuttalComment {
  id: string;
  ref: string;
  project_id: string;
  reviewer_label: string;
  comment_id: string;
  comment_text: string;
  linked_review_issue_ref: string;
  response_strategy: RebuttalResponseStrategy;
  response_draft: string;
  evidence: ClaimEvidence[];
  paper_change_required: string;
  status: RebuttalStatus;
  created_at: string;
  updated_at: string;
}

export interface AuditEvent {
  id: string;
  project_id: string;
  event_type: string;
  summary: string;
  ref: string;
  actor: string;
  created_at: string;
}
