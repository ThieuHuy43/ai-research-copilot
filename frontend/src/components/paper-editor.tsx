"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, ApiError } from "@/lib/api";
import type { Artifact, Claim, ClaimStatus, PaperSection } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { VersionHistory } from "@/components/version-history";

const STATUS_ICON: Record<string, string> = {
  not_started: "○", // ○
  drafted: "●", // ●
  reviewed: "✓", // ✓
  revised: "●",
};

const CLAIM_STATUS_ICON: Record<ClaimStatus, string> = {
  draft: "?",
  supported: "✓",
  partially_supported: "⚠",
  unsupported: "✗",
  inferred: "?",
  hypothetical: "?",
  needs_evidence: "?",
  contradicted: "✗",
  outdated: "⚠",
  rejected: "✗",
};

const CLAIM_STATUS_VARIANT: Record<ClaimStatus, "default" | "secondary" | "destructive" | "outline"> = {
  draft: "outline",
  supported: "default",
  partially_supported: "secondary",
  unsupported: "destructive",
  inferred: "outline",
  hypothetical: "outline",
  needs_evidence: "outline",
  contradicted: "destructive",
  outdated: "secondary",
  rejected: "destructive",
};

export function PaperEditor({
  projectId,
  sections,
  claims,
  onChanged,
}: {
  projectId: string;
  sections: PaperSection[];
  claims: Claim[];
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [viewing, setViewing] = useState<PaperSection | null>(null);
  const [content, setContent] = useState<string>("");
  const [history, setHistory] = useState<Artifact[]>([]);
  const [loadingContent, setLoadingContent] = useState(false);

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

  const openSection = async (section: PaperSection) => {
    setViewing(section);
    setContent("");
    setHistory([]);
    if (!section.latest_artifact_id) return;
    setLoadingContent(true);
    try {
      const sectionHistory = await api.sectionHistory(projectId, section.section_key);
      setContent(sectionHistory[0]?.content ?? "");
      setHistory(sectionHistory);
    } finally {
      setLoadingContent(false);
    }
  };

  if (sections.length === 0) {
    return (
      <div className="space-y-2">
        <p className="text-xs text-muted-foreground">No paper outline yet.</p>
        <Button size="sm" disabled={busy !== null} onClick={() => run("outline", () => api.generatePaperOutline(projectId))}>
          {busy === "outline" ? "Generating outline..." : "Generate Paper Outline"}
        </Button>
        {error && <p className="text-xs text-destructive">{error}</p>}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {error && <p className="text-xs text-destructive">{error}</p>}
      <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => run("draft", () => api.buildDraft(projectId))}>
        {busy === "draft" ? "Assembling..." : "Assemble Draft"}
      </Button>

      <div className="flex flex-col gap-1">
        {sections.map((s) => {
          const sectionClaims = claims.filter((c) => c.paper_section_key === s.section_key);
          return (
            <div key={s.section_key} className="rounded border p-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <button className="flex items-center gap-2 text-left" onClick={() => openSection(s)}>
                  <span aria-hidden>{STATUS_ICON[s.status] ?? "○"}</span>
                  <span className="font-medium">{s.title}</span>
                </button>
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    className="h-6 px-2 text-[10px]"
                    disabled={busy !== null}
                    onClick={() => run(`write-${s.section_key}`, () => api.writeSection(projectId, s.section_key))}
                  >
                    {busy === `write-${s.section_key}` ? "Writing..." : s.status === "not_started" ? "Generate" : "Rewrite"}
                  </Button>
                  {s.latest_artifact_id && (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-6 px-2 text-[10px]"
                      disabled={busy !== null}
                      onClick={() => run(`claims-${s.section_key}`, () => api.extractClaims(projectId, s.section_key))}
                    >
                      {busy === `claims-${s.section_key}` ? "Extracting..." : "Extract Claims"}
                    </Button>
                  )}
                </div>
              </div>
              {sectionClaims.length > 0 && (
                <div className="mt-1 flex flex-wrap gap-1">
                  {sectionClaims.map((c) => (
                    <Badge key={c.id} variant={CLAIM_STATUS_VARIANT[c.status]} className="text-[9px]" title={c.text}>
                      {CLAIM_STATUS_ICON[c.status]} {c.ref}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <Dialog open={viewing !== null} onOpenChange={(open) => !open && setViewing(null)}>
        <DialogContent className="max-h-[85vh] w-full sm:max-w-3xl overflow-y-auto">
          {viewing && (
            <>
              <DialogHeader>
                <DialogTitle>{viewing.title}</DialogTitle>
              </DialogHeader>
              {loadingContent && <p className="text-xs text-muted-foreground">Loading...</p>}
              {!loadingContent && !content && <p className="text-xs text-muted-foreground">No content yet.</p>}
              {!loadingContent && content && (
                <div className="prose prose-sm dark:prose-invert max-w-none">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
                </div>
              )}
              {!loadingContent && viewing.latest_artifact_id && (
                <VersionHistory
                  projectId={projectId}
                  artifactId={viewing.latest_artifact_id}
                  versions={history}
                  onRestored={() => {
                    onChanged();
                    setViewing(null);
                  }}
                />
              )}
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
