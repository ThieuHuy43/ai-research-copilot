"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Hypothesis } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";

const STATUS_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  draft: "outline",
  reviewed: "secondary",
  approved: "default",
  rejected: "destructive",
  tested: "secondary",
  supported: "default",
  partially_supported: "secondary",
  not_supported: "destructive",
  inconclusive: "outline",
  insufficient_evidence: "outline",
};

export function HypothesisBoard({
  projectId,
  hypotheses,
  onChanged,
}: {
  projectId: string;
  hypotheses: Hypothesis[];
  onChanged: () => void;
}) {
  if (hypotheses.length === 0) {
    return <p className="text-xs text-muted-foreground">No hypotheses yet.</p>;
  }
  return (
    <div className="flex flex-col gap-3">
      {hypotheses.map((h) => (
        <HypothesisCard key={h.id} projectId={projectId} hypothesis={h} onChanged={onChanged} />
      ))}
    </div>
  );
}

function HypothesisCard({
  projectId,
  hypothesis,
  onChanged,
}: {
  projectId: string;
  hypothesis: Hypothesis;
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showRefine, setShowRefine] = useState(false);
  const [feedback, setFeedback] = useState("");

  const review = async (status: "approved" | "rejected") => {
    setBusy(true);
    setError(null);
    try {
      await api.reviewHypothesis(projectId, hypothesis.ref, { status });
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to update hypothesis");
    } finally {
      setBusy(false);
    }
  };

  const submitRefine = async () => {
    if (!feedback.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api.refineHypothesis(projectId, hypothesis.ref, feedback);
      setFeedback("");
      setShowRefine(false);
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to refine hypothesis");
    } finally {
      setBusy(false);
    }
  };

  const locked = hypothesis.status === "approved" || hypothesis.status === "rejected";

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-2 space-y-0">
        <CardTitle className="text-sm">{hypothesis.ref}</CardTitle>
        <Badge variant={STATUS_VARIANT[hypothesis.status] ?? "outline"}>{hypothesis.status}</Badge>
      </CardHeader>
      <CardContent className="space-y-2 text-xs">
        <p className="text-sm">{hypothesis.statement}</p>
        {hypothesis.motivation && (
          <div>
            <p className="font-medium text-muted-foreground">Motivation</p>
            <p>{hypothesis.motivation}</p>
          </div>
        )}
        {hypothesis.testability_notes && (
          <div>
            <p className="font-medium text-muted-foreground">Testability</p>
            <p>{hypothesis.testability_notes}</p>
          </div>
        )}
        {hypothesis.source?.based_on && hypothesis.source.based_on.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {hypothesis.source.based_on.map((ref) => (
              <Badge key={ref} variant="outline" className="text-[9px]">
                {ref}
              </Badge>
            ))}
          </div>
        )}

        <div className="flex flex-wrap gap-2 pt-1">
          {!locked && (
            <>
              <Button size="sm" variant="default" disabled={busy} onClick={() => review("approved")}>
                Approve
              </Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => review("rejected")}>
                Reject
              </Button>
            </>
          )}
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setShowRefine((v) => !v)}>
            Ask Agent to Refine
          </Button>
        </div>

        {showRefine && (
          <div className="flex flex-col gap-2 pt-1">
            <Textarea
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder="What should the agent change about this hypothesis?"
              className="text-xs"
              rows={2}
            />
            <Button size="sm" disabled={busy || !feedback.trim()} onClick={submitRefine}>
              {busy ? "Refining..." : "Submit"}
            </Button>
          </div>
        )}

        {error && <p className="text-destructive">{error}</p>}
      </CardContent>
    </Card>
  );
}
