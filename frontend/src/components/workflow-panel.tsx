"use client";

import { useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { ProjectDashboard, ResearchStage } from "@/lib/types";
import type { Phase2State, Phase3State, Phase4State } from "@/app/projects/[id]/page";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const STAGES: { key: ResearchStage; label: string }[] = [
  { key: "document_analysis", label: "Documents" },
  { key: "literature_survey", label: "Survey" },
  { key: "research_gap", label: "Gaps" },
  { key: "idea_generation", label: "Ideas" },
  { key: "idea_selected", label: "Selected" },
  { key: "hypotheses", label: "Hypotheses" },
  { key: "methodology", label: "Methodology" },
  { key: "experiments", label: "Experiments" },
  { key: "results", label: "Results" },
  { key: "analysis", label: "Analysis" },
  { key: "figures", label: "Figures" },
  { key: "writing", label: "Writing" },
  { key: "review", label: "Review" },
  { key: "revision", label: "Revision" },
  { key: "integrity", label: "Integrity" },
  { key: "venue_review", label: "Venue Review" },
  { key: "submission", label: "Submission" },
];

const STATUS_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  uploaded: "secondary",
  processing: "secondary",
  processed: "default",
  failed: "destructive",
  planned: "outline",
  results_uploaded: "secondary",
  analyzed: "default",
};

export function WorkflowPanel({
  projectId,
  dashboard,
  phase2,
  phase3,
  phase4,
  onChanged,
}: {
  projectId: string;
  dashboard: ProjectDashboard;
  phase2: Phase2State;
  phase3: Phase3State;
  phase4: Phase4State;
  onChanged: () => void;
}) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const resultInputRefs = useRef<Record<string, HTMLInputElement | null>>({});
  const [uploading, setUploading] = useState(false);
  const [runningAction, setRunningAction] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const { documents, research_state: state, project } = dashboard;
  const { hypotheses, experiments, analyses } = phase2;
  const { sections, reviews, revisionTasks, claims } = phase3;
  const { venues } = phase4;
  const processedCount = documents.filter((d) => d.processing_status === "processed").length;
  const stageIndex = STAGES.findIndex((s) => s.key === state.current_stage);
  const hasSelectedIdea = state.selected_idea !== null;
  const hasHypotheses = hypotheses.length > 0;
  const hasExperiments = experiments.length > 0;
  const hasUploadedResults = experiments.some((e) => e.status !== "planned" && e.status !== "awaiting_results");
  const hasAnalyses = analyses.length > 0;
  const hasSections = sections.length > 0;
  const hasDraftedSection = sections.some((s) => s.latest_artifact_id !== null);
  const latestReview = reviews[0];
  const hasOpenRevisionTasks = revisionTasks.some((t) => t.status === "open");

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setUploading(true);
    setActionError(null);
    try {
      for (const file of Array.from(files)) {
        await api.uploadDocument(projectId, file);
      }
      onChanged();
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : "Upload failed");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleResultUpload = async (experimentRef: string, files: FileList | null) => {
    if (!files || files.length === 0) return;
    setActionError(null);
    setRunningAction(`upload-${experimentRef}`);
    try {
      await api.uploadExperimentResult(projectId, experimentRef, files[0]);
      onChanged();
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : "Result upload failed");
    } finally {
      setRunningAction(null);
      const input = resultInputRefs.current[experimentRef];
      if (input) input.value = "";
    }
  };

  const runAction = async (key: string, fn: () => Promise<unknown>) => {
    setRunningAction(key);
    setActionError(null);
    try {
      await fn();
      onChanged();
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : "Action failed");
    } finally {
      setRunningAction(null);
    }
  };

  return (
    <div className="flex flex-col gap-6 p-4">
      <section>
        <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Workflow</h2>
        <div className="flex flex-col gap-1">
          {STAGES.map((s, i) => (
            <div
              key={s.key}
              className={`rounded px-2 py-1 text-sm ${
                i === stageIndex
                  ? "bg-foreground text-background font-medium"
                  : i < stageIndex
                    ? "text-muted-foreground line-through"
                    : "text-muted-foreground"
              }`}
            >
              {s.label}
            </div>
          ))}
        </div>
      </section>

      <Separator />

      <section>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Documents</h2>
          <Button
            size="sm"
            variant="outline"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
          >
            {uploading ? "Uploading..." : "Upload"}
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.docx,.txt,.md"
            className="hidden"
            onChange={(e) => handleFiles(e.target.files)}
          />
        </div>

        {documents.length === 0 && (
          <p className="text-xs text-muted-foreground">No documents uploaded yet.</p>
        )}

        <div className="flex flex-col gap-2">
          {documents.map((doc) => (
            <div key={doc.id} className="rounded border p-2">
              <div className="flex items-start justify-between gap-2">
                <p className="line-clamp-2 text-xs font-medium">{doc.filename}</p>
                <Badge variant={STATUS_VARIANT[doc.processing_status]} className="shrink-0 text-[10px]">
                  {doc.processing_status}
                </Badge>
              </div>
              {doc.processing_status === "processing" && <Progress value={60} className="mt-2 h-1" />}
              {doc.processing_status === "failed" && doc.error_message && (
                <p className="mt-1 text-[11px] text-destructive">{doc.error_message}</p>
              )}
              {doc.processing_status === "processed" && (
                <Button
                  size="sm"
                  variant="ghost"
                  className="mt-1 h-6 px-2 text-[11px]"
                  disabled={runningAction === `analyze-${doc.id}`}
                  onClick={() => runAction(`analyze-${doc.id}`, () => api.analyzeDocument(projectId, doc.id))}
                >
                  {runningAction === `analyze-${doc.id}` ? "Analyzing..." : "Analyze paper"}
                </Button>
              )}
            </div>
          ))}
        </div>
      </section>

      <Separator />

      <section className="flex flex-col gap-2">
        <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          Research Actions
        </h2>
        <Button
          variant="secondary"
          disabled={processedCount === 0 || runningAction !== null}
          onClick={() => runAction("survey", () => api.runLiteratureSurvey(projectId))}
        >
          {runningAction === "survey" ? "Running survey..." : "Run Literature Survey"}
        </Button>
        <Button
          variant="secondary"
          disabled={processedCount === 0 || runningAction !== null}
          onClick={() => runAction("gaps", () => api.runResearchGaps(projectId))}
        >
          {runningAction === "gaps" ? "Finding gaps..." : "Identify Research Gaps"}
        </Button>
        <Button
          variant="secondary"
          disabled={processedCount === 0 || runningAction !== null}
          onClick={() => runAction("ideas", () => api.runIdeaGeneration(projectId))}
        >
          {runningAction === "ideas" ? "Generating ideas..." : "Generate Research Ideas"}
        </Button>
        {actionError && <p className="text-xs text-destructive">{actionError}</p>}
        {processedCount === 0 && (
          <p className="text-[11px] text-muted-foreground">Upload and wait for at least one processed document.</p>
        )}
      </section>

      {state.selected_idea && (
        <>
          <Separator />
          <section>
            <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Selected Idea
            </h2>
            <p className="text-sm font-medium">{state.selected_idea.idea}</p>
          </section>
        </>
      )}

      <Separator />

      <section className="flex flex-col gap-2">
        <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          Hypothesis &amp; Method
        </h2>
        <Button
          variant="secondary"
          disabled={!hasSelectedIdea || runningAction !== null}
          onClick={() => runAction("hypotheses", () => api.runHypothesisGeneration(projectId))}
        >
          {runningAction === "hypotheses" ? "Generating hypotheses..." : "Generate Hypotheses"}
        </Button>
        <Button
          variant="secondary"
          disabled={!hasSelectedIdea || runningAction !== null}
          onClick={() => runAction("methodology", () => api.runMethodologyDesign(projectId))}
        >
          {runningAction === "methodology" ? "Designing methodology..." : "Generate Methodology"}
        </Button>
        <Button
          variant="secondary"
          disabled={!hasHypotheses || runningAction !== null}
          onClick={() => runAction("experiments", () => api.runExperimentPlanning(projectId))}
        >
          {runningAction === "experiments" ? "Planning experiments..." : "Generate Experiment Plan"}
        </Button>
        {!hasSelectedIdea && (
          <p className="text-[11px] text-muted-foreground">Select a research idea first.</p>
        )}
      </section>

      {hasExperiments && (
        <>
          <Separator />
          <section>
            <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Experiments
            </h2>
            <div className="flex flex-col gap-2">
              {experiments.map((exp) => (
                <div key={exp.id} className="rounded border p-2">
                  <div className="flex items-start justify-between gap-2">
                    <p className="line-clamp-2 text-xs font-medium">
                      {exp.ref}: {exp.title}
                    </p>
                    <Badge variant={STATUS_VARIANT[exp.status] ?? "outline"} className="shrink-0 text-[10px]">
                      {exp.status}
                    </Badge>
                  </div>
                  {exp.hypothesis_refs.length > 0 && (
                    <p className="mt-1 text-[10px] text-muted-foreground">tests {exp.hypothesis_refs.join(", ")}</p>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    className="mt-1 h-6 px-2 text-[11px]"
                    disabled={runningAction === `upload-${exp.ref}`}
                    onClick={() => resultInputRefs.current[exp.ref]?.click()}
                  >
                    {runningAction === `upload-${exp.ref}` ? "Uploading..." : "Upload Results"}
                  </Button>
                  <input
                    ref={(el) => {
                      resultInputRefs.current[exp.ref] = el;
                    }}
                    type="file"
                    accept=".csv,.xlsx,.json,.txt,.md"
                    className="hidden"
                    onChange={(e) => handleResultUpload(exp.ref, e.target.files)}
                  />
                </div>
              ))}
            </div>
          </section>
        </>
      )}

      {hasExperiments && (
        <>
          <Separator />
          <section className="flex flex-col gap-2">
            <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Results &amp; Analysis
            </h2>
            <Button
              variant="secondary"
              disabled={!hasUploadedResults || runningAction !== null}
              onClick={() => runAction("analysis", () => api.runAnalysis(projectId))}
            >
              {runningAction === "analysis" ? "Analyzing results..." : "Analyze Results"}
            </Button>
            {!hasUploadedResults && (
              <p className="text-[11px] text-muted-foreground">Upload results for at least one experiment first.</p>
            )}
          </section>
        </>
      )}

      {hasAnalyses && (
        <>
          <Separator />
          <section className="flex flex-col gap-2">
            <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Figures &amp; Tables
            </h2>
            <Button
              variant="secondary"
              disabled={runningAction !== null}
              onClick={() => runAction("figure", () => api.generateFigure(projectId))}
            >
              {runningAction === "figure" ? "Planning figure..." : "Generate Figure"}
            </Button>
            <Button
              variant="secondary"
              disabled={runningAction !== null}
              onClick={() => runAction("table", () => api.generateTable(projectId))}
            >
              {runningAction === "table" ? "Building table..." : "Generate Table"}
            </Button>
          </section>

          <Separator />
          <section className="flex flex-col gap-2">
            <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Writing</h2>
            <Button
              variant="secondary"
              disabled={runningAction !== null}
              onClick={() => runAction("outline", () => api.generatePaperOutline(projectId))}
            >
              {runningAction === "outline" ? "Outlining..." : hasSections ? "Regenerate Outline" : "Generate Paper Outline"}
            </Button>
            {!hasSections && (
              <p className="text-[11px] text-muted-foreground">See the Paper tab to write individual sections.</p>
            )}
          </section>

          <Separator />
          <section className="flex flex-col gap-2">
            <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Review</h2>
            <Button
              variant="secondary"
              disabled={!hasDraftedSection || runningAction !== null}
              onClick={() => runAction("review", () => api.runReview(projectId, "conference"))}
            >
              {runningAction === "review" ? "Reviewing..." : "Run Review"}
            </Button>
            {!hasDraftedSection && (
              <p className="text-[11px] text-muted-foreground">Write at least one paper section first.</p>
            )}
            {latestReview && hasOpenRevisionTasks && (
              <p className="text-[11px] text-muted-foreground">
                Open revision tasks pending - see the Review tab.
              </p>
            )}
          </section>

          <Separator />
          <section className="flex flex-col gap-2">
            <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Venue &amp; Integrity
            </h2>
            <Select
              value={project.target_venue ?? "__none__"}
              onValueChange={(v) => runAction("venue", () => api.selectVenue(projectId, v === "__none__" ? null : v))}
            >
              <SelectTrigger size="sm" className="text-xs w-full">
                <SelectValue placeholder="No venue selected" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__none__">No venue selected</SelectItem>
                {venues.map((v) => (
                  <SelectItem key={v.key} value={v.display_name}>
                    {v.display_name} {v.writing_skill ? "" : "(generic)"}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              variant="secondary"
              disabled={claims.length === 0 || runningAction !== null}
              onClick={() => runAction("verify-claims", async () => {
                for (const c of claims) {
                  await api.verifyClaim(projectId, c.ref);
                }
              })}
            >
              {runningAction === "verify-claims" ? "Verifying claims..." : "Verify All Claims"}
            </Button>
            <Button
              variant="secondary"
              disabled={runningAction !== null}
              onClick={() => runAction("submission-check", () => api.runSubmissionCheck(projectId, project.target_venue))}
            >
              {runningAction === "submission-check" ? "Checking..." : "Check Submission Readiness"}
            </Button>
            {claims.length === 0 && (
              <p className="text-[11px] text-muted-foreground">Extract claims from a paper section first (Paper tab).</p>
            )}
          </section>
        </>
      )}
    </div>
  );
}
