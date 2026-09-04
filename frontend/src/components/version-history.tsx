"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Artifact } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

/** Lightweight version history: list, diff-against-latest, restore.
 * Shared by the generic Artifacts dialog and the Paper section editor -
 * both version through the same backend mechanism (`link_new_version`). */
export function VersionHistory({
  projectId,
  artifactId,
  versions,
  onRestored,
}: {
  projectId: string;
  artifactId: string;
  versions: Artifact[];
  onRestored: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [diffFor, setDiffFor] = useState<string | null>(null);
  const [diff, setDiff] = useState<{ content_diff: string; source_references_added: string[]; source_references_removed: string[]; unchanged: boolean } | null>(null);

  if (versions.length <= 1) return null;

  const sorted = [...versions].sort((a, b) => b.version - a.version);
  const latest = sorted[0];

  const showDiff = async (v: Artifact) => {
    if (diffFor === v.id) {
      setDiffFor(null);
      setDiff(null);
      return;
    }
    setBusy(`diff-${v.id}`);
    setError(null);
    try {
      const result = await api.compareArtifactVersions(projectId, artifactId, v.id, latest.id);
      setDiff(result);
      setDiffFor(v.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to compare versions");
    } finally {
      setBusy(null);
    }
  };

  const restore = async (v: Artifact) => {
    setBusy(`restore-${v.id}`);
    setError(null);
    try {
      await api.restoreArtifactVersion(projectId, artifactId, v.id);
      onRestored();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to restore version");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="mt-3 border-t pt-3">
      <p className="mb-2 text-[10px] font-medium uppercase text-muted-foreground">
        Version History ({sorted.length})
      </p>
      {error && <p className="mb-2 text-xs text-destructive">{error}</p>}
      <div className="flex flex-col gap-1">
        {sorted.map((v) => (
          <div key={v.id} className="rounded border p-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Badge variant={v.id === latest.id ? "default" : "outline"} className="text-[9px]">
                  v{v.version}{v.id === latest.id ? " (current)" : ""}
                </Badge>
                <span className="text-[10px] text-muted-foreground">
                  {new Date(v.created_at).toLocaleString()} · {v.created_by}
                </span>
              </div>
              {v.id !== latest.id && (
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    className="h-6 px-2 text-[10px]"
                    disabled={busy !== null}
                    onClick={() => showDiff(v)}
                  >
                    {busy === `diff-${v.id}` ? "Comparing..." : diffFor === v.id ? "Hide diff" : "Compare with current"}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="h-6 px-2 text-[10px]"
                    disabled={busy !== null}
                    onClick={() => restore(v)}
                  >
                    {busy === `restore-${v.id}` ? "Restoring..." : "Restore"}
                  </Button>
                </div>
              )}
            </div>
            {v.change_reason && <p className="mt-1 text-[10px] text-muted-foreground">{v.change_reason}</p>}
            {diffFor === v.id && diff && (
              <div className="mt-2 rounded bg-muted/50 p-2">
                {diff.unchanged ? (
                  <p className="text-[10px] text-muted-foreground">No content difference from current.</p>
                ) : (
                  <pre className="max-h-48 overflow-auto whitespace-pre-wrap text-[10px]">{diff.content_diff}</pre>
                )}
                {(diff.source_references_added.length > 0 || diff.source_references_removed.length > 0) && (
                  <p className="mt-1 text-[10px] text-muted-foreground">
                    {diff.source_references_added.length > 0 && <>+{diff.source_references_added.join(", ")} </>}
                    {diff.source_references_removed.length > 0 && <>-{diff.source_references_removed.join(", ")}</>}
                  </p>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
