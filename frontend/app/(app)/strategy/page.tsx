"use client";

/**
 * Strategy analysis and optimisation.
 *
 * Two panes that answer different questions. The optimiser answers "what is
 * fastest?" exactly, under the deterministic model. The what-if panel answers
 * "how robust is that?" by re-running the ensemble under perturbations. The
 * distinction is the point: a plan that is 0.4s faster but collapses when a
 * safety car appears is not the better plan, and only the second pane can
 * tell you that.
 */

import * as React from "react";
import { api, RaceIntelligenceError } from "@/lib/api";
import { cn, compoundColour, delta, num, pct, raceTime } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { CircuitPicker, DriverPicker, useDrivers } from "@/components/layout/Controls";
import { Trace } from "@/components/charts/Charts";
import {
  Button,
  CompoundBadge,
  EmptyState,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Slider,
  Stat,
  Toggle,
} from "@/components/ui/primitives";
import type { Strategy, WhatIfResponse } from "@/lib/types";

/** Horizontal stint bar for one strategy row. */
function StintBar({
  strategy,
  raceLaps,
  className,
}: {
  strategy: Strategy;
  raceLaps: number;
  className?: string;
}) {
  return (
    <div className={cn("flex h-4 w-full overflow-hidden", className)}>
      {strategy.stints.map((stint, index) => (
        <span
          key={index}
          className="relative h-full border-r border-void last:border-r-0"
          style={{
            width: `${(stint.laps / raceLaps) * 100}%`,
            backgroundColor: compoundColour(stint.compound),
            opacity: 0.78,
          }}
          title={`${stint.compound}: laps ${stint.start_lap}–${stint.end_lap} (${stint.laps} laps), ends at ${(stint.end_grip_fraction * 100).toFixed(1)}% grip — ${stint.end_condition}`}
        >
          {stint.laps / raceLaps > 0.14 ? (
            <span className="absolute inset-0 flex items-center justify-center font-mono text-[9px] text-void">
              {stint.compound[0]}
              {stint.laps}
            </span>
          ) : null}
        </span>
      ))}
    </div>
  );
}

export default function StrategyPage() {
  const { circuitId, driverA, conditions } = useSession();
  const { data: driverList } = useDrivers();
  const drivers = React.useMemo(
    () => new Map((driverList ?? []).map((d) => [d.id, d])),
    [driverList],
  );

  const [minStops, setMinStops] = React.useState(1);
  const [maxStops, setMaxStops] = React.useState(3);
  const [minStint, setMinStint] = React.useState(6);
  const [maxStint, setMaxStint] = React.useState(45);
  const [degradationScale, setDegradationScale] = React.useState(1);
  const [requireTwo, setRequireTwo] = React.useState(true);
  const [selected, setSelected] = React.useState<string | null>(null);

  const { data: analysis, error, loading, reload } = useAsync(
    () =>
      api.analyseStrategy({
        circuit_id: circuitId,
        driver_id: driverA,
        conditions,
        tyre_degradation_scale: degradationScale,
        constraints: {
          min_stops: minStops,
          max_stops: maxStops,
          min_stint_laps: minStint,
          max_stint_laps: maxStint,
          require_two_compounds: requireTwo,
          allowed_compounds: ["SOFT", "MEDIUM", "HARD"],
        },
      }),
    [
      circuitId,
      driverA,
      JSON.stringify(conditions),
      minStops,
      maxStops,
      minStint,
      maxStint,
      requireTwo,
      degradationScale,
    ],
  );

  /* ---- Tyre degradation curves for the compound panel ------------------ */
  const { data: tyreCurves } = useAsync(
    async () => {
      const compounds = ["SOFT", "MEDIUM", "HARD"] as const;
      const results = await Promise.all(
        compounds.map(async (compound) => {
          // Sample the degradation curve by asking the model at several ages.
          const ages = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45];
          const points = await Promise.all(
            ages.map((age) =>
              api.tyreProjection({
                circuit_id: circuitId,
                driver_id: driverA,
                compound,
                current_age_laps: age,
                laps_ahead: 1,
                track_temp_c: conditions.track_temp_c,
              }),
            ),
          );
          return {
            compound,
            ages,
            deficits: points.map((p) => p.current_deficit_s),
            usableLife: points[0].usable_life_laps,
            rate: points[3].degradation_rate_s_per_lap,
          };
        }),
      );
      return results;
    },
    [circuitId, driverA, conditions.track_temp_c],
  );

  /* ---- What-if -------------------------------------------------------- */
  const [whatIf, setWhatIf] = React.useState<WhatIfResponse | null>(null);
  const [whatIfError, setWhatIfError] = React.useState<RaceIntelligenceError | null>(null);
  const [whatIfRunning, setWhatIfRunning] = React.useState(false);
  const [scSwing, setScSwing] = React.useState(15);
  const [degSwing, setDegSwing] = React.useState(1.4);
  const [pitSwing, setPitSwing] = React.useState(4);

  const runWhatIf = React.useCallback(async () => {
    setWhatIfRunning(true);
    setWhatIfError(null);
    try {
      const response = await api.whatIf({
        circuit_id: circuitId,
        driver_id: driverA,
        conditions,
        n_simulations: 800,
        constraints: {
          min_stops: minStops,
          max_stops: maxStops,
          min_stint_laps: minStint,
          max_stint_laps: maxStint,
          require_two_compounds: requireTwo,
          allowed_compounds: ["SOFT", "MEDIUM", "HARD"],
        },
        scenarios: [
          {
            name: `Safety car +${scSwing}%`,
            safety_car_probability_delta: scSwing / 100,
          },
          {
            name: `Degradation ×${degSwing.toFixed(1)}`,
            tyre_degradation_scale: degSwing,
          },
          { name: `Pit loss +${pitSwing}s`, pit_loss_delta_s: pitSwing },
          { name: "Track +10°C", track_temp_delta_c: 10 },
        ],
      });
      setWhatIf(response);
    } catch (cause) {
      setWhatIfError(
        cause instanceof RaceIntelligenceError
          ? cause
          : new RaceIntelligenceError(String(cause), "UNKNOWN", 0),
      );
    } finally {
      setWhatIfRunning(false);
    }
  }, [
    circuitId,
    driverA,
    conditions,
    minStops,
    maxStops,
    minStint,
    maxStint,
    requireTwo,
    scSwing,
    degSwing,
    pitSwing,
  ]);

  const best = analysis?.strategies[0];
  const detail =
    analysis?.strategies.find((s) => s.strategy_id === selected) ?? best ?? null;

  return (
    <>
      <PageHeader
        title="Strategy"
        description="Exact deterministic optimisation over every permitted plan, then stress-tested under uncertainty."
      >
        <CircuitPicker />
        <DriverPicker slot="A" label="Driver" />
      </PageHeader>

      <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[276px_minmax(0,1fr)]">
        {/* ---- Constraints ---------------------------------------------- */}
        <div className="flex flex-col gap-px bg-rule">
          <Panel className="border-0">
            <PanelHeader title="Constraints" />
            <div className="space-y-3.5 p-3">
              <Slider label="Minimum stops" value={minStops} min={0} max={3} onChange={setMinStops} />
              <Slider
                label="Maximum stops"
                value={maxStops}
                min={Math.max(1, minStops)}
                max={4}
                onChange={setMaxStops}
              />
              <Slider
                label="Minimum stint"
                value={minStint}
                min={2}
                max={30}
                onChange={setMinStint}
                unit="laps"
              />
              <Slider
                label="Maximum stint"
                value={maxStint}
                min={Math.max(5, minStint)}
                max={78}
                onChange={setMaxStint}
                unit="laps"
              />
              <Slider
                label="Degradation scale"
                value={degradationScale}
                min={0.4}
                max={2.4}
                step={0.1}
                onChange={setDegradationScale}
                format={(value) => `×${value.toFixed(1)}`}
              />
              <div className="border-t border-rule pt-2.5">
                <Toggle
                  label="Two compounds required"
                  checked={requireTwo}
                  onChange={setRequireTwo}
                  description="Mirrors the regulation that a dry race must use two specifications"
                />
              </div>
            </div>
          </Panel>

          {/* Tyre degradation curves */}
          <Panel className="border-0">
            <PanelHeader
              title="Tyre model"
              meta={`${num(conditions.track_temp_c, 0)}°C track`}
              actions={<ProvenanceTag provenance="ESTIMATED" />}
            />
            <div className="p-3">
              {tyreCurves ? (
                <>
                  <Trace
                    height={110}
                    showX
                    label="Lap-time deficit vs stint age"
                    unit="s"
                    formatX={(value) => `${Math.round(value)}L`}
                    formatY={(value) => value.toFixed(1)}
                    series={tyreCurves.map((curve) => ({
                      xs: curve.ages,
                      ys: curve.deficits,
                      colour: compoundColour(curve.compound),
                    }))}
                  />
                  <div className="mt-2.5 space-y-1.5 border-t border-rule pt-2.5">
                    {tyreCurves.map((curve) => (
                      <div
                        key={curve.compound}
                        className="flex items-center justify-between gap-2"
                      >
                        <CompoundBadge compound={curve.compound} size="sm" />
                        <span className="flex gap-3">
                          <span className="readout text-micro text-ink-dim">
                            {num(curve.rate, 3)}
                            <span className="ml-0.5 text-ink-ghost">s/lap</span>
                          </span>
                          <span className="readout w-12 text-right text-micro text-ink-faint">
                            {num(curve.usableLife, 0)}
                            <span className="ml-0.5 text-ink-ghost">L life</span>
                          </span>
                        </span>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <LoadingPanel label="Evaluating tyre model" />
              )}
            </div>
          </Panel>
        </div>

        {/* ---- Results --------------------------------------------------- */}
        <div className="flex min-w-0 flex-col gap-px bg-rule">
          {error ? (
            <div className="p-4">
              <ErrorState
                title="No feasible strategy"
                message={error.message}
                code={error.code}
                hint={error.hint}
                onRetry={reload}
              />
            </div>
          ) : null}

          {loading && !analysis ? <LoadingPanel label="Optimising" className="py-16" /> : null}

          {analysis && best ? (
            <>
              {/* Headline */}
              <div className="grid grid-cols-2 border-b border-rule bg-panel sm:grid-cols-3 lg:grid-cols-6">
                {[
                  { label: "Optimal plan", value: best.label, tone: "signal" as const },
                  { label: "Stops", value: String(best.n_stops) },
                  { label: "Race time", value: raceTime(best.expected_race_time_s) },
                  { label: "Tyre cost", value: `${num(best.tyre_cost_s, 1)}s` },
                  { label: "Pit cost", value: `${num(best.pit_cost_s, 1)}s` },
                  {
                    label: "Risk",
                    value: pct(best.risk_index, 0),
                    tone: best.risk_index > 0.55 ? ("warn" as const) : undefined,
                  },
                ].map((item) => (
                  <div key={item.label} className="border-r border-rule px-3 py-2.5 last:border-r-0">
                    <Label className="mb-1">{item.label}</Label>
                    <div
                      className={cn(
                        "readout truncate text-md",
                        item.tone === "signal"
                          ? "text-signal"
                          : item.tone === "warn"
                            ? "text-warn"
                            : "text-ink",
                      )}
                    >
                      {item.value}
                    </div>
                  </div>
                ))}
              </div>

              {/* Ranked strategies */}
              <Panel className="border-0">
                <PanelHeader
                  title="Ranked strategies"
                  meta={`${analysis.strategies.length} plans · ${analysis.race_laps} laps · pit loss ${num(analysis.pit_loss_s, 1)}s`}
                  actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
                />
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[720px]">
                    <thead>
                      <tr className="border-b border-rule">
                        {["#", "Plan", "Stops", "Δ to best", "Race time", "Risk", "Stints"].map(
                          (heading, index) => (
                            <th
                              key={heading}
                              className={cn(
                                "label-micro px-3 py-1.5 font-normal",
                                index === 1 || index === 6 ? "text-left" : index === 0 ? "text-left" : "text-right",
                              )}
                            >
                              {heading}
                            </th>
                          ),
                        )}
                      </tr>
                    </thead>
                    <tbody>
                      {analysis.strategies.slice(0, 14).map((strategy, index) => {
                        const isSelected = detail?.strategy_id === strategy.strategy_id;
                        return (
                          <tr
                            key={strategy.strategy_id}
                            onClick={() => setSelected(strategy.strategy_id)}
                            className={cn(
                              "cursor-pointer border-b border-rule/60 transition-colors hover:bg-raised",
                              isSelected && "bg-raised",
                            )}
                          >
                            <td className="readout px-3 py-1.5 text-xs text-ink-ghost">
                              {index + 1}
                            </td>
                            <td className="px-3 py-1.5">
                              <span
                                className={cn(
                                  "font-display text-tiny uppercase tracking-[0.1em]",
                                  index === 0 ? "text-signal" : "text-ink",
                                )}
                              >
                                {strategy.label}
                              </span>
                            </td>
                            <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                              {strategy.n_stops}
                            </td>
                            <td
                              className={cn(
                                "readout px-3 py-1.5 text-right text-xs",
                                index === 0 ? "text-signal" : "text-ink-dim",
                              )}
                            >
                              {index === 0 ? "—" : `+${num(strategy.delta_to_best_s, 2)}`}
                            </td>
                            <td className="readout px-3 py-1.5 text-right text-xs text-ink-faint">
                              {raceTime(strategy.expected_race_time_s)}
                            </td>
                            <td className="px-3 py-1.5 text-right">
                              <span className="inline-flex items-center gap-1.5">
                                <span className="h-1 w-8 bg-rule">
                                  <span
                                    className="block h-full"
                                    style={{
                                      width: `${strategy.risk_index * 100}%`,
                                      backgroundColor:
                                        strategy.risk_index > 0.55
                                          ? "#FFB020"
                                          : "#3DD68C",
                                    }}
                                  />
                                </span>
                                <span className="readout text-micro text-ink-faint">
                                  {pct(strategy.risk_index, 0)}
                                </span>
                              </span>
                            </td>
                            <td className="px-3 py-1.5">
                              <StintBar
                                strategy={strategy}
                                raceLaps={analysis.race_laps}
                                className="w-[160px]"
                              />
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </Panel>

              {/* Selected strategy detail */}
              {detail ? (
                <Panel className="border-0">
                  <PanelHeader
                    title="Plan detail"
                    meta={detail.label}
                    actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
                  />
                  <div className="grid grid-cols-1 gap-px bg-rule lg:grid-cols-[minmax(0,1fr)_300px]">
                    <div className="bg-panel p-3">
                      <StintBar strategy={detail} raceLaps={analysis.race_laps} className="h-6" />
                      <div className="mt-3 space-y-2">
                        {detail.stints.map((stint, index) => (
                          <div
                            key={index}
                            className="flex items-center justify-between gap-3 border-b border-rule/60 pb-2 last:border-b-0"
                          >
                            <span className="flex items-center gap-2">
                              <CompoundBadge compound={stint.compound} size="sm" />
                              <span className="readout text-xs text-ink">
                                Laps {stint.start_lap}–{stint.end_lap}
                              </span>
                              <span className="text-micro text-ink-ghost">
                                {stint.laps} laps
                              </span>
                            </span>
                            <span className="flex items-center gap-3">
                              <span className="readout text-xs text-ink-dim">
                                {num(stint.tyre_cost_s, 1)}
                                <span className="ml-0.5 text-ink-ghost">s</span>
                              </span>
                              <span
                                className="readout w-14 text-right text-xs"
                                style={{
                                  color:
                                    stint.end_grip_fraction > 0.95
                                      ? "#3DD68C"
                                      : stint.end_grip_fraction > 0.9
                                        ? "#FFB020"
                                        : "#FF4D4D",
                                }}
                              >
                                {pct(stint.end_grip_fraction, 1)}
                              </span>
                              <span className="w-16 text-right font-display text-[9px] uppercase tracking-[0.1em] text-ink-faint">
                                {stint.end_condition}
                              </span>
                            </span>
                          </div>
                        ))}
                      </div>

                      {detail.notes.length ? (
                        <div className="mt-3 border-t border-rule pt-3">
                          <Label className="mb-1.5 text-warn">Risk notes</Label>
                          <ul className="space-y-1">
                            {detail.notes.map((note) => (
                              <li
                                key={note}
                                className="border-l border-warn/30 pl-2 text-micro leading-relaxed text-ink-faint"
                              >
                                {note}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </div>

                    <div className="grid grid-cols-2 gap-3 bg-panel p-3">
                      <Stat label="Expected" value={raceTime(detail.expected_race_time_s)} size="sm" />
                      <Stat label="Stops" value={String(detail.n_stops)} size="sm" />
                      <Stat label="Best case" value={raceTime(detail.best_case_s)} size="sm" tone="ok" />
                      <Stat
                        label="Worst case"
                        value={raceTime(detail.worst_case_s)}
                        size="sm"
                        tone="warn"
                      />
                      <Stat label="Tyre cost" value={`${num(detail.tyre_cost_s, 1)}s`} size="sm" />
                      <Stat label="Pit cost" value={`${num(detail.pit_cost_s, 1)}s`} size="sm" />
                      <Stat
                        label="Max grip loss"
                        value={pct(detail.max_stint_grip_loss, 1)}
                        size="sm"
                      />
                      <Stat label="Stop laps" value={detail.stop_laps.join(", ") || "—"} size="sm" />
                    </div>
                  </div>
                </Panel>
              ) : null}

              {/* What-if */}
              <Panel className="border-0">
                <PanelHeader
                  title="What-if analysis"
                  meta="Re-optimise and re-simulate under perturbed assumptions"
                  actions={
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={runWhatIf}
                      disabled={whatIfRunning}
                    >
                      {whatIfRunning ? "Running…" : "Run scenarios"}
                    </Button>
                  }
                />

                <div className="grid grid-cols-1 gap-3 border-b border-rule p-3 sm:grid-cols-3">
                  <Slider
                    label="Safety car swing"
                    value={scSwing}
                    min={-40}
                    max={60}
                    onChange={setScSwing}
                    format={(value) => `${value > 0 ? "+" : ""}${value}`}
                    unit="%"
                  />
                  <Slider
                    label="Degradation swing"
                    value={degSwing}
                    min={0.5}
                    max={2.5}
                    step={0.1}
                    onChange={setDegSwing}
                    format={(value) => `×${value.toFixed(1)}`}
                  />
                  <Slider
                    label="Pit loss swing"
                    value={pitSwing}
                    min={-8}
                    max={15}
                    step={0.5}
                    onChange={setPitSwing}
                    format={(value) => `${value > 0 ? "+" : ""}${value.toFixed(1)}`}
                    unit="s"
                  />
                </div>

                {whatIfError ? (
                  <div className="p-3">
                    <ErrorState
                      message={whatIfError.message}
                      code={whatIfError.code}
                      hint={whatIfError.hint}
                    />
                  </div>
                ) : null}

                {whatIfRunning ? <LoadingPanel label="Re-simulating each scenario" /> : null}

                {!whatIf && !whatIfRunning && !whatIfError ? (
                  <div className="p-3">
                    <EmptyState
                      title="No scenarios run"
                      message="Perturb the assumptions above and re-run. Each scenario re-optimises the strategy and re-simulates 800 races, so you can see whether the optimal plan actually moves."
                    />
                  </div>
                ) : null}

                {whatIf ? (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[720px]">
                      <thead>
                        <tr className="border-b border-rule">
                          {[
                            "Scenario",
                            "Optimal plan",
                            "Race time",
                            "Δ vs baseline",
                            "Win",
                            "Podium",
                            "Δ podium",
                          ].map((heading, index) => (
                            <th
                              key={heading}
                              className={cn(
                                "label-micro px-3 py-1.5 font-normal",
                                index <= 1 ? "text-left" : "text-right",
                              )}
                            >
                              {heading}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {[whatIf.baseline, ...whatIf.scenarios].map((scenario, index) => {
                          const isBaseline = index === 0;
                          const changed =
                            !isBaseline &&
                            scenario.best_strategy_id !== whatIf.baseline.best_strategy_id;
                          return (
                            <tr
                              key={scenario.scenario_name}
                              className={cn(
                                "border-b border-rule/60",
                                isBaseline && "bg-raised",
                              )}
                            >
                              <td className="px-3 py-1.5">
                                <span
                                  className={cn(
                                    "font-display text-tiny uppercase tracking-[0.09em]",
                                    isBaseline ? "text-ink-dim" : "text-ink",
                                  )}
                                >
                                  {scenario.scenario_name}
                                </span>
                                {changed ? (
                                  <span className="ml-2 border border-signal/40 px-1 font-display text-[8px] uppercase tracking-[0.1em] text-signal">
                                    Plan changes
                                  </span>
                                ) : null}
                              </td>
                              <td className="px-3 py-1.5">
                                <span
                                  className={cn(
                                    "font-display text-tiny uppercase tracking-[0.1em]",
                                    changed ? "text-signal" : "text-ink-dim",
                                  )}
                                >
                                  {scenario.best_strategy_label}
                                </span>
                              </td>
                              <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                                {raceTime(scenario.expected_race_time_s)}
                              </td>
                              <td
                                className={cn(
                                  "readout px-3 py-1.5 text-right text-xs",
                                  (scenario.delta_vs_baseline_s ?? 0) > 0
                                    ? "text-alert"
                                    : "text-ok",
                                )}
                              >
                                {isBaseline ? "—" : delta(scenario.delta_vs_baseline_s, 1)}
                              </td>
                              <td className="readout px-3 py-1.5 text-right text-xs text-ink">
                                {pct(scenario.win_probability, 1)}
                              </td>
                              <td className="readout px-3 py-1.5 text-right text-xs text-ink">
                                {pct(scenario.podium_probability, 1)}
                              </td>
                              <td
                                className={cn(
                                  "readout px-3 py-1.5 text-right text-xs",
                                  (scenario.podium_delta_vs_baseline ?? 0) >= 0
                                    ? "text-ok"
                                    : "text-alert",
                                )}
                              >
                                {isBaseline
                                  ? "—"
                                  : `${(scenario.podium_delta_vs_baseline ?? 0) > 0 ? "+" : "−"}${pct(Math.abs(scenario.podium_delta_vs_baseline ?? 0), 1)}`}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </Panel>

              {/* Assumptions */}
              <Panel className="border-0">
                <PanelHeader
                  title="How this is computed"
                  actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
                />
                <div className="grid grid-cols-1 gap-4 p-3 lg:grid-cols-2">
                  <div>
                    <Label className="mb-1.5">Method</Label>
                    <ul className="space-y-1.5">
                      {analysis.assumptions.assumptions.map((item) => (
                        <li
                          key={item}
                          className="border-l border-rule-strong pl-2 text-micro leading-relaxed text-ink-faint"
                        >
                          {item}
                        </li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <Label className="mb-1.5 text-warn">Limitations</Label>
                    <ul className="space-y-1.5">
                      {analysis.assumptions.limitations.map((item) => (
                        <li
                          key={item}
                          className="border-l border-warn/30 pl-2 text-micro leading-relaxed text-ink-faint"
                        >
                          {item}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              </Panel>
            </>
          ) : null}
        </div>
      </div>
    </>
  );
}
