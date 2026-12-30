"use client";

/**
 * Main race intelligence dashboard.
 *
 * A simulated race is the substrate: the lap slider scrubs through it, the map
 * shows where the field is, the tower shows the order, and the pace chart shows
 * how the tyres are behaving. Everything on screen comes from one seeded
 * simulation, so the whole view is internally consistent and reproducible.
 */

import * as React from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { cn, gap, lapTime, num, pct } from "@/lib/format";
import { useAsync, useHotkey } from "@/lib/hooks/useApi";
import {
  useLapIndex,
  useLapTimeSeries,
  useRaceSimulation,
  useTrackPositions,
} from "@/lib/hooks/useRace";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { CircuitPicker, useDrivers } from "@/components/layout/Controls";
import { CircuitMap, MAP_MODES, MapLegend, type MapMode } from "@/components/circuit/CircuitMap";
import { StrategyTimeline, TimingTower } from "@/components/race/TimingTower";
import { Trace } from "@/components/charts/Charts";
import {
  Button,
  CompoundBadge,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Segmented,
  Stat,
  StatusDot,
} from "@/components/ui/primitives";

export default function DashboardPage() {
  const { circuitId, conditions, seed, driverA, setDriverA } = useSession();
  const [mode, setMode] = React.useState<MapMode>("SPEED");
  const [lap, setLap] = React.useState(1);
  const [playing, setPlaying] = React.useState(false);
  const [lapFraction, setLapFraction] = React.useState(0);

  const { data: circuit, error: circuitError, loading: circuitLoading, reload } =
    useAsync(() => api.circuit(circuitId, 2), [circuitId], {
      cacheKey: `circuit:${circuitId}`,
    });

  const { data: race, error: raceError, loading: raceLoading } = useRaceSimulation({
    circuitId,
    seed,
    conditions,
  });

  const { data: driverList } = useDrivers();
  const drivers = React.useMemo(
    () => new Map((driverList ?? []).map((driver) => [driver.id, driver])),
    [driverList],
  );

  const lapIndex = useLapIndex(race);
  const totalLaps = race?.race_laps ?? circuit?.race_laps ?? 50;

  // Clamp the lap whenever the race changes length underneath us.
  React.useEffect(() => {
    setLap((current) => Math.min(Math.max(1, current), totalLaps));
  }, [totalLaps]);

  const state = lapIndex.get(lap);

  const positions = useTrackPositions(
    state,
    lapFraction,
    circuit?.length_m ?? 5000,
    circuit?.reference_lap_time_s ?? 90,
    circuit?.track,
  );

  /* -- playback -------------------------------------------------------- */
  React.useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();

    const step = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      setLapFraction((previous) => {
        // One lap of the animation every 2.4 s of wall clock.
        const next = previous + dt / 2.4;
        if (next >= 1) {
          setLap((currentLap) => {
            if (currentLap >= totalLaps) {
              setPlaying(false);
              return currentLap;
            }
            return currentLap + 1;
          });
          return next % 1;
        }
        return next;
      });
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, totalLaps]);

  useHotkey(" ", (event) => {
    event.preventDefault();
    setPlaying((value) => !value);
  });
  useHotkey("arrowright", () => setLap((value) => Math.min(totalLaps, value + 1)), [totalLaps]);
  useHotkey("arrowleft", () => setLap((value) => Math.max(1, value - 1)));

  /* -- derived --------------------------------------------------------- */
  const focusRecord = state?.byDriver.get(driverA);
  const leader = state?.records[0];
  const activeSafetyCar = race?.safety_car_periods.find(
    (period) => lap >= period.start_lap && lap <= period.end_lap,
  );

  const trackStatus = activeSafetyCar
    ? { label: "Safety car", tone: "warn" as const }
    : lap >= totalLaps
      ? { label: "Chequered flag", tone: "ok" as const }
      : { label: "Green flag", tone: "ok" as const };

  const paceSeries = useLapTimeSeries(race, [driverA]);
  const focusPace = paceSeries.get(driverA);

  const mapDrivers = React.useMemo(() => {
    if (!state) return [];
    return state.records
      .filter((record) => record.status === "RUNNING")
      .map((record) => ({
        id: record.driver_id,
        code: drivers.get(record.driver_id)?.code ?? "",
        colour: drivers.get(record.driver_id)?.colour ?? "#5E666E",
        distance_m: positions.get(record.driver_id) ?? 0,
        position: record.position,
        compound: record.compound,
        inPit: record.in_pit,
        isPrimary: record.driver_id === driverA,
      }));
  }, [state, positions, drivers, driverA]);

  const recentEvents = React.useMemo(
    () =>
      (race?.events ?? [])
        .filter((event) => event.lap <= lap && event.lap > lap - 8)
        .slice(-7)
        .reverse(),
    [race, lap],
  );

  if (circuitError) {
    return (
      <>
        <PageHeader title="Dashboard" description="Race intelligence overview" />
        <div className="p-4">
          <ErrorState
            title="Circuit unavailable"
            message={circuitError.message}
            code={circuitError.code}
            hint={circuitError.hint}
            onRetry={reload}
          />
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Simulated race state, circuit map and field analysis. All values are model output from one seeded simulation."
      >
        <CircuitPicker />
        <div className="flex items-end gap-2">
          <div>
            <Label className="mb-1">Playback</Label>
            <div className="flex gap-1">
              <Button
                size="md"
                variant={playing ? "primary" : "default"}
                onClick={() => setPlaying((value) => !value)}
                title="Play / pause (Space)"
              >
                {playing ? "Pause" : "Play"}
              </Button>
              <Button
                size="md"
                onClick={() => {
                  setLap(1);
                  setLapFraction(0);
                  setPlaying(false);
                }}
              >
                Reset
              </Button>
            </div>
          </div>
        </div>
      </PageHeader>

      {/* ---- Race header strip ------------------------------------------ */}
      <div className="grid grid-cols-2 border-b border-rule bg-panel sm:grid-cols-4 xl:grid-cols-8">
        {[
          {
            label: "Grand Prix",
            value: circuit?.short_name ?? "—",
            sub: circuit?.country,
          },
          { label: "Session", value: "Race", sub: "Simulated" },
          {
            label: "Lap",
            value: `${lap} / ${totalLaps}`,
            sub: `${pct(lap / totalLaps, 0)} complete`,
          },
          {
            label: "Track temp",
            value: `${num(conditions.track_temp_c, 0)}°`,
            sub: `Air ${num(conditions.air_temp_c, 0)}°C`,
          },
          {
            label: "Conditions",
            value: conditions.is_wet ? "Wet" : "Dry",
            sub: `Rain ${pct(conditions.rain_probability, 0)}`,
          },
          {
            label: "Track status",
            value: trackStatus.label,
            tone: trackStatus.tone,
            sub: activeSafetyCar
              ? `Laps ${activeSafetyCar.start_lap}–${activeSafetyCar.end_lap}`
              : "Racing",
          },
          {
            label: "Leader",
            value: leader ? drivers.get(leader.driver_id)?.code ?? "—" : "—",
            sub: leader ? lapTime(leader.lap_time_s) : undefined,
          },
          {
            label: "Fastest lap",
            value: race ? lapTime(race.fastest_lap.time_s) : "—",
            sub: race
              ? `${drivers.get(race.fastest_lap.driver_id)?.code ?? ""} · L${race.fastest_lap.lap}`
              : undefined,
          },
        ].map((item) => (
          <div
            key={item.label}
            className="border-b border-r border-rule px-3 py-2 last:border-r-0 xl:border-b-0"
          >
            <Label className="mb-1 flex items-center gap-1.5">
              {item.label}
              {item.label === "Track status" ? (
                <StatusDot tone={trackStatus.tone} live={playing} />
              ) : null}
            </Label>
            <div
              className={cn(
                "readout truncate text-md",
                (item as any).tone === "warn" ? "text-warn" : "text-ink",
              )}
            >
              {item.value}
            </div>
            {item.sub ? (
              <div className="mt-0.5 truncate text-micro text-ink-ghost">{item.sub}</div>
            ) : null}
          </div>
        ))}
      </div>

      {/* ---- Lap scrubber ------------------------------------------------ */}
      <div className="flex items-center gap-3 border-b border-rule bg-void px-4 py-2">
        <Label className="shrink-0">Lap</Label>
        <input
          type="range"
          min={1}
          max={totalLaps}
          value={lap}
          onChange={(event) => {
            setLap(Number(event.target.value));
            setPlaying(false);
          }}
          aria-label="Race lap"
          className={cn(
            "h-1 flex-1 cursor-pointer appearance-none bg-rule-strong",
            "[&::-webkit-slider-thumb]:h-3.5 [&::-webkit-slider-thumb]:w-1",
            "[&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:bg-signal",
            "[&::-moz-range-thumb]:h-3.5 [&::-moz-range-thumb]:w-1 [&::-moz-range-thumb]:rounded-none",
            "[&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:bg-signal",
          )}
        />
        <span className="readout w-16 shrink-0 text-right text-xs text-ink">
          {lap} / {totalLaps}
        </span>
      </div>

      {/* ---- Main grid --------------------------------------------------- */}
      <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[minmax(0,1fr)_270px]">
        {/* Map column */}
        <div className="flex min-w-0 flex-col gap-px bg-rule">
          <Panel className="min-h-[440px] border-0">
            <PanelHeader
              title="Circuit"
              meta={
                circuit
                  ? `${circuit.name} · ${(circuit.length_m / 1000).toFixed(3)} km · ${circuit.corners.length} corners`
                  : undefined
              }
              actions={
                <>
                  <Segmented
                    size="sm"
                    ariaLabel="Map visualisation mode"
                    value={mode}
                    onChange={setMode}
                    options={MAP_MODES.filter((m) => m.value !== "DELTA")}
                  />
                  <ProvenanceTag provenance="MODEL_OUTPUT" />
                </>
              }
            />
            <div className="relative h-[420px]">
              {circuitLoading ? <LoadingPanel label="Integrating geometry" className="h-full" /> : null}
              {circuit ? (
                <CircuitMap
                  circuit={circuit}
                  mode={mode}
                  drivers={mapDrivers}
                  className="h-full"
                />
              ) : null}
            </div>
            {circuit ? (
              <div className="border-t border-rule">
                <MapLegend mode={mode} circuit={circuit} />
              </div>
            ) : null}
          </Panel>

          {/* Strategy + pace */}
          <div className="grid grid-cols-1 gap-px bg-rule lg:grid-cols-2">
            <Panel className="border-0">
              <PanelHeader
                title="Tyre strategy"
                meta={`${totalLaps} laps`}
                actions={<ProvenanceTag provenance="SIMULATED" />}
              />
              <div className="p-3">
                {race ? (
                  <StrategyTimeline
                    results={race.results}
                    drivers={drivers}
                    raceLaps={race.race_laps}
                    safetyCarPeriods={race.safety_car_periods}
                    highlightIds={[driverA]}
                  />
                ) : (
                  <LoadingPanel label="Simulating race" />
                )}
              </div>
            </Panel>

            <Panel className="border-0">
              <PanelHeader
                title="Race pace"
                meta={
                  focusPace
                    ? `${drivers.get(driverA)?.code ?? ""} · pit and SC laps excluded`
                    : undefined
                }
                actions={<ProvenanceTag provenance="SIMULATED" />}
              />
              <div className="p-3">
                {focusPace && focusPace.laps.length > 1 ? (
                  <Trace
                    height={132}
                    showX
                    formatX={(value) => `L${Math.round(value)}`}
                    formatY={(value) => value.toFixed(1)}
                    label="Lap time"
                    unit="s"
                    series={[
                      {
                        xs: focusPace.laps,
                        ys: focusPace.times,
                        colour: drivers.get(driverA)?.colour ?? "#D9FF47",
                        fill: true,
                      },
                    ]}
                  />
                ) : (
                  <LoadingPanel label="Simulating race" />
                )}
              </div>
            </Panel>
          </div>
        </div>

        {/* Right rail */}
        <div className="flex min-w-0 flex-col gap-px bg-rule">
          <Panel className="border-0">
            <PanelHeader
              title="Timing"
              meta={`Lap ${lap}`}
              actions={<StatusDot tone={trackStatus.tone} live={playing} />}
            />
            {raceLoading ? <LoadingPanel label="Simulating" /> : null}
            {raceError ? (
              <div className="p-3">
                <ErrorState message={raceError.message} code={raceError.code} hint={raceError.hint} />
              </div>
            ) : null}
            {state ? (
              <TimingTower
                records={state.records}
                drivers={drivers}
                selectedIds={[driverA]}
                onSelect={setDriverA}
                fastestLapDriverId={race?.fastest_lap.driver_id}
              />
            ) : null}
          </Panel>

          {/* Focus driver */}
          <Panel className="border-0">
            <PanelHeader
              title="Focus car"
              meta={drivers.get(driverA)?.name}
              actions={<ProvenanceTag provenance="SIMULATED" />}
            />
            {focusRecord ? (
              <div className="grid grid-cols-2 gap-3 p-3">
                <Stat label="Position" value={`P${focusRecord.position}`} />
                <Stat
                  label="Gap to leader"
                  value={focusRecord.position === 1 ? "LEAD" : gap(focusRecord.gap_to_leader_s)}
                  tone={focusRecord.position === 1 ? "signal" : "default"}
                />
                <Stat label="Last lap" value={lapTime(focusRecord.lap_time_s)} />
                <Stat label="Gap ahead" value={focusRecord.position === 1 ? "—" : gap(focusRecord.gap_to_ahead_s)} />
                <div>
                  <Label className="mb-1">Tyre</Label>
                  <CompoundBadge compound={focusRecord.compound} age={focusRecord.tyre_age} />
                </div>
                <Stat
                  label="Grip"
                  value={pct(focusRecord.tyre_grip_fraction, 1)}
                  tone={
                    focusRecord.tyre_grip_fraction > 0.96
                      ? "ok"
                      : focusRecord.tyre_grip_fraction > 0.92
                        ? "warn"
                        : "alert"
                  }
                />
                <Stat label="Fuel" value={num(focusRecord.fuel_kg, 1)} unit="kg" />
                <Stat label="Status" value={focusRecord.status} size="sm" tone="dim" />
              </div>
            ) : (
              <div className="p-3">
                <LoadingPanel label="Waiting for race" />
              </div>
            )}
            <div className="border-t border-rule p-3">
              <Link href="/telemetry">
                <Button size="sm" className="w-full">
                  Open telemetry
                </Button>
              </Link>
            </div>
          </Panel>

          {/* Event feed */}
          <Panel className="flex-1 border-0">
            <PanelHeader title="Race control" meta={`Last ${recentEvents.length} events`} />
            <div className="divide-y divide-rule/60">
              {recentEvents.length === 0 ? (
                <div className="px-3 py-4 text-micro text-ink-ghost">
                  No events in the last eight laps.
                </div>
              ) : null}
              {recentEvents.map((event, index) => (
                <div key={`${event.lap}-${index}`} className="flex gap-2 px-3 py-1.5">
                  <span className="readout w-7 shrink-0 text-micro text-ink-ghost">
                    L{event.lap}
                  </span>
                  <span className="min-w-0">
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
                    <span className="mt-0.5 block text-micro leading-snug text-ink-dim">
                      {event.description}
                    </span>
                  </span>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>

      {/* ---- Model footer ------------------------------------------------ */}
      {race ? (
        <div className="grid grid-cols-2 border-t border-rule bg-panel sm:grid-cols-4 lg:grid-cols-7">
          {[
            { label: "Seed", value: String(race.seed), sub: "Reproducible" },
            { label: "Pit loss", value: num(race.model_summary.pit_loss_s, 1), sub: "seconds" },
            {
              label: "Grip sensitivity",
              value: num(race.model_summary.grip_sensitivity_s_per_grip, 1),
              sub: "s per unit grip",
            },
            {
              label: "Fuel effect",
              value: num(race.model_summary.fuel_effect_s_per_kg * 1000, 1),
              sub: "ms per kg",
            },
            {
              label: "Tyre severity",
              value: num(race.model_summary.tyre_severity_index, 3),
              sub: "index 0–1",
            },
            {
              label: "Fuel per lap",
              value: num(race.model_summary.fuel_per_lap_kg, 2),
              sub: "kg",
            },
            {
              label: "Overtaking",
              value: pct(1 - race.model_summary.overtaking_difficulty, 0),
              sub: "ease index",
            },
          ].map((item) => (
            <div key={item.label} className="border-r border-rule px-3 py-2 last:border-r-0">
              <Label className="mb-1 truncate">{item.label}</Label>
              <div className="readout text-sm text-ink-dim">{item.value}</div>
              <div className="text-micro text-ink-ghost">{item.sub}</div>
            </div>
          ))}
        </div>
      ) : null}
    </>
  );
}
