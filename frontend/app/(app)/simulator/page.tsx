"use client";

/**
 * Simulation laboratory.
 *
 * Configure a race, run a Monte Carlo ensemble, read the distributions. The
 * key UI commitment: results are shown as distributions, never as a single
 * predicted outcome. A win probability without a spread is a number pretending
 * to be a forecast.
 */

import * as React from "react";
import { api, pollJob, RaceIntelligenceError } from "@/lib/api";
import { cn, num, pct, raceTime } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { useDrivers } from "@/components/layout/Controls";
import { DistributionBars } from "@/components/charts/Charts";
import {
  Button,
  ErrorState,
  EmptyState,
  Label,
  Panel,
  PanelHeader,
  ProgressBar,
  ProvenanceTag,
  Segmented,
  Select,
  Slider,
  Stat,
  StatusDot,
  Toggle,
} from "@/components/ui/primitives";
import type { JobProgress, MonteCarloResult } from "@/lib/types";

const SIM_COUNTS = [
  { value: "100", label: "100" },
  { value: "1000", label: "1,000" },
  { value: "10000", label: "10,000" },
  { value: "25000", label: "25,000" },
];

export default function SimulatorPage() {
  const { circuitId, setCircuit, conditions, setConditions, seed, setSeed, driverA } =
    useSession();

  const { data: circuits } = useAsync(() => api.circuits(), [], { cacheKey: "circuits" });
  const { data: driverList } = useDrivers();
  const drivers = React.useMemo(
    () => new Map((driverList ?? []).map((d) => [d.id, d])),
    [driverList],
  );

  const circuit = circuits?.find((c) => c.id === circuitId);

  const [nSimulations, setNSimulations] = React.useState("10000");
  const [gridPosition, setGridPosition] = React.useState(1);
  const [startCompound, setStartCompound] = React.useState<"SOFT" | "MEDIUM" | "HARD">("MEDIUM");
  const [safetyCarProbability, setSafetyCarProbability] = React.useState<number | null>(null);
  const [pitLoss, setPitLoss] = React.useState<number | null>(null);
  const [stopWindow, setStopWindow] = React.useState(3);
  const [reliability, setReliability] = React.useState(true);

  const [progress, setProgress] = React.useState<JobProgress | null>(null);
  const [result, setResult] = React.useState<MonteCarloResult | null>(null);
  const [error, setError] = React.useState<RaceIntelligenceError | null>(null);
  const [running, setRunning] = React.useState(false);

  // Circuit-derived defaults, refreshed whenever the circuit changes so the
  // sliders always start from that circuit's own values rather than stale ones.
  React.useEffect(() => {
    if (!circuit) return;
    setSafetyCarProbability(circuit.safety_car_probability);
    setPitLoss(circuit.pit_lane_loss_s);
  }, [circuit?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = React.useCallback(async () => {
    setRunning(true);
    setError(null);
    setResult(null);
    setProgress(null);

    try {
      const entries = (driverList ?? []).map((driver, index) => ({
        driver_id: driver.id,
        grid_position:
          driver.id === driverA
            ? gridPosition
            : index + 1 < gridPosition
              ? index + 1
              : index + 2,
        starting_compound: startCompound,
        stops: [
          {
            lap: Math.max(8, Math.round((circuit?.race_laps ?? 50) / 2) - 3 + (index % 7)),
            compound: startCompound === "HARD" ? "MEDIUM" : "HARD",
          },
        ],
      }));

      // Grid positions must be unique; the mapping above can collide when the
      // focus driver is moved, so renumber by sorted order.
      const sorted = [...entries].sort((a, b) => a.grid_position - b.grid_position);
      sorted.forEach((entry, index) => {
        entry.grid_position = index + 1;
      });

      const job = await api.startMonteCarlo({
        circuit_id: circuitId,
        n_simulations: Number(nSimulations),
        seed,
        conditions,
        entries: sorted,
        safety_car_probability: safetyCarProbability,
        pit_loss_s: pitLoss,
        stop_window_laps: stopWindow,
        focus_driver_id: driverA,
      });

      const outcome = await pollJob(job.job_id, setProgress);
      setResult(outcome);
    } catch (cause) {
      setError(
        cause instanceof RaceIntelligenceError
          ? cause
          : new RaceIntelligenceError(String(cause), "UNKNOWN", 0),
      );
    } finally {
      setRunning(false);
    }
  }, [
    circuitId,
    nSimulations,
    seed,
    conditions,
    driverList,
    driverA,
    gridPosition,
    startCompound,
    safetyCarProbability,
    pitLoss,
    stopWindow,
    circuit?.race_laps,
  ]);

  const ranked = React.useMemo(() => {
    if (!result) return [];
    return [...result.driver_ids].sort(
      (a, b) => result.expected_position[a] - result.expected_position[b],
    );
  }, [result]);

  const focus = result?.focus_driver_id ?? driverA;

  return (
    <>
      <PageHeader
        title="Simulator"
        description="Configure a race and run a Monte Carlo ensemble. Results are distributions, not point predictions."
      >
        <Button variant="primary" size="lg" onClick={run} disabled={running}>
          {running ? "Running…" : "Run simulation"}
        </Button>
      </PageHeader>

      <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[300px_minmax(0,1fr)]">
        {/* ---- Configuration ------------------------------------------- */}
        <div className="flex flex-col gap-px bg-rule">
          <Panel className="border-0">
            <PanelHeader title="Race configuration" />
            <div className="space-y-3.5 p-3">
              <Select
                label="Circuit"
                value={circuitId}
                onChange={setCircuit}
                options={(circuits ?? []).map((c) => ({ value: c.id, label: c.name }))}
              />

              <div className="grid grid-cols-2 gap-3">
                <Select
                  label="Starting tyre"
                  value={startCompound}
                  onChange={(value) => setStartCompound(value as typeof startCompound)}
                  options={[
                    { value: "SOFT", label: "Soft" },
                    { value: "MEDIUM", label: "Medium" },
                    { value: "HARD", label: "Hard" },
                  ]}
                />
                <Select
                  label="Simulations"
                  value={nSimulations}
                  onChange={setNSimulations}
                  options={SIM_COUNTS}
                />
              </div>

              <Slider
                label="Starting position"
                value={gridPosition}
                min={1}
                max={Math.max(1, driverList?.length ?? 10)}
                onChange={setGridPosition}
                format={(value) => `P${value}`}
              />

              <Slider
                label="Track temperature"
                value={conditions.track_temp_c}
                min={10}
                max={58}
                onChange={(value) => setConditions({ track_temp_c: value })}
                unit="°C"
              />

              <Slider
                label="Air temperature"
                value={conditions.air_temp_c}
                min={2}
                max={42}
                onChange={(value) => setConditions({ air_temp_c: value })}
                unit="°C"
              />

              <Slider
                label="Rain probability"
                value={Math.round(conditions.rain_probability * 100)}
                min={0}
                max={100}
                onChange={(value) => setConditions({ rain_probability: value / 100 })}
                unit="%"
              />

              <Slider
                label="Safety car probability"
                value={Math.round((safetyCarProbability ?? 0) * 100)}
                min={0}
                max={95}
                onChange={(value) => setSafetyCarProbability(value / 100)}
                unit="%"
              />

              <Slider
                label="Pit stop loss"
                value={pitLoss ?? 20}
                min={10}
                max={40}
                step={0.1}
                onChange={setPitLoss}
                format={(value) => value.toFixed(1)}
                unit="s"
              />

              <Slider
                label="Stop window jitter"
                value={stopWindow}
                min={0}
                max={8}
                onChange={setStopWindow}
                format={(value) => `±${value}`}
                unit="laps"
              />

              <Slider
                label="Random seed"
                value={seed}
                min={1}
                max={999}
                onChange={setSeed}
                format={(value) => String(value)}
              />

              <div className="space-y-1 border-t border-rule pt-2.5">
                <Toggle
                  label="Mechanical retirements"
                  checked={reliability}
                  onChange={setReliability}
                  description="Per-lap failure hazard from team reliability"
                />
                <Toggle
                  label="Wet conditions"
                  checked={conditions.is_wet}
                  onChange={(value) => setConditions({ is_wet: value })}
                  description="Switches the compound set to intermediates and wets"
                />
              </div>
            </div>
          </Panel>

          {/* Circuit context */}
          {circuit ? (
            <Panel className="border-0">
              <PanelHeader title="Circuit context" actions={<ProvenanceTag provenance="PUBLIC" />} />
              <div className="grid grid-cols-2 gap-3 p-3">
                <Stat label="Race distance" value={String(circuit.race_laps)} unit="laps" size="sm" />
                <Stat label="Lap length" value={num(circuit.length_m / 1000, 3)} unit="km" size="sm" />
                <Stat label="Corners" value={String(circuit.corner_count)} size="sm" />
                <Stat
                  label="Overtaking"
                  value={pct(1 - circuit.overtaking_difficulty, 0)}
                  size="sm"
                  tone={circuit.overtaking_difficulty > 0.7 ? "alert" : "default"}
                />
              </div>
            </Panel>
          ) : null}
        </div>

        {/* ---- Results -------------------------------------------------- */}
        <div className="flex min-w-0 flex-col gap-px bg-rule">
          {/* Progress */}
          {running || progress ? (
            <Panel className="border-0">
              <PanelHeader
                title="Simulation progress"
                meta={progress?.message ?? undefined}
                actions={<StatusDot tone={running ? "warn" : "ok"} live={running} />}
              />
              <div className="p-4">
                <ProgressBar
                  progress={progress?.progress ?? 0}
                  label="Running simulation"
                  detail={
                    progress
                      ? `${progress.completed.toLocaleString()} / ${progress.total.toLocaleString()} races${
                          progress.elapsed_s ? ` · ${progress.elapsed_s.toFixed(1)}s` : ""
                        }`
                      : undefined
                  }
                />
              </div>
            </Panel>
          ) : null}

          {error ? (
            <div className="p-4">
              <ErrorState
                title="Simulation failed"
                message={error.message}
                code={error.code}
                hint={error.hint}
                onRetry={run}
              />
            </div>
          ) : null}

          {!result && !running && !error ? (
            <div className="p-4">
              <EmptyState
                title="No simulation yet"
                message="Configure the race on the left and run an ensemble. Ten thousand races take about two seconds."
                action={
                  <Button variant="primary" size="md" onClick={run}>
                    Run simulation
                  </Button>
                }
              />
            </div>
          ) : null}

          {result ? (
            <>
              {/* Headline */}
              <div className="grid grid-cols-2 border-b border-rule bg-panel sm:grid-cols-3 lg:grid-cols-6">
                {[
                  { label: "Simulations", value: result.n_simulations.toLocaleString() },
                  {
                    label: "Win probability",
                    value: pct(result.win_probability[focus] ?? 0, 1),
                    tone: "signal" as const,
                  },
                  { label: "Podium", value: pct(result.podium_probability[focus] ?? 0, 1) },
                  { label: "Points", value: pct(result.points_probability[focus] ?? 0, 1) },
                  {
                    label: "Expected finish",
                    value: `P${num(result.expected_position[focus] ?? 0, 2)}`,
                  },
                  { label: "DNF risk", value: pct(result.dnf_probability[focus] ?? 0, 1) },
                ].map((item) => (
                  <div key={item.label} className="border-r border-rule px-3 py-2.5 last:border-r-0">
                    <Label className="mb-1">{item.label}</Label>
                    <div
                      className={cn(
                        "readout text-lg",
                        item.tone === "signal" ? "text-signal" : "text-ink",
                      )}
                    >
                      {item.value}
                    </div>
                  </div>
                ))}
              </div>

              {/* Finishing position distribution */}
              <Panel className="border-0">
                <PanelHeader
                  title="Finishing position distribution"
                  meta={`${drivers.get(focus)?.name ?? focus} · ${result.n_simulations.toLocaleString()} races`}
                  actions={<ProvenanceTag provenance="SIMULATED" />}
                />
                <div className="p-4">
                  <DistributionBars
                    values={result.position_distribution[focus] ?? []}
                    colour={drivers.get(focus)?.colour ?? "#D9FF47"}
                    height={130}
                    labels={(result.position_distribution[focus] ?? []).map(
                      (_, index) => `P${index + 1}`,
                    )}
                  />
                  <div className="mt-3 grid grid-cols-2 gap-4 border-t border-rule pt-3 sm:grid-cols-4">
                    <Stat
                      label="Median finish"
                      value={`P${result.median_position[focus] ?? "—"}`}
                      size="sm"
                    />
                    <Stat
                      label="Std deviation"
                      value={num(result.position_std[focus] ?? 0, 2)}
                      unit="places"
                      size="sm"
                    />
                    <Stat
                      label="Expected race time"
                      value={raceTime(result.expected_race_time_s[focus])}
                      size="sm"
                    />
                    <Stat
                      label="P10–P90 spread"
                      value={num(
                        (result.race_time_p90_s[focus] ?? 0) -
                          (result.race_time_p10_s[focus] ?? 0),
                        1,
                      )}
                      unit="s"
                      size="sm"
                    />
                  </div>
                </div>
              </Panel>

              {/* Field table */}
              <Panel className="border-0">
                <PanelHeader
                  title="Field outcome"
                  meta="Ranked by expected finishing position"
                  actions={
                    <span className="font-mono text-micro text-ink-ghost">
                      Safety car in {pct(result.safety_car_rate, 0)} of races
                    </span>
                  }
                />
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px]">
                    <thead>
                      <tr className="border-b border-rule">
                        {[
                          "Driver",
                          "Win",
                          "Podium",
                          "Points",
                          "E[pos]",
                          "σ",
                          "DNF",
                          "Distribution",
                        ].map((heading, index) => (
                          <th
                            key={heading}
                            className={cn(
                              "label-micro px-3 py-1.5 font-normal",
                              index === 0 ? "text-left" : index === 7 ? "text-left" : "text-right",
                            )}
                          >
                            {heading}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {ranked.map((driverId) => {
                        const driver = drivers.get(driverId);
                        const isFocus = driverId === focus;
                        return (
                          <tr
                            key={driverId}
                            className={cn(
                              "border-b border-rule/60",
                              isFocus && "bg-raised",
                            )}
                          >
                            <td className="px-3 py-1.5">
                              <span className="flex items-center gap-1.5">
                                <span
                                  className="h-3.5 w-[3px]"
                                  style={{ backgroundColor: driver?.colour }}
                                />
                                <span
                                  className={cn(
                                    "font-display text-tiny uppercase tracking-[0.09em]",
                                    isFocus ? "text-signal" : "text-ink",
                                  )}
                                >
                                  {driver?.code}
                                </span>
                                <span className="hidden text-micro text-ink-ghost sm:inline">
                                  {driver?.team_name}
                                </span>
                              </span>
                            </td>
                            <td className="readout px-3 py-1.5 text-right text-xs text-ink">
                              {pct(result.win_probability[driverId], 1)}
                            </td>
                            <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                              {pct(result.podium_probability[driverId], 1)}
                            </td>
                            <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                              {pct(result.points_probability[driverId], 1)}
                            </td>
                            <td className="readout px-3 py-1.5 text-right text-xs text-ink">
                              {num(result.expected_position[driverId], 2)}
                            </td>
                            <td className="readout px-3 py-1.5 text-right text-xs text-ink-faint">
                              {num(result.position_std[driverId], 2)}
                            </td>
                            <td className="readout px-3 py-1.5 text-right text-xs text-ink-faint">
                              {pct(result.dnf_probability[driverId], 1)}
                            </td>
                            <td className="px-3 py-1.5">
                              <DistributionBars
                                values={result.position_distribution[driverId] ?? []}
                                colour={driver?.colour ?? "#9AA3AC"}
                                height={22}
                                className="w-[120px]"
                              />
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </Panel>

              {/* Model summary */}
              <Panel className="border-0">
                <PanelHeader
                  title="Model parameters"
                  meta="The constants this ensemble ran with"
                  actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
                />
                <div className="grid grid-cols-2 gap-4 p-3 sm:grid-cols-4 lg:grid-cols-7">
                  <Stat label="Seed" value={String(result.seed)} size="sm" />
                  <Stat label="Race laps" value={String(result.race_laps)} size="sm" />
                  <Stat
                    label="Pit loss"
                    value={num(result.model_summary.pit_loss_s, 1)}
                    unit="s"
                    size="sm"
                  />
                  <Stat
                    label="Grip sensitivity"
                    value={num(result.model_summary.grip_sensitivity_s_per_grip, 1)}
                    unit="s"
                    size="sm"
                  />
                  <Stat
                    label="Fuel effect"
                    value={num(result.model_summary.fuel_effect_s_per_kg * 1000, 1)}
                    unit="ms/kg"
                    size="sm"
                  />
                  <Stat
                    label="Tyre severity"
                    value={num(result.model_summary.tyre_severity_index, 3)}
                    size="sm"
                  />
                  <Stat
                    label="Mean SC laps"
                    value={num(result.mean_safety_car_laps, 2)}
                    size="sm"
                  />
                </div>
              </Panel>
            </>
          ) : null}
        </div>
      </div>
    </>
  );
}
