"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { RebuttalComment } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

const STATUS_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  draft: "outline",
  reviewed: "secondary",
  approved: "default",
  implemented: "default",
};

export function RebuttalPanel({
  projectId,
  comments,
  onChanged,
}: {
  projectId: string;
  comments: RebuttalComment[];
  onChanged: () => void;
}) {
  const [reviewerLabel, setReviewerLabel] = useState("");
  const [commentId, setCommentId] = useState("");
  const [commentText, setCommentText] = useState("");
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

  const submitImport = async () => {
    if (!commentText.trim()) return;
    await run("import", () =>
      api.importRebuttalComment(projectId, { reviewer_label: reviewerLabel, comment_id: commentId, comment_text: commentText })
    );
    setReviewerLabel("");
    setCommentId("");
    setCommentText("");
  };

  return (
    <div className="flex flex-col gap-4">
      {error && <p className="text-xs text-destructive">{error}</p>}

      <Card>
        <CardHeader>
          <CardTitle className="text-xs">Import Reviewer Comment</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <div className="flex gap-2">
            <Input placeholder="Reviewer (e.g. Reviewer 2)" value={reviewerLabel} onChange={(e) => setReviewerLabel(e.target.value)} className="text-xs" />
            <Input placeholder="Comment ID (e.g. R2C1)" value={commentId} onChange={(e) => setCommentId(e.target.value)} className="text-xs" />
          </div>
          <Textarea
            placeholder="Paste the reviewer's comment text..."
            value={commentText}
            onChange={(e) => setCommentText(e.target.value)}
            className="text-xs"
            rows={3}
          />
          <Button size="sm" disabled={busy !== null || !commentText.trim()} onClick={submitImport}>
            {busy === "import" ? "Importing..." : "Import Comment"}
          </Button>
        </CardContent>
      </Card>

      <div className="flex flex-col gap-2">
        {comments.length === 0 && <p className="text-xs text-muted-foreground">No reviewer comments imported yet.</p>}
        {comments.map((c) => (
          <Card key={c.id}>
            <CardHeader className="flex flex-row items-start justify-between gap-2 space-y-0">
              <CardTitle className="text-xs">
                {c.ref} {c.reviewer_label && `· ${c.reviewer_label}`} {c.comment_id && `(${c.comment_id})`}
              </CardTitle>
              <Badge variant={STATUS_VARIANT[c.status] ?? "outline"} className="text-[10px]">{c.status}</Badge>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              <p className="text-muted-foreground">{c.comment_text}</p>

              {!c.response_draft && (
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={busy !== null}
                  onClick={() => run(`draft-${c.ref}`, () => api.draftRebuttalResponse(projectId, c.ref))}
                >
                  {busy === `draft-${c.ref}` ? "Drafting..." : "Draft Response"}
                </Button>
              )}

              {c.response_draft && (
                <>
                  {c.response_strategy && (
                    <Badge variant="outline" className="text-[9px]">
                      {c.response_strategy.replace(/_/g, " ")}
                    </Badge>
                  )}
                  <div>
                    <p className="font-medium text-muted-foreground">Response</p>
                    <p>{c.response_draft}</p>
                  </div>
                  {c.paper_change_required && (
                    <div>
                      <p className="font-medium text-muted-foreground">Paper Change Required</p>
                      <p>{c.paper_change_required}</p>
                    </div>
                  )}
                  {c.evidence.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {c.evidence.map((e, i) => (
                        <Badge key={i} variant="outline" className="text-[9px]">
                          {e.ref}
                        </Badge>
                      ))}
                    </div>
                  )}
                  <div className="flex gap-1">
                    {c.status !== "approved" && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-6 px-2 text-[10px]"
                        disabled={busy !== null}
                        onClick={() => run(`approve-${c.ref}`, () => api.updateRebuttalStatus(projectId, c.ref, "approved"))}
                      >
                        Approve
                      </Button>
                    )}
                    {c.status === "approved" && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-6 px-2 text-[10px]"
                        disabled={busy !== null}
                        onClick={() => run(`implement-${c.ref}`, () => api.updateRebuttalStatus(projectId, c.ref, "implemented"))}
                      >
                        Mark Implemented
                      </Button>
                    )}
                  </div>
                </>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
