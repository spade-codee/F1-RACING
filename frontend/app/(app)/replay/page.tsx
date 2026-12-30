"use client";

/**
 * Interactive race replay.
 *
 * Plays a seeded simulation back lap by lap with the field animating around
 * the circuit. The position tape below the map is the most informative part:
 * every driver's position across the whole race as a single line, so a strategy
 * that worked shows up as a line climbing through the field.
 */

import * as React from "react";
import { api } from "@/lib/api";
import { cn, gap, lapTime, num, pct, raceTime } from "@/lib/format";
import { useAsync, useHotkey } from "@/lib/hooks/useApi";
import { useLapIndex, useRaceSimulation, useTrackPositions } from "@/lib/hooks/useRace";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { CircuitPicker, useDrivers } from "@/components/layout/Controls";
import { CircuitMap, type MapMode } from "@/components/circuit/CircuitMap";
import { StrategyTimeline, TimingTower } from "@/components/race/TimingTower";
import { useSize } from "@/components/charts/Charts";
import {
  Button,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Segmented,
  StatusDot,
} from "@/components/ui/primitives";
import type { DriverSummary, RaceResult } from "@/lib/types";

const SPEEDS = [
  { value: "0.5", label: "0.5×" },
  { value: "1", label: "1×" },
  { value: "2", label: "2×" },
  { value: "5", label: "5×" },
  { value: "10", label: "10×" },
];

/**
 * Position tape: every driver's race position as a line over lap number.
 *
 * The y-axis is inverted so P1 sits at the top, which is how a position chart
 * is read everywhere in the sport.
 */
function PositionTape({
  race,
  drivers,
  currentLap,
  highlightId,
  onSelect,
  height = 190,
}: {
  race: RaceResult;
  drivers: Map<string, DriverSummary>;
  currentLap: number;
  highlightId: string;
  onSelect: (id: string) => void;
  height?: number;
}) {
  const { ref, width } = useSize<HTMLDivElement>();
  const fieldSize = race.results.length;

  const series = React.useMemo(() => {
    const byDriver = new Map<string, Array<{ lap: number; position: number }>>();
    for (const record of race.lap_records) {
      const list = byDriver.get(record.driver_id) ?? [];
      list.push({ lap: record.lap, position: record.position });
      byDriver.set(record.driver_id, list);
    }
    return byDriver;
  }, [race]);

  const padLeft = 26;
  const padRight = 8;
  const padTop = 8;
  const padBottom = 16;
  const innerWidth = Math.max(1, width - padLeft - padRight);
  const innerHeight = Math.max(1, height - padTop - padBottom);

  const sx = (lap: number) => padLeft + ((lap - 1) / Math.max(1, race.race_laps - 1)) * innerWidth;
  const sy = (position: number) =>
    padTop + ((position - 1) / Math.max(1, fieldSize - 1)) * innerHeight;

  return (
    <div ref={ref} style={{ height }} className="w-full">
      {width > 0 ? (
        <svg width={width} height={height}>
          {/* Position gridlines */}
          {Array.from({ length: fieldSize }).map((_, index) => (
            <g key={index}>
              <line
                x1={padLeft}
                x2={width - padRight}
                y1={sy(index + 1)}
                y2={sy(index + 1)}
                stroke="#141519"
              />
              <text
                x={padLeft - 5}
                y={sy(index + 1) + 3}
                textAnchor="end"
                fontSize={8}
                className="font-mono"
                fill="#3A4148"
              >
                {index + 1}
              </text>
            </g>
          ))}

          {/* Safety car bands */}
          {race.safety_car_periods.map((period, index) => (
            <rect
              key={index}
              x={sx(period.start_lap)}
              y={padTop}
              width={Math.max(1, sx(period.end_lap) - sx(period.start_lap))}
              height={innerHeight}
              fill="#FFB020"
              opacity={0.08}
            />
          ))}

          {/* Driver lines */}
          {Array.from(series.entries()).map(([driverId, points]) => {
            const driver = drivers.get(driverId);
            const highlighted = driverId === highlightId;
            const path = points
              .map((point, index) => `${index === 0 ? "M" : "L"}${sx(point.lap)},${sy(point.position)}`)
              .join("");
            return (
              <path
                key={driverId}
                d={path}
                fill="none"
                stroke={driver?.colour ?? "#5E666E"}
                strokeWidth={highlighted ? 2 : 1}
                opacity={highlighted ? 1 : 0.4}
                className="cursor-pointer"
                onClick={() => onSelect(driverId)}
              />
            );
          })}

          {/* Playhead */}
          <line
            x1={sx(currentLap)}
            x2={sx(currentLap)}
            y1={padTop}
            y2={height - padBottom}
            stroke="#D9FF47"
            strokeWidth={1}
          />

          {/* Lap axis */}
          {[1, Math.round(race.race_laps / 2), race.race_laps].map((lap) => (
            <text
              key={lap}
              x={sx(lap)}
              y={height - 3}
              textAnchor="middle"
              fontSize={8}
              className="font-mono"
              fill="#3A4148"
            >
              L{lap}
            </text>
          ))}
        </svg>
      ) : null}
    </div>
  );
}

export default function ReplayPage() {
  const { circuitId, conditions, seed, setSeed, driverA, setDriverA } = useSession();
  const [lap, setLap] = React.useState(1);
  const [lapFraction, setLapFraction] = React.useState(0);
  const [playing, setPlaying] = React.useState(false);
  const [speed, setSpeed] = React.useState("2");
  const [mode, setMode] = React.useState<MapMode>("SPEED");

  const { data: circuit } = useAsync(() => api.circuit(circuitId, 2), [circuitId], {
    cacheKey: `circuit:${circuitId}`,
  });
  const { data: race, error, loading } = useRaceSimulation({
    circuitId,
    seed,
    conditions,
  });
  const { data: driverList } = useDrivers();
  const drivers = React.useMemo(
    () => new Map((driverList ?? []).map((d) => [d.id, d])),
    [driverList],
  );

  const lapIndex = useLapIndex(race);
  const totalLaps = race?.race_laps ?? 50;
  const state = lapIndex.get(Math.min(lap, totalLaps));

  const positions = useTrackPositions(
    state,
    lapFraction,
    circuit?.length_m ?? 5000,
    circuit?.reference_lap_time_s ?? 90,
  );

  React.useEffect(() => {
    setLap(1);
    setLapFraction(0);
    setPlaying(false);
  }, [circuitId, seed]);

  React.useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    const rate = Number(speed);

    const step = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      setLapFraction((previous) => {
        // One lap per 3 s at 1x, scaled by the playback rate.
        const next = previous + (dt * rate) / 3;
        if (next >= 1) {
          let advanced = Math.floor(next);
          setLap((currentLap) => {
            const target = currentLap + advanced;
            if (target >= totalLaps) {
              setPlaying(false);
              return totalLaps;
            }
            return target;
          });
          return next % 1;
        }
        return next;
      });
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, totalLaps]);

  useHotkey(" ", (event) => {
    event.preventDefault();
    setPlaying((value) => !value);
  });
  useHotkey("arrowright", () => setLap((v) => Math.min(totalLaps, v + 1)), [totalLaps]);
  useHotkey("arrowleft", () => setLap((v) => Math.max(1, v - 1)));
  useHotkey("r", () => {
    setLap(1);
    setLapFraction(0);
  });

  const mapDrivers = React.useMemo(() => {
    if (!state) return [];
    return state.records
      .filter((record) => record.status === "RUNNING")
      .map((record) => ({
        id: record.driver_id,
        code: drivers.get(record.driver_id)?.code ?? "",
        colour: drivers.get(record.driver_id)?.colour ?? "#5E666E",
        distance_m: positions.get(record.driver_id) ?? 0,
        compound: record.compound,
        inPit: record.in_pit,
        isPrimary: record.driver_id === driverA,
      }));
  }, [state, positions, drivers, driverA]);

  const lapEvents = React.useMemo(
    () => (race?.events ?? []).filter((event) => event.lap === lap),
    [race, lap],
  );

  const activeSafetyCar = race?.safety_car_periods.find(
    (period) => lap >= period.start_lap && lap <= period.end_lap,
  );

  return (
    <>
      <PageHeader
        title="Replay"
        description="Play back a seeded race simulation. Space toggles playback, arrow keys step laps, R restarts."
      >
        <CircuitPicker />
        <div>
          <Label className="mb-1">Seed</Label>
          <input
            type="number"
            value={seed}
            min={1}
            max={9999}
            onChange={(event) => setSeed(Number(event.target.value) || 1)}
            className="h-7 w-[76px] border border-rule bg-raised px-2 font-mono text-xs text-ink"
          />
        </div>
      </PageHeader>

      {error ? (
        <div className="p-4">
          <ErrorState message={error.message} code={error.code} hint={error.hint} />
        </div>
      ) : null}
      {loading && !race ? <LoadingPanel label="Simulating race" className="py-20" /> : null}

      {race && circuit ? (
        <>
          {/* ---- Transport controls ------------------------------------- */}
          <div className="flex flex-wrap items-center gap-3 border-b border-rule bg-panel px-4 py-2">
            <div className="flex gap-1">
              <Button
                variant={playing ? "primary" : "default"}
                size="md"
                onClick={() => setPlaying((value) => !value)}
              >
                {playing ? "❚❚ Pause" : "▶ Play"}
              </Button>
              <Button
                size="md"
                onClick={() => {
                  setLap(1);
                  setLapFraction(0);
                  setPlaying(false);
                }}
              >
                ⟲ Restart
              </Button>
            </div>

            <Segmented
              ariaLabel="Playback speed"
              value={speed}
              onChange={setSpeed}
              options={SPEEDS}
            />

            <div className="flex min-w-[240px] flex-1 items-center gap-2.5">
              <span className="readout w-14 shrink-0 text-xs text-ink">
                L{lap}
                <span className="text-ink-ghost">/{totalLaps}</span>
              </span>
              <input
                type="range"
                min={1}
                max={totalLaps}
                value={lap}
                onChange={(event) => {
                  setLap(Number(event.target.value));
                  setLapFraction(0);
                  setPlaying(false);
                }}
                aria-label="Replay lap"
                className={cn(
                  "h-1 flex-1 cursor-pointer appearance-none bg-rule-strong",
                  "[&::-webkit-slider-thumb]:h-3.5 [&::-webkit-slider-thumb]:w-1",
                  "[&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:bg-signal",
                  "[&::-moz-range-thumb]:h-3.5 [&::-moz-range-thumb]:w-1",
                  "[&::-moz-range-thumb]:rounded-none [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:bg-signal",
                )}
              />
            </div>

            {activeSafetyCar ? (
              <span className="flex items-center gap-1.5 border border-warn/40 px-2 py-1">
                <StatusDot tone="warn" live />
                <span className="font-display text-micro uppercase tracking-[0.12em] text-warn">
                  Safety car
                </span>
              </span>
            ) : null}

            <ProvenanceTag provenance="SIMULATED" />
          </div>

          <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[minmax(0,1fr)_264px]">
            <div className="flex min-w-0 flex-col gap-px bg-rule">
              <Panel className="border-0">
                <PanelHeader
                  title="Track"
                  meta={`${circuit.short_name} · lap ${lap}`}
                  actions={
                    <Segmented
                      size="sm"
                      ariaLabel="Map mode"
                      value={mode}
                      onChange={setMode}
                      options={[
                        { value: "SPEED", label: "Speed" },
                        { value: "SECTOR", label: "Sector" },
                        { value: "RACING_LINE", label: "Line" },
                      ]}
                    />
                  }
                />
                <div className="h-[400px]">
                  <CircuitMap
                    circuit={circuit}
                    mode={mode}
                    drivers={mapDrivers}
                    showCorners={false}
                    className="h-full"
                  />
                </div>
              </Panel>

              <Panel className="border-0">
                <PanelHeader
                  title="Position tape"
                  meta="Click a line to focus that driver"
                  actions={<ProvenanceTag provenance="SIMULATED" />}
                />
                <div className="p-3">
                  <PositionTape
                    race={race}
                    drivers={drivers}
                    currentLap={lap}
                    highlightId={driverA}
                    onSelect={setDriverA}
                  />
                </div>
              </Panel>

              <Panel className="border-0">
                <PanelHeader title="Tyre strategy" meta={`${totalLaps} laps`} />
                <div className="p-3">
                  <StrategyTimeline
                    results={race.results}
                    drivers={drivers}
                    raceLaps={race.race_laps}
                    safetyCarPeriods={race.safety_car_periods}
                    highlightIds={[driverA]}
                  />
                </div>
              </Panel>
            </div>

            <div className="flex min-w-0 flex-col gap-px bg-rule">
              <Panel className="border-0">
                <PanelHeader title="Order" meta={`Lap ${lap}`} />
                {state ? (
                  <TimingTower
                    records={state.records}
                    drivers={drivers}
                    selectedIds={[driverA]}
                    onSelect={setDriverA}
                    fastestLapDriverId={race.fastest_lap.driver_id}
                  />
                ) : null}
              </Panel>

              <Panel className="flex-1 border-0">
                <PanelHeader
                  title="This lap"
                  meta={lapEvents.length ? `${lapEvents.length} events` : "Nothing reported"}
                />
                <div className="divide-y divide-rule/60">
                  {lapEvents.length === 0 ? (
                    <div className="px-3 py-4 text-micro text-ink-ghost">
                      No events on lap {lap}.
                    </div>
                  ) : null}
                  {lapEvents.map((event, index) => (
                    <div key={index} className="px-3 py-2">
                      <span
                        className={cn(
                          "font-display text-[9px] uppercase tracking-[0.1em]",
                          event.kind === "OVERTAKE"
                            ? "text-ok"
                            : event.kind === "PIT_STOP"
                              ? "text-info"
                              : event.kind.includes("SAFETY")
                                ? "text-warn"
                                : event.kind === "RETIREMENT"
                                  ? "text-alert"
                                  : "text-ink-faint",
                        )}
                      >
                        {event.kind.replace(/_/g, " ")}
                      </span>
                      <p className="mt-0.5 text-micro leading-snug text-ink-dim">
                        {event.description}
                      </p>
                    </div>
                  ))}
                </div>
              </Panel>

              <Panel className="border-0">
                <PanelHeader title="Final result" meta="At the flag" />
                <div className="divide-y divide-rule/60">
                  {race.results.slice(0, 6).map((result) => (
                    <div
                      key={result.driver_id}
                      className="flex items-center justify-between gap-2 px-3 py-1.5"
                    >
                      <span className="flex items-center gap-1.5">
                        <span className="readout w-5 text-xs text-ink-faint">
                          {result.finishing_position}
                        </span>
                        <span
                          className="h-3 w-[3px]"
                          style={{
                            backgroundColor: drivers.get(result.driver_id)?.colour,
                          }}
                        />
                        <span className="font-display text-tiny uppercase tracking-[0.09em] text-ink">
                          {result.code}
                        </span>
                        {result.positions_gained !== 0 ? (
                          <span
                            className={cn(
                              "readout text-micro",
                              result.positions_gained > 0 ? "text-ok" : "text-alert",
                            )}
                          >
                            {result.positions_gained > 0 ? "▲" : "▼"}
                            {Math.abs(result.positions_gained)}
                          </span>
                        ) : null}
                      </span>
                      <span className="readout text-xs text-ink-dim">
                        {result.finishing_position === 1
                          ? raceTime(result.total_time_s)
                          : gap(result.gap_to_winner_s, 1)}
                      </span>
                    </div>
                  ))}
                </div>
              </Panel>
            </div>
          </div>
        </>
      ) : null}
    </>
  );
}
