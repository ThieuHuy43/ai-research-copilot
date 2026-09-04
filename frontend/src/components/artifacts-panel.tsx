"use client";

import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api } from "@/lib/api";
import type { Artifact, ArtifactType, ProjectDashboard, ResearchIdea } from "@/lib/types";
import type { Phase2State, Phase3State, Phase4State } from "@/app/projects/[id]/page";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { IdeaBoard } from "@/components/idea-board";
import { HypothesisBoard } from "@/components/hypothesis-board";
import { AnalysisPanel } from "@/components/analysis-panel";
import { FigureBoard } from "@/components/figure-board";
import { PaperEditor } from "@/components/paper-editor";
import { ReviewBoard } from "@/components/review-board";
import { IntegrityPanel } from "@/components/integrity-panel";
import { RebuttalPanel } from "@/components/rebuttal-panel";
import { VersionHistory } from "@/components/version-history";

const TYPE_LABEL: Record<ArtifactType, string> = {
  paper_analysis: "Paper Analysis",
  literature_survey: "Literature Survey",
  research_gap: "Research Gaps",
  research_ideas: "Research Ideas",
  selected_research_idea: "Selected Idea",
  methodology: "Methodology",
  experiment_plan: "Experiment Plan",
  result_analysis: "Result Analysis",
  experiment_recommendation: "Recommended Experiments",
  paper_outline: "Paper Outline",
  paper_section: "Paper Section",
  paper_draft: "Paper Draft",
  figure_code: "Figure Code",
  figure_caption: "Figure Caption",
  figure_interpretation: "Figure Interpretation",
  table: "Table",
  review: "Review Report",
};

export function ArtifactsPanel({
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
  const [selected, setSelected] = useState<Artifact | null>(null);
  const { artifacts, research_state } = dashboard;
  const selectedIdeaTitle = research_state.selected_idea?.idea;

  const grouped = artifacts.reduce<Record<string, Artifact[]>>((acc, a) => {
    (acc[a.type] ??= []).push(a);
    return acc;
  }, {});

  return (
    <div className="flex flex-col gap-4 p-4">
      <Tabs defaultValue="artifacts">
        <TabsList className="w-full justify-start overflow-x-auto [&>*]:shrink-0">
          <TabsTrigger value="artifacts" className="flex-none">
            Artifacts
          </TabsTrigger>
          <TabsTrigger value="hypotheses" className="flex-none">
            Hypotheses
            {phase2.hypotheses.length > 0 && (
              <Badge variant="secondary" className="ml-1 text-[9px]">
                {phase2.hypotheses.length}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="analysis" className="flex-none">
            Analysis
          </TabsTrigger>
          <TabsTrigger value="figures" className="flex-none">
            Figures
            {phase3.figures.length > 0 && (
              <Badge variant="secondary" className="ml-1 text-[9px]">
                {phase3.figures.length}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="paper" className="flex-none">
            Paper
          </TabsTrigger>
          <TabsTrigger value="review" className="flex-none">
            Review
            {phase3.revisionTasks.some((t) => t.status === "open") && (
              <Badge variant="destructive" className="ml-1 text-[9px]">
                {phase3.revisionTasks.filter((t) => t.status === "open").length}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="integrity" className="flex-none">
            Integrity
            {phase4.integrityReport && phase4.integrityReport.blockers.length > 0 && (
              <Badge variant="destructive" className="ml-1 text-[9px]">
                {phase4.integrityReport.blockers.length}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="rebuttal" className="flex-none">
            Rebuttal
            {phase4.rebuttalComments.length > 0 && (
              <Badge variant="secondary" className="ml-1 text-[9px]">
                {phase4.rebuttalComments.length}
              </Badge>
            )}
          </TabsTrigger>
        </TabsList>

        <TabsContent value="artifacts" className="mt-4 flex flex-col gap-6">
          {artifacts.length === 0 && (
            <p className="text-xs text-muted-foreground">
              No artifacts yet. Run a workflow action on the left to generate one.
            </p>
          )}

          {(Object.keys(TYPE_LABEL) as ArtifactType[]).map((type) => {
            const items = grouped[type];
            if (!items || items.length === 0) return null;
            return (
              <section key={type}>
                <h3 className="mb-2 text-xs font-medium text-muted-foreground">{TYPE_LABEL[type]}</h3>
                <div className="flex flex-col gap-2">
                  {items.map((artifact) => (
                    <button
                      key={artifact.id}
                      onClick={() => setSelected(artifact)}
                      aria-label={`Open artifact: ${artifact.title}`}
                      className="rounded border p-2 text-left text-xs transition-colors hover:border-foreground/40"
                    >
                      <p className="line-clamp-2 font-medium">{artifact.title}</p>
                      <p className="mt-1 text-[10px] text-muted-foreground">
                        {new Date(artifact.created_at).toLocaleString()}
                      </p>
                      {artifact.source_references.length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {artifact.source_references.slice(0, 3).map((ref) => (
                            <Badge key={ref} variant="outline" className="text-[9px]">
                              {ref}
                            </Badge>
                          ))}
                        </div>
                      )}
                    </button>
                  ))}
                </div>
              </section>
            );
          })}
        </TabsContent>

        <TabsContent value="hypotheses" className="mt-4">
          <HypothesisBoard projectId={projectId} hypotheses={phase2.hypotheses} onChanged={onChanged} />
        </TabsContent>

        <TabsContent value="analysis" className="mt-4">
          <AnalysisPanel analyses={phase2.analyses} />
        </TabsContent>

        <TabsContent value="figures" className="mt-4">
          <FigureBoard projectId={projectId} figures={phase3.figures} onChanged={onChanged} />
        </TabsContent>

        <TabsContent value="paper" className="mt-4">
          <PaperEditor projectId={projectId} sections={phase3.sections} claims={phase3.claims} onChanged={onChanged} />
        </TabsContent>

        <TabsContent value="review" className="mt-4">
          <ReviewBoard
            projectId={projectId}
            reviews={phase3.reviews}
            reviewIssues={phase3.reviewIssues}
            revisionTasks={phase3.revisionTasks}
            onChanged={onChanged}
          />
        </TabsContent>

        <TabsContent value="integrity" className="mt-4">
          <IntegrityPanel
            projectId={projectId}
            integrityReport={phase4.integrityReport}
            overrides={phase4.overrides}
            claims={phase3.claims}
            auditLog={phase4.auditLog}
            onChanged={onChanged}
          />
        </TabsContent>

        <TabsContent value="rebuttal" className="mt-4">
          <RebuttalPanel projectId={projectId} comments={phase4.rebuttalComments} onChanged={onChanged} />
        </TabsContent>
      </Tabs>

      <Dialog open={selected !== null} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-h-[85vh] w-full sm:max-w-3xl overflow-y-auto">
          {selected && (
            <>
              <DialogHeader>
                <DialogTitle>{selected.title}</DialogTitle>
              </DialogHeader>
              <ArtifactBody
                artifact={selected}
                projectId={projectId}
                selectedIdeaTitle={selectedIdeaTitle}
                onIdeaSelected={() => {
                  onChanged();
                  setSelected(null);
                }}
                onRestored={() => {
                  onChanged();
                  setSelected(null);
                }}
              />
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function ArtifactBody({
  artifact,
  projectId,
  selectedIdeaTitle,
  onIdeaSelected,
  onRestored,
}: {
  artifact: Artifact;
  projectId: string;
  selectedIdeaTitle?: string;
  onIdeaSelected: () => void;
  onRestored: () => void;
}) {
  const [versions, setVersions] = useState<Artifact[]>([]);

  useEffect(() => {
    setVersions([]);
    api.getArtifactVersions(projectId, artifact.id).then(setVersions).catch(() => setVersions([]));
  }, [projectId, artifact.id]);

  if (artifact.type === "research_ideas") {
    let ideas: ResearchIdea[] = [];
    try {
      ideas = JSON.parse(artifact.content);
    } catch {
      return <pre className="whitespace-pre-wrap text-xs">{artifact.content}</pre>;
    }
    return (
      <IdeaBoard
        ideas={ideas}
        projectId={projectId}
        selectedIdeaTitle={selectedIdeaTitle}
        onSelected={onIdeaSelected}
      />
    );
  }

  return (
    <div>
      <div className="prose prose-sm dark:prose-invert max-w-none">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{artifact.content}</ReactMarkdown>
      </div>
      <VersionHistory projectId={projectId} artifactId={artifact.id} versions={versions} onRestored={onRestored} />
    </div>
  );
}
