"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Figure } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

export function FigureBoard({
  projectId,
  figures,
  onChanged,
}: {
  projectId: string;
  figures: Figure[];
  onChanged: () => void;
}) {
  const [selected, setSelected] = useState<Figure | null>(null);
  const [regenerating, setRegenerating] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const regenerate = async (fig: Figure) => {
    setRegenerating(fig.ref);
    setError(null);
    try {
      await api.generateFigure(projectId, fig.source_experiment_ref);
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to regenerate figure");
    } finally {
      setRegenerating(null);
    }
  };

  if (figures.length === 0) {
    return <p className="text-xs text-muted-foreground">No figures yet. Ask the agent to generate one from the Workflow panel.</p>;
  }

  return (
    <div className="flex flex-col gap-3">
      {error && <p className="text-xs text-destructive">{error}</p>}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {figures.map((fig) => (
          <Card key={fig.id} className="overflow-hidden">
            <button
              onClick={() => setSelected(fig)}
              aria-label={`Open figure: ${fig.title}`}
              className="block w-full text-left"
            >
              <img
                src={api.figureImageUrl(projectId, fig.ref, "png")}
                alt={fig.title}
                className="h-32 w-full border-b object-contain bg-muted/30"
              />
            </button>
            <CardHeader className="flex flex-row items-start justify-between gap-2 space-y-0 py-2">
              <CardTitle className="text-xs">
                {fig.ref}: {fig.title}
              </CardTitle>
              {fig.status === "needs_update" && (
                <Badge variant="destructive" className="shrink-0 text-[9px]">
                  needs update
                </Badge>
              )}
            </CardHeader>
            <CardContent className="flex items-center justify-between pb-2 text-[10px] text-muted-foreground">
              <span>{fig.visualization_type} · {fig.source_experiment_ref}</span>
              <Button
                size="sm"
                variant="ghost"
                className="h-6 px-2 text-[10px]"
                disabled={regenerating === fig.ref}
                onClick={() => regenerate(fig)}
              >
                {regenerating === fig.ref ? "Regenerating..." : "Regenerate"}
              </Button>
            </CardContent>
          </Card>
        ))}
      </div>

      <Dialog open={selected !== null} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-h-[85vh] w-full sm:max-w-3xl overflow-y-auto">
          {selected && <FigureDetail projectId={projectId} figure={selected} />}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function FigureDetail({ projectId, figure }: { projectId: string; figure: Figure }) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>{figure.ref}: {figure.title}</DialogTitle>
      </DialogHeader>
      <div className="space-y-3 text-xs">
        <img src={api.figureImageUrl(projectId, figure.ref, "png")} alt={figure.title} className="w-full rounded border" />
        <div className="grid grid-cols-2 gap-2 text-[11px]">
          <div>
            <p className="font-medium text-muted-foreground">Research question</p>
            <p>{figure.research_question || "(not stated)"}</p>
          </div>
          <div>
            <p className="font-medium text-muted-foreground">Source</p>
            <p>{figure.source_experiment_ref}</p>
          </div>
          <div>
            <p className="font-medium text-muted-foreground">Visualization type</p>
            <p>{figure.visualization_type}</p>
          </div>
          <div>
            <p className="font-medium text-muted-foreground">Fields</p>
            <p>x={figure.x_field}, y={figure.y_field}{figure.series_field ? `, series=${figure.series_field}` : ""}</p>
          </div>
        </div>
        <div className="flex gap-2">
          <a
            href={api.figureImageUrl(projectId, figure.ref, "pdf")}
            target="_blank"
            rel="noreferrer"
            className="text-[11px] underline text-muted-foreground"
          >
            View PDF
          </a>
        </div>
      </div>
    </>
  );
}
