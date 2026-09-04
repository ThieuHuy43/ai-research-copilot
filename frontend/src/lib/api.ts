import type {
  Artifact,
  AuditEvent,
  Citation,
  Claim,
  ChatMessage,
  ChatStreamEvent,
  EvidenceGraph,
  Experiment,
  ExperimentResult,
  Figure,
  Hypothesis,
  HypothesisStatus,
  IntegrityReport,
  PaperSection,
  Project,
  ProjectDashboard,
  ProjectDocument,
  RebuttalComment,
  ResearchState,
  ResearchTable,
  ResultAnalysis,
  Review,
  ReviewIssue,
  ReviewerMode,
  RevisionTask,
  StaleEntry,
  SubmissionCheck,
  UserOverride,
  Venue,
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // ignore
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  createProject: (payload: {
    name: string;
    research_topic: string;
    description: string;
    target_venue?: string | null;
  }) => request<Project>("/api/projects", { method: "POST", body: JSON.stringify(payload) }),

  listProjects: () => request<Project[]>("/api/projects"),

  getDashboard: (projectId: string) => request<ProjectDashboard>(`/api/projects/${projectId}`),

  deleteProject: (projectId: string) => request<void>(`/api/projects/${projectId}`, { method: "DELETE" }),

  uploadDocument: async (projectId: string, file: File): Promise<ProjectDocument> => {
    const form = new FormData();
    form.append("file", file);
    return request<ProjectDocument>(`/api/projects/${projectId}/documents`, {
      method: "POST",
      body: form,
    });
  },

  listDocuments: (projectId: string) => request<ProjectDocument[]>(`/api/projects/${projectId}/documents`),

  reprocessDocument: (projectId: string, documentId: string) =>
    request<ProjectDocument>(`/api/projects/${projectId}/documents/${documentId}/reprocess`, { method: "POST" }),

  listArtifacts: (projectId: string, type?: string) =>
    request<Artifact[]>(`/api/projects/${projectId}/artifacts${type ? `?type=${type}` : ""}`),

  getState: (projectId: string) => request<ResearchState>(`/api/projects/${projectId}/state`),

  analyzeDocument: (projectId: string, documentId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/documents/${documentId}/analyze`, {
      method: "POST",
    }),

  runLiteratureSurvey: (projectId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/literature-survey`, { method: "POST" }),

  runResearchGaps: (projectId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/research-gaps`, { method: "POST" }),

  runIdeaGeneration: (projectId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/ideas`, { method: "POST" }),

  selectIdea: (projectId: string, ideaIndex: number) =>
    request<ResearchState>(`/api/projects/${projectId}/ideas/select`, {
      method: "POST",
      body: JSON.stringify({ idea_index: ideaIndex }),
    }),

  getChatHistory: (projectId: string) => request<ChatMessage[]>(`/api/projects/${projectId}/chat`),

  // --- Phase 2: hypotheses ---
  runHypothesisGeneration: (projectId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/hypotheses`, { method: "POST" }),

  listHypotheses: (projectId: string) => request<Hypothesis[]>(`/api/projects/${projectId}/hypotheses`),

  reviewHypothesis: (
    projectId: string,
    hypothesisRef: string,
    payload: { status?: HypothesisStatus; statement?: string; motivation?: string; expected_outcome?: string }
  ) =>
    request<Hypothesis>(`/api/projects/${projectId}/hypotheses/${hypothesisRef}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  refineHypothesis: (projectId: string, hypothesisRef: string, feedback: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/hypotheses/${hypothesisRef}/refine`, {
      method: "POST",
      body: JSON.stringify({ feedback }),
    }),

  // --- Phase 2: methodology ---
  runMethodologyDesign: (projectId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/methodology`, { method: "POST" }),

  // --- Phase 2: experiments ---
  runExperimentPlanning: (projectId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/experiments`, { method: "POST" }),

  listExperiments: (projectId: string) => request<Experiment[]>(`/api/projects/${projectId}/experiments`),

  uploadExperimentResult: (projectId: string, experimentRef: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<ExperimentResult>(`/api/projects/${projectId}/experiments/${experimentRef}/results`, {
      method: "POST",
      body: form,
    });
  },

  listResults: (projectId: string, experimentRef?: string) =>
    request<ExperimentResult[]>(
      `/api/projects/${projectId}/results${experimentRef ? `?experiment_ref=${experimentRef}` : ""}`
    ),

  revalidateResult: (projectId: string, resultId: string) =>
    request<ExperimentResult>(`/api/projects/${projectId}/results/${resultId}/validate`, { method: "POST" }),

  // --- Phase 2: analysis ---
  runAnalysis: (projectId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/analysis`, { method: "POST" }),

  listAnalyses: (projectId: string) => request<ResultAnalysis[]>(`/api/projects/${projectId}/analysis`),

  // --- Phase 3: figures ---
  generateFigure: (projectId: string, experimentRef?: string) =>
    request<{ response: string }>(
      `/api/projects/${projectId}/figures${experimentRef ? `?experiment_ref=${experimentRef}` : ""}`,
      { method: "POST" }
    ),
  listFigures: (projectId: string) => request<Figure[]>(`/api/projects/${projectId}/figures`),
  figureImageUrl: (projectId: string, ref: string, format: "png" | "pdf" = "png") =>
    `${API_URL}/api/projects/${projectId}/figures/${ref}/image?format=${format}`,

  // --- Phase 3: tables ---
  generateTable: (projectId: string, tableType?: string) =>
    request<{ response: string }>(
      `/api/projects/${projectId}/tables${tableType ? `?table_type=${tableType}` : ""}`,
      { method: "POST" }
    ),
  listTables: (projectId: string) => request<ResearchTable[]>(`/api/projects/${projectId}/tables`),

  // --- Phase 3: paper ---
  generatePaperOutline: (projectId: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/paper/outline`, { method: "POST" }),
  listPaperSections: (projectId: string) => request<PaperSection[]>(`/api/projects/${projectId}/paper/sections`),
  writeSection: (projectId: string, sectionKey: string, instruction?: string) =>
    request<{ response: string }>(
      `/api/projects/${projectId}/paper/sections/${sectionKey}${instruction ? `?instruction=${encodeURIComponent(instruction)}` : ""}`,
      { method: "POST" }
    ),
  sectionHistory: (projectId: string, sectionKey: string) =>
    request<Artifact[]>(`/api/projects/${projectId}/paper/sections/${sectionKey}/history`),
  reviseSection: (projectId: string, sectionKey: string, taskRefs: string[]) =>
    request<{ response: string }>(`/api/projects/${projectId}/paper/sections/${sectionKey}/revise`, {
      method: "POST",
      body: JSON.stringify(taskRefs),
    }),
  buildDraft: (projectId: string) => request<Artifact>(`/api/projects/${projectId}/paper/draft`, { method: "POST" }),
  getLatestDraft: (projectId: string) => request<Artifact | null>(`/api/projects/${projectId}/paper/draft`),

  // --- Phase 3: claims ---
  extractClaims: (projectId: string, sectionKey: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/paper/claims?section_key=${sectionKey}`, { method: "POST" }),
  listClaims: (projectId: string, sectionKey?: string) =>
    request<Claim[]>(`/api/projects/${projectId}/claims${sectionKey ? `?section_key=${sectionKey}` : ""}`),

  // --- Phase 3: review / revision ---
  runReview: (projectId: string, reviewerMode: ReviewerMode) =>
    request<{ response: string }>(`/api/projects/${projectId}/reviews`, {
      method: "POST",
      body: JSON.stringify({ reviewer_mode: reviewerMode }),
    }),
  listReviews: (projectId: string) => request<Review[]>(`/api/projects/${projectId}/reviews`),
  listReviewIssues: (projectId: string, reviewRef: string) =>
    request<ReviewIssue[]>(`/api/projects/${projectId}/reviews/${reviewRef}/issues`),
  createRevisionTasks: (projectId: string, reviewRef: string) =>
    request<RevisionTask[]>(`/api/projects/${projectId}/reviews/${reviewRef}/revision-tasks`, { method: "POST" }),
  reReview: (projectId: string, reviewRef: string, issueRefs: string[]) =>
    request<{ response: string }>(`/api/projects/${projectId}/reviews/${reviewRef}/re-review`, {
      method: "POST",
      body: JSON.stringify({ issue_refs: issueRefs }),
    }),
  listRevisionTasks: (projectId: string) => request<RevisionTask[]>(`/api/projects/${projectId}/revision-tasks`),
  updateRevisionTaskStatus: (projectId: string, taskRef: string, status: string) =>
    request<RevisionTask>(`/api/projects/${projectId}/revision-tasks/${taskRef}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  // --- Phase 4: evidence graph ---
  getEvidenceGraph: (projectId: string) => request<EvidenceGraph>(`/api/projects/${projectId}/evidence`),
  getEvidenceNode: (projectId: string, nodeId: string, hops = 2) =>
    request<EvidenceGraph>(`/api/projects/${projectId}/evidence/${encodeURIComponent(nodeId)}?hops=${hops}`),

  // --- Phase 4: claim verification ---
  verifyClaim: (projectId: string, claimRef: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/claims/${claimRef}/verify`, { method: "POST" }),

  // --- Phase 4: artifact versions ---
  getArtifactVersions: (projectId: string, artifactId: string) =>
    request<Artifact[]>(`/api/projects/${projectId}/artifacts/${artifactId}/versions`),
  compareArtifactVersions: (projectId: string, artifactId: string, a: string, b: string) =>
    request<{ from_version: number; to_version: number; content_diff: string; source_references_added: string[]; source_references_removed: string[]; unchanged: boolean }>(
      `/api/projects/${projectId}/artifacts/${artifactId}/versions/compare?a=${a}&b=${b}`
    ),
  restoreArtifactVersion: (projectId: string, artifactId: string, targetVersionArtifactId: string) =>
    request<Artifact>(`/api/projects/${projectId}/artifacts/${artifactId}/versions/restore?target_version_artifact_id=${targetVersionArtifactId}`, {
      method: "POST",
    }),

  // --- Phase 4: staleness ---
  getStaleness: (projectId: string) => request<StaleEntry[]>(`/api/projects/${projectId}/staleness`),

  // --- Phase 4: venues ---
  listVenues: (projectId: string) => request<Venue[]>(`/api/projects/${projectId}/venues`),
  selectVenue: (projectId: string, targetVenue: string | null) =>
    request<Record<string, unknown>>(`/api/projects/${projectId}/venue`, {
      method: "POST",
      body: JSON.stringify({ target_venue: targetVenue }),
    }),

  // --- Phase 4: citations ---
  listCitations: (projectId: string) => request<Citation[]>(`/api/projects/${projectId}/citations`),
  createCitation: (projectId: string, payload: { paper?: string; authors?: string[]; year?: number | null; source_identifier?: string; relevant_passage?: string; source_document_id?: string | null }) =>
    request<Citation>(`/api/projects/${projectId}/citations`, { method: "POST", body: JSON.stringify(payload) }),
  verifyCitation: (projectId: string, ref: string) =>
    request<Citation>(`/api/projects/${projectId}/citations/${ref}/verify`, { method: "POST" }),

  // --- Phase 4: submission readiness / integrity ---
  runSubmissionCheck: (projectId: string, venue?: string | null) =>
    request<SubmissionCheck>(`/api/projects/${projectId}/submission-check`, {
      method: "POST",
      body: JSON.stringify({ venue: venue ?? null }),
    }),
  listSubmissionChecks: (projectId: string) => request<SubmissionCheck[]>(`/api/projects/${projectId}/submission-check`),
  getIntegrityReport: (projectId: string, venue?: string | null) =>
    request<IntegrityReport>(`/api/projects/${projectId}/integrity-report${venue ? `?venue=${encodeURIComponent(venue)}` : ""}`),

  // --- Phase 4: overrides ---
  createOverride: (projectId: string, targetType: string, targetRef: string, reason: string) =>
    request<UserOverride>(`/api/projects/${projectId}/overrides`, {
      method: "POST",
      body: JSON.stringify({ target_type: targetType, target_ref: targetRef, reason }),
    }),
  listOverrides: (projectId: string) => request<UserOverride[]>(`/api/projects/${projectId}/overrides`),

  // --- Phase 4: rebuttal ---
  listRebuttalComments: (projectId: string) => request<RebuttalComment[]>(`/api/projects/${projectId}/rebuttal-comments`),
  importRebuttalComment: (projectId: string, payload: { reviewer_label?: string; comment_id?: string; comment_text: string; linked_review_issue_ref?: string }) =>
    request<RebuttalComment>(`/api/projects/${projectId}/rebuttal-comments`, { method: "POST", body: JSON.stringify(payload) }),
  draftRebuttalResponse: (projectId: string, ref: string) =>
    request<{ response: string }>(`/api/projects/${projectId}/rebuttal-comments/${ref}/draft`, { method: "POST" }),
  updateRebuttalStatus: (projectId: string, ref: string, status: string) =>
    request<RebuttalComment>(`/api/projects/${projectId}/rebuttal-comments/${ref}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  // --- Phase 4: audit log ---
  getAuditLog: (projectId: string) => request<AuditEvent[]>(`/api/projects/${projectId}/audit-log`),
};

export async function* streamChat(
  projectId: string,
  message: string,
  signal?: AbortSignal
): AsyncGenerator<ChatStreamEvent> {
  const res = await fetch(`${API_URL}/api/projects/${projectId}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new ApiError(res.status, res.statusText);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex: number;
    while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
      const rawEvent = buffer.slice(0, sepIndex);
      buffer = buffer.slice(sepIndex + 2);
      const line = rawEvent.split("\n").find((l) => l.startsWith("data: "));
      if (!line) continue;
      try {
        yield JSON.parse(line.slice("data: ".length)) as ChatStreamEvent;
      } catch {
        // ignore malformed chunk
      }
    }
  }
}
