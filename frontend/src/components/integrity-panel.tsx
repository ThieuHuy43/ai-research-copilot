"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { AuditEvent, Claim, EvidenceGraph, IntegrityReport, UserOverride } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";

const READINESS_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  not_ready: "outline",
  needs_revision: "destructive",
  review_ready: "secondary",
  submission_ready: "default",
};

function MetricBar({ label, metric }: { label: string; metric: { value: number | null; numerator: number; denominator: number; formula: string } }) {
  const pct = metric.value !== null ? Math.round(metric.value * 100) : null;
  return (
    <div className="text-xs">
      <div className="flex items-center justify-between">
        <span className="font-medium">{label}</span>
        <span className="text-muted-foreground">{pct !== null ? `${pct}%` : "n/a"} ({metric.numerator}/{metric.denominator})</span>
      </div>
      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-muted">
        <div className="h-full bg-foreground" style={{ width: `${pct ?? 0}%` }} />
      </div>
      <p className="mt-0.5 text-[9px] text-muted-foreground" title="How this number is calculated">
        {metric.formula}
      </p>
    </div>
  );
}

export function IntegrityPanel({
  projectId,
  integrityReport,
  overrides,
  claims,
  auditLog,
  onChanged,
}: {
  projectId: string;
  integrityReport: IntegrityReport | null;
  overrides: UserOverride[];
  claims: Claim[];
  auditLog: AuditEvent[];
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedNode, setSelectedNode] = useState<string | null>(null);
  const [subtree, setSubtree] = useState<EvidenceGraph | null>(null);
  const [overrideTarget, setOverrideTarget] = useState<string | null>(null);
  const [overrideReason, setOverrideReason] = useState("");

  const overriddenRefs = new Set(overrides.map((o) => o.target_ref));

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

  const inspectClaim = async (claimRef: string) => {
    setSelectedNode(claimRef);
    setSubtree(null);
    try {
      const graph = await api.getEvidenceNode(projectId, claimRef, 2);
      setSubtree(graph);
    } catch {
      setSubtree({ nodes: [], edges: [] });
    }
  };

  const submitOverride = async () => {
    if (!overrideTarget || !overrideReason.trim()) return;
    await run("override", () => api.createOverride(projectId, "warning", overrideTarget, overrideReason));
    setOverrideTarget(null);
    setOverrideReason("");
  };

  if (!integrityReport) {
    return <p className="text-xs text-muted-foreground">Loading integrity report...</p>;
  }

  return (
    <div className="flex flex-col gap-4">
      {error && <p className="text-xs text-destructive">{error}</p>}

      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <CardTitle className="text-xs">Research Integrity</CardTitle>
          <Badge variant={READINESS_VARIANT[integrityReport.readiness_status] ?? "outline"} className="text-[10px]">
            {integrityReport.readiness_status.replace(/_/g, " ")}
          </Badge>
        </CardHeader>
        <CardContent className="space-y-3">
          <MetricBar label="Evidence Coverage" metric={integrityReport.evidence_coverage} />
          <MetricBar label="Citation Verification" metric={integrityReport.citation_verification} />
          <MetricBar label="Paper Consistency" metric={integrityReport.paper_consistency} />
          <MetricBar label="Review Resolution" metric={integrityReport.review_resolution} />
          <div className="text-xs">
            <span className="font-medium">Venue Compliance: </span>
            <span className="text-muted-foreground">
              {String(integrityReport.venue_compliance.status ?? "no_venue_selected").replace(/_/g, " ")}
            </span>
          </div>
          <Button
            size="sm"
            disabled={busy !== null}
            onClick={() => run("submission-check", () => api.runSubmissionCheck(projectId))}
          >
            {busy === "submission-check" ? "Checking..." : "Run Submission Check"}
          </Button>
        </CardContent>
      </Card>

      {integrityReport.blockers.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-xs text-destructive">Blockers ({integrityReport.blockers.length})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {integrityReport.blockers.map((b, i) => (
              <div key={i} className="rounded border border-destructive/30 p-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <Badge variant="destructive" className="text-[9px]">{b.type}</Badge>
                  {b.ref && !overriddenRefs.has(b.ref) && overrideTarget !== b.ref && (
                    <Button size="sm" variant="ghost" className="h-5 px-1.5 text-[10px]" onClick={() => setOverrideTarget(b.ref)}>
                      Accept Risk
                    </Button>
                  )}
                </div>
                <p className="mt-1">{b.description}</p>
                {overrideTarget === b.ref && (
                  <div className="mt-2 flex flex-col gap-1">
                    <Textarea
                      value={overrideReason}
                      onChange={(e) => setOverrideReason(e.target.value)}
                      placeholder="Why are you accepting this risk?"
                      className="text-xs"
                      rows={2}
                    />
                    <div className="flex gap-1">
                      <Button size="sm" disabled={busy !== null || !overrideReason.trim()} onClick={submitOverride}>
                        Confirm
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setOverrideTarget(null)}>
                        Cancel
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {integrityReport.warnings.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-xs">Warnings ({integrityReport.warnings.length})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            {integrityReport.warnings.map((w, i) => (
              <p key={i} className="text-xs text-muted-foreground">
                <Badge variant="outline" className="mr-1 text-[9px]">{w.type}</Badge>
                {w.description}
              </p>
            ))}
          </CardContent>
        </Card>
      )}

      <div>
        <h3 className="mb-1 text-[11px] font-medium text-muted-foreground">Claim Evidence Trace</h3>
        <div className="flex flex-col gap-1">
          {claims.length === 0 && <p className="text-xs text-muted-foreground">No claims yet.</p>}
          {claims.map((c) => (
            <button
              key={c.ref}
              onClick={() => inspectClaim(c.ref)}
              className="flex items-center justify-between rounded border p-1.5 text-left text-xs hover:border-foreground/40"
            >
              <span className="truncate">{c.ref}: {c.text}</span>
              <Badge variant="outline" className="ml-2 shrink-0 text-[9px]">{c.provenance_quality}</Badge>
            </button>
          ))}
        </div>
      </div>

      {selectedNode && subtree && (
        <Card>
          <CardHeader>
            <CardTitle className="text-xs">Evidence chain for {selectedNode}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            {subtree.nodes.length === 0 && <p className="text-xs text-muted-foreground">No evidence graph data found.</p>}
            {subtree.nodes.map((n) => (
              <div key={n.id} className="flex items-center gap-2 text-xs">
                <Badge variant="outline" className="text-[9px]">{n.type}</Badge>
                <span className={n.id === selectedNode ? "font-medium" : ""}>{n.id}</span>
                <span className="truncate text-muted-foreground">{n.title}</span>
              </div>
            ))}
            {subtree.edges.length > 0 && (
              <div className="mt-2 border-t pt-2">
                {subtree.edges.map((e, i) => (
                  <p key={i} className="text-[10px] text-muted-foreground">
                    {e.source} --{e.type}--&gt; {e.target}
                  </p>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {auditLog.length > 0 && (
        <div>
          <h3 className="mb-1 text-[11px] font-medium text-muted-foreground">
            Activity Log{auditLog.length > 15 ? ` (latest 15 of ${auditLog.length})` : ""}
          </h3>
          <div className="max-h-64 overflow-auto rounded border">
            {auditLog.slice(0, 15).map((e) => (
              <div key={e.id} className="flex items-center justify-between gap-2 border-b p-1.5 text-xs last:border-b-0">
                <div className="min-w-0">
                  <span className="truncate">{e.summary}</span>
                  <span className="ml-2 text-[10px] text-muted-foreground">
                    {e.actor} · {new Date(e.created_at).toLocaleString()}
                  </span>
                </div>
                <Badge variant="outline" className="shrink-0 whitespace-nowrap text-[9px]">{e.event_type}</Badge>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
