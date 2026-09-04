"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Review, ReviewerMode, ReviewIssue, RevisionTask } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const SEVERITY_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  critical: "destructive",
  major: "destructive",
  moderate: "secondary",
  minor: "outline",
  suggestion: "outline",
};

const REVIEWER_MODES: ReviewerMode[] = ["friendly", "strict", "conference", "adversarial"];

export function ReviewBoard({
  projectId,
  reviews,
  reviewIssues,
  revisionTasks,
  onChanged,
}: {
  projectId: string;
  reviews: Review[];
  reviewIssues: Record<string, ReviewIssue[]>;
  revisionTasks: RevisionTask[];
  onChanged: () => void;
}) {
  const [mode, setMode] = useState<ReviewerMode>("conference");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (key: string, fn: () => Promise<unknown>) => {
    setBusy(key);
    setError(null);
    try {
      await fn();
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Action failed");
    } finally {
      setBusy(null);
    }
  };

  const latest = reviews[0];
  const latestIssues = latest ? reviewIssues[latest.ref] ?? [] : [];
  const openIssues = latestIssues.filter((i) => i.status === "open");

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <Select value={mode} onValueChange={(v) => setMode(v as ReviewerMode)}>
          <SelectTrigger size="sm" className="text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {REVIEWER_MODES.map((m) => (
              <SelectItem key={m} value={m}>
                {m}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button size="sm" disabled={busy !== null} onClick={() => run("review", () => api.runReview(projectId, mode))}>
          {busy === "review" ? "Reviewing..." : "Run Review"}
        </Button>
      </div>
      {error && <p className="text-xs text-destructive">{error}</p>}

      {!latest && <p className="text-xs text-muted-foreground">No review yet.</p>}

      {latest && (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center justify-between text-xs">
                <span>{latest.ref} ({latest.reviewer_mode})</span>
                <Badge variant="outline" className="text-[9px]">{latestIssues.length} issue(s)</Badge>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {latest.summary && <p>{latest.summary}</p>}
              {latest.strengths.length > 0 && (
                <div>
                  <p className="font-medium text-muted-foreground">Strengths</p>
                  <ul className="list-disc pl-4">
                    {latest.strengths.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                </div>
              )}
              {latest.overall_assessment && (
                <div>
                  <p className="font-medium text-muted-foreground">Overall Assessment</p>
                  <p>{latest.overall_assessment}</p>
                </div>
              )}
            </CardContent>
          </Card>

          <div className="flex flex-col gap-2">
            {latestIssues.map((issue) => (
              <div key={issue.id} className="rounded border p-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <Badge variant={SEVERITY_VARIANT[issue.severity] ?? "outline"} className="text-[9px]">
                    {issue.severity}
                  </Badge>
                  <span className="text-[10px] text-muted-foreground">{issue.ref} · {issue.type} · {issue.status}</span>
                </div>
                <p className="mt-1">{issue.description}</p>
                {issue.recommended_action && (
                  <p className="mt-1 text-muted-foreground">Recommended: {issue.recommended_action}</p>
                )}
                {issue.affected_ref && (
                  <Badge variant="outline" className="mt-1 text-[9px]">
                    {issue.affected_ref}
                  </Badge>
                )}
              </div>
            ))}
          </div>

          {openIssues.length > 0 && (
            <Button
              size="sm"
              variant="secondary"
              disabled={busy !== null}
              onClick={() => run("tasks", () => api.createRevisionTasks(projectId, latest.ref))}
            >
              {busy === "tasks" ? "Creating..." : `Create Revision Tasks (${openIssues.length} open issue(s))`}
            </Button>
          )}
        </>
      )}

      {revisionTasks.length > 0 && (
        <div>
          <h3 className="mb-1 text-[11px] font-medium text-muted-foreground">Revision Tasks</h3>
          <div className="flex flex-col gap-2">
            {revisionTasks.map((t) => (
              <div key={t.id} className="rounded border p-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{t.ref}</span>
                  <Badge variant="outline" className="text-[9px]">
                    {t.priority} · {t.routed_to} · {t.status}
                  </Badge>
                </div>
                <p className="mt-1">{t.recommended_action}</p>
                {t.routed_to === "writing" && t.affected_ref.startsWith("section:") && t.status === "open" && (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="mt-1 h-6 px-2 text-[10px]"
                    disabled={busy !== null}
                    onClick={() =>
                      run(`revise-${t.ref}`, () =>
                        api.reviseSection(projectId, t.affected_ref.replace("section:", ""), [t.ref])
                      )
                    }
                  >
                    {busy === `revise-${t.ref}` ? "Revising..." : "Revise Section"}
                  </Button>
                )}
                {latest && (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="mt-1 ml-1 h-6 px-2 text-[10px]"
                    disabled={busy !== null}
                    onClick={() =>
                      run(`rereview-${t.ref}`, () => api.reReview(projectId, latest.ref, [t.review_issue_ref]))
                    }
                  >
                    {busy === `rereview-${t.ref}` ? "Re-reviewing..." : "Re-review"}
                  </Button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
