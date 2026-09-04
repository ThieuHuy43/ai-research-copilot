"use client";

import type { ResultAnalysis } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const STATUS_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  supported: "default",
  partially_supported: "secondary",
  not_supported: "destructive",
  inconclusive: "outline",
  insufficient_evidence: "outline",
};

export function AnalysisPanel({ analyses }: { analyses: ResultAnalysis[] }) {
  if (analyses.length === 0) {
    return <p className="text-xs text-muted-foreground">No analysis yet. Upload results and click Analyze.</p>;
  }
  const latest = analyses[0];

  return (
    <div className="flex flex-col gap-4">
      <p className="text-[10px] text-muted-foreground">
        Analysis of {latest.experiment_refs.join(", ")} · {new Date(latest.created_at).toLocaleString()}
      </p>

      {latest.hypothesis_assessments.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-xs">Hypothesis Assessment</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {latest.hypothesis_assessments.map((a, i) => (
              <div key={i} className="space-y-1 text-xs">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{a.hypothesis_ref}</span>
                  <Badge variant={STATUS_VARIANT[a.status] ?? "outline"} className="text-[10px]">
                    {a.status.replace(/_/g, " ")}
                  </Badge>
                </div>
                <p className="text-muted-foreground">{a.reasoning}</p>
                {a.evidence_experiment_refs?.length > 0 && (
                  <p className="text-[10px] text-muted-foreground">
                    Evidence: {a.evidence_experiment_refs.join(", ")}
                  </p>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {latest.observations.length > 0 && (
        <Section title="Key Observations" items={latest.observations} />
      )}
      {latest.interpretations.length > 0 && (
        <Section title="Interpretations" items={latest.interpretations} />
      )}
      {latest.supported_claims.length > 0 && (
        <Section title="Supported Claims" items={latest.supported_claims} />
      )}
      {latest.unsupported_claims.length > 0 && (
        <Section title="Unsupported Claims" items={latest.unsupported_claims} />
      )}

      {latest.recommended_experiments.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-xs">Recommended Additional Experiments</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {latest.recommended_experiments.map((r, i) => (
              <div key={i} className="text-xs">
                <p className="font-medium">{r.title}</p>
                {r.purpose && <p className="text-muted-foreground">{r.purpose}</p>}
                {r.metrics?.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {r.metrics.map((m) => (
                      <Badge key={m} variant="outline" className="text-[9px]">
                        {m}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {analyses.length > 1 && (
        <p className="text-[10px] text-muted-foreground">
          {analyses.length - 1} earlier analysis run(s) also saved as artifacts.
        </p>
      )}
    </div>
  );
}

function Section({ title, items }: { title: string; items: string[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xs">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="list-disc space-y-1 pl-4 text-xs">
          {items.map((item, i) => (
            <li key={i}>{item}</li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
