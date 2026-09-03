"use client";

/**
 * AI Race Engineer panel.
 *
 * Every answer arrives with citations and the full computed context. That is
 * not decoration -- it is the feature. The engineer is constrained to numbers
 * the models produced, and this panel makes that checkable: expand the context
 * and you see exactly the state the answer was composed from.
 */

import * as React from "react";
import { api, RaceIntelligenceError } from "@/lib/api";
import { cn, num, pct } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import {
  Button,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  StatusDot,
} from "@/components/ui/primitives";
import type { Conditions, EngineerAnswer } from "@/lib/types";

export function EngineerPanel({
  circuitId,
  driverId,
  currentLap,
  position,
  compound,
  tyreAge,
  gapAhead,
  gapBehind,
  conditions,
  className,
}: {
  circuitId: string;
  driverId: string;
  currentLap: number;
  position: number;
  compound: string;
  tyreAge: number;
  gapAhead?: number | null;
  gapBehind?: number | null;
  conditions?: Partial<Conditions>;
  className?: string;
}) {
  const [question, setQuestion] = React.useState("");
  const [answer, setAnswer] = React.useState<EngineerAnswer | null>(null);
  const [error, setError] = React.useState<RaceIntelligenceError | null>(null);
  const [asking, setAsking] = React.useState(false);
  const [showContext, setShowContext] = React.useState(false);

  const { data: status } = useAsync(() => api.engineerStatus(), [], {
    cacheKey: "engineer-status",
  });
  const { data: suggestions } = useAsync(() => api.engineerSuggestions(), [], {
    cacheKey: "engineer-suggestions",
  });

  const ask = React.useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (trimmed.length < 3) return;
      setAsking(true);
      setError(null);
      try {
        const response = await api.askEngineer({
          circuit_id: circuitId,
          question: trimmed,
          conditions,
          situation: {
            driver_id: driverId,
            current_lap: currentLap,
            position,
            compound,
            tyre_age: tyreAge,
            gap_ahead_s: gapAhead ?? null,
            gap_behind_s: gapBehind ?? null,
          },
        });
        setAnswer(response);
      } catch (cause) {
        setError(
          cause instanceof RaceIntelligenceError
            ? cause
            : new RaceIntelligenceError(String(cause), "UNKNOWN", 0),
        );
      } finally {
        setAsking(false);
      }
    },
    [circuitId, driverId, currentLap, position, compound, tyreAge, gapAhead, gapBehind, conditions],
  );

  return (
    <Panel className={cn("flex flex-col", className)}>
      <PanelHeader
        title="Race engineer"
        meta={status ? `${status.mode} mode` : undefined}
        actions={
          <>
            <StatusDot tone={status?.mode === "ASSISTED" ? "ok" : "idle"} />
            <ProvenanceTag provenance="MODEL_OUTPUT" />
          </>
        }
      />

      {/* Situation the engineer is reasoning about */}
      <div className="grid grid-cols-4 divide-x divide-rule border-b border-rule">
        {[
          { label: "Lap", value: String(currentLap) },
          { label: "Position", value: `P${position}` },
          { label: "Tyre", value: `${compound[0]}${tyreAge}` },
          { label: "Gap ahead", value: gapAhead != null ? `${num(gapAhead, 1)}s` : "—" },
        ].map((item) => (
          <div key={item.label} className="px-2.5 py-1.5">
            <Label className="mb-0.5">{item.label}</Label>
            <div className="readout text-xs text-ink">{item.value}</div>
          </div>
        ))}
      </div>

      {/* Question input */}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          ask(question);
        }}
        className="border-b border-rule p-2.5"
      >
        <div className="flex gap-1.5">
          <input
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Ask about the tyre, the pit window, pace…"
            aria-label="Question for the race engineer"
            className={cn(
              "h-7 min-w-0 flex-1 border border-rule bg-raised px-2",
              "text-xs text-ink placeholder:text-ink-ghost",
              "transition-colors focus:border-signal/50",
            )}
          />
          <Button type="submit" variant="primary" size="md" disabled={asking}>
            {asking ? "…" : "Ask"}
          </Button>
        </div>

        {/* Suggested prompts */}
        <div className="mt-2 flex flex-wrap gap-1">
          {(suggestions?.questions ?? []).map((item) => (
            <button
              key={item.text}
              type="button"
              onClick={() => {
                setQuestion(item.text);
                ask(item.text);
              }}
              className="border border-rule px-1.5 py-0.5 text-micro text-ink-faint transition-colors hover:border-signal/40 hover:text-signal"
            >
              {item.text}
            </button>
          ))}
        </div>
      </form>

      {/* Answer */}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {asking ? <LoadingPanel label="Consulting the model" /> : null}

        {error ? (
          <div className="p-3">
            <ErrorState message={error.message} code={error.code} hint={error.hint} />
          </div>
        ) : null}

        {!answer && !asking && !error ? (
          <div className="p-3">
            <p className="text-micro leading-relaxed text-ink-ghost">
              {status?.note ??
                "The engineer answers only from values the simulation computed. It is never asked to calculate anything itself."}
            </p>
          </div>
        ) : null}

        {answer ? (
          <div className="divide-y divide-rule">
            {/* Recommendation */}
            {answer.recommendation ? (
              <div className="flex items-center gap-2 bg-signal/[0.06] px-3 py-2">
                <StatusDot tone="ok" />
                <span className="font-display text-tiny uppercase tracking-[0.14em] text-signal">
                  {answer.recommendation}
                </span>
              </div>
            ) : null}

            {/* Answer text */}
            <div className="px-3 py-2.5">
              <div className="mb-1.5 flex items-center gap-2">
                <span className="font-display text-micro uppercase tracking-[0.12em] text-ink-faint">
                  {answer.intent.replace(/_/g, " ")}
                </span>
                <span className="font-mono text-micro text-ink-ghost">
                  confidence {pct(answer.confidence, 0)}
                </span>
                <span
                  className={cn(
                    "border px-1 font-display text-[8px] uppercase tracking-[0.1em]",
                    answer.mode === "ASSISTED"
                      ? "border-info/40 text-info"
                      : "border-rule-strong text-ink-faint",
                  )}
                >
                  {answer.mode}
                </span>
              </div>
              <p className="text-xs leading-relaxed text-ink">{answer.answer}</p>
            </div>

            {/* Citations */}
            {answer.citations.length ? (
              <div className="px-3 py-2.5">
                <Label className="mb-1.5">Values this rests on</Label>
                <div className="space-y-1">
                  {answer.citations.map((citation) => (
                    <div
                      key={citation.label}
                      className="flex items-baseline justify-between gap-2 border-l border-rule-strong pl-2"
                    >
                      <span className="min-w-0">
                        <span className="block truncate text-micro text-ink-dim">
                          {citation.label}
                        </span>
                        <span className="block truncate text-[9px] leading-tight text-ink-ghost">
                          {citation.source}
                        </span>
                      </span>
                      <span className="readout shrink-0 text-micro text-signal">
                        {citation.value}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            {/* Raw context */}
            <div>
              <button
                onClick={() => setShowContext((value) => !value)}
                className="flex w-full items-center justify-between px-3 py-2 text-left transition-colors hover:bg-raised"
              >
                <span className="label-micro">Inspect the underlying data</span>
                <span className="font-mono text-micro text-ink-ghost">
                  {showContext ? "−" : "+"}
                </span>
              </button>
              {showContext ? (
                <pre className="max-h-[260px] overflow-auto border-t border-rule bg-void px-3 py-2 font-mono text-[10px] leading-relaxed text-ink-faint">
                  {JSON.stringify(answer.context, null, 2)}
                </pre>
              ) : null}
            </div>
          </div>
        ) : null}
      </div>
    </Panel>
  );
}
