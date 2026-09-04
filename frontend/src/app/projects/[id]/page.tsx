"use client";

import { use, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import type {
  AuditEvent,
  Citation,
  Claim,
  Experiment,
  Figure,
  Hypothesis,
  IntegrityReport,
  PaperSection,
  ProjectDashboard,
  RebuttalComment,
  ResearchTable,
  ResultAnalysis,
  Review,
  ReviewIssue,
  RevisionTask,
  SubmissionCheck,
  UserOverride,
  Venue,
} from "@/lib/types";
import { WorkflowPanel } from "@/components/workflow-panel";
import { ChatPanel } from "@/components/chat-panel";
import { ArtifactsPanel } from "@/components/artifacts-panel";
import { Alert, AlertDescription } from "@/components/ui/alert";

const ACTIVE_STATUSES = new Set(["uploaded", "processing"]);

export interface Phase2State {
  hypotheses: Hypothesis[];
  experiments: Experiment[];
  analyses: ResultAnalysis[];
}

export interface Phase3State {
  figures: Figure[];
  tables: ResearchTable[];
  sections: PaperSection[];
  claims: Claim[];
  reviews: Review[];
  reviewIssues: Record<string, ReviewIssue[]>;
  revisionTasks: RevisionTask[];
}

export interface Phase4State {
  venues: Venue[];
  citations: Citation[];
  submissionChecks: SubmissionCheck[];
  overrides: UserOverride[];
  rebuttalComments: RebuttalComment[];
  auditLog: AuditEvent[];
  integrityReport: IntegrityReport | null;
}

export default function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id: projectId } = use(params);
  const [dashboard, setDashboard] = useState<ProjectDashboard | null>(null);
  const [phase2, setPhase2] = useState<Phase2State>({ hypotheses: [], experiments: [], analyses: [] });
  const [phase3, setPhase3] = useState<Phase3State>({
    figures: [], tables: [], sections: [], claims: [], reviews: [], reviewIssues: {}, revisionTasks: [],
  });
  const [phase4, setPhase4] = useState<Phase4State>({
    venues: [], citations: [], submissionChecks: [], overrides: [], rebuttalComments: [], auditLog: [], integrityReport: null,
  });
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [
        data, hypotheses, experiments, analyses, figures, tables, sections, claims, reviews, revisionTasks,
        venues, citations, submissionChecks, overrides, rebuttalComments, auditLog, integrityReport,
      ] = await Promise.all([
          api.getDashboard(projectId),
          api.listHypotheses(projectId),
          api.listExperiments(projectId),
          api.listAnalyses(projectId),
          api.listFigures(projectId),
          api.listTables(projectId),
          api.listPaperSections(projectId),
          api.listClaims(projectId),
          api.listReviews(projectId),
          api.listRevisionTasks(projectId),
          api.listVenues(projectId),
          api.listCitations(projectId),
          api.listSubmissionChecks(projectId),
          api.listOverrides(projectId),
          api.listRebuttalComments(projectId),
          api.getAuditLog(projectId),
          api.getIntegrityReport(projectId),
        ]);
      const reviewIssues: Record<string, ReviewIssue[]> = {};
      await Promise.all(
        reviews.map(async (r) => {
          reviewIssues[r.ref] = await api.listReviewIssues(projectId, r.ref);
        })
      );
      setDashboard(data);
      setPhase2({ hypotheses, experiments, analyses });
      setPhase3({ figures, tables, sections, claims, reviews, reviewIssues, revisionTasks });
      setPhase4({ venues, citations, submissionChecks, overrides, rebuttalComments, auditLog, integrityReport });
      setError(null);
      return data;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to load project");
      return null;
    }
  }, [projectId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    const hasActiveDocs = dashboard?.documents.some((d) => ACTIVE_STATUSES.has(d.processing_status));
    if (hasActiveDocs && !pollRef.current) {
      pollRef.current = setInterval(refresh, 3000);
    }
    if (!hasActiveDocs && pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
    return () => {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [dashboard, refresh]);

  if (error) {
    return (
      <div className="mx-auto w-full max-w-2xl p-10">
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
        <Link href="/" className="mt-4 inline-block text-sm underline">
          Back to projects
        </Link>
      </div>
    );
  }

  if (!dashboard) {
    return <div className="p-10 text-sm text-muted-foreground">Loading project...</div>;
  }

  return (
    <div className="flex h-screen flex-col">
      <header className="flex shrink-0 items-center justify-between border-b px-6 py-3">
        <div className="flex items-center gap-3">
          <Link href="/" className="text-sm text-muted-foreground hover:underline">
            Projects
          </Link>
          <span className="text-muted-foreground">/</span>
          <h1 className="font-semibold">{dashboard.project.name}</h1>
        </div>
        <div className="text-xs text-muted-foreground">
          Stage: <span className="font-medium text-foreground">{dashboard.research_state.current_stage}</span>
        </div>
      </header>

      <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[300px_1fr_360px]">
        <div className="min-h-0 overflow-y-auto border-b lg:border-b-0 lg:border-r">
          <WorkflowPanel projectId={projectId} dashboard={dashboard} phase2={phase2} phase3={phase3} phase4={phase4} onChanged={refresh} />
        </div>
        <div className="min-h-0">
          <ChatPanel projectId={projectId} />
        </div>
        <div className="min-h-0 overflow-y-auto border-t lg:border-t-0 lg:border-l">
          <ArtifactsPanel projectId={projectId} dashboard={dashboard} phase2={phase2} phase3={phase3} phase4={phase4} onChanged={refresh} />
        </div>
      </div>
    </div>
  );
}
