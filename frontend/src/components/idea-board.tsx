"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { ResearchIdea } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

export function IdeaBoard({
  ideas,
  projectId,
  selectedIdeaTitle,
  onSelected,
}: {
  ideas: ResearchIdea[];
  projectId: string;
  selectedIdeaTitle?: string;
  onSelected: () => void;
}) {
  const [selecting, setSelecting] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const select = async (index: number) => {
    setSelecting(index);
    setError(null);
    try {
      await api.selectIdea(projectId, index);
      onSelected();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to select idea");
    } finally {
      setSelecting(null);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      {error && <p className="text-sm text-destructive">{error}</p>}
      {ideas.map((idea, i) => {
        const isSelected = idea.idea === selectedIdeaTitle;
        return (
          <Card key={i} className={isSelected ? "border-foreground" : ""}>
            <CardHeader className="flex flex-row items-start justify-between gap-2 space-y-0">
              <CardTitle className="text-base">{idea.idea}</CardTitle>
              {isSelected && <Badge>Selected</Badge>}
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <Field label="Motivation" value={idea.motivation} />
              <Field label="Research Gap" value={idea.research_gap} />
              <Field label="Proposed Approach" value={idea.proposed_approach} />
              <Field label="Expected Advantage" value={idea.expected_advantage} />
              <Field label="Potential Risk" value={idea.potential_risk} />
              <Field label="Validation Strategy" value={idea.validation_strategy} />
              <Button
                size="sm"
                variant={isSelected ? "outline" : "default"}
                disabled={selecting !== null}
                onClick={() => select(i)}
              >
                {isSelected ? "Selected" : selecting === i ? "Selecting..." : "Select this idea"}
              </Button>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  if (!value) return null;
  return (
    <div>
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p>{value}</p>
    </div>
  );
}
