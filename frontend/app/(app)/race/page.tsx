"use client";

/**
 * Live race view.
 *
 * The pit-wall screen: current order, the focus car's state, the tyre
 * projection for the next five laps, and the race engineer wired to that exact
 * situation. The engineer's inputs are the same values shown on screen, so a
 * user can check its arithmetic against the panel beside it.
 */

import * as React from "react";
import { api } from "@/lib/api";
import { cn, gap, lapTime, num, pct } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { useLapIndex, useRaceSimulation, useTrackPositions } from "@/lib/hooks/useRace";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { CircuitPicker, useDrivers } from "@/components/layout/Controls";
import { CircuitMap, type MapMode } from "@/components/circuit/CircuitMap";
import { TimingTower } from "@/components/race/TimingTower";
import { EngineerPanel } from "@/components/engineer/EngineerPanel";
import {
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

export default function RacePage() {
  const { circuitId, conditions, seed, driverA, setDriverA } = useSession();
  const [lap, setLap] = React.useState(20);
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

  React.useEffect(() => {
    setLap((current) => Math.min(Math.max(1, current), totalLaps));
  }, [totalLaps]);

  const state = lapIndex.get(lap);
  const focus = state?.byDriver.get(driverA);

  const positions = useTrackPositions(
    state,
    0.35,
    circuit?.length_m ?? 5000,
    circuit?.reference_lap_time_s ?? 90,
    circuit?.track,
  );

  /* Tyre projection for the focus car, five laps ahead. */
  const { data: projection } = useAsync(
    () =>
      api.tyreProjection({
        circuit_id: circuitId,
        driver_id: driverA,
        compound: focus?.compound ?? "MEDIUM",
        current_age_laps: focus?.tyre_age ?? 0,
        laps_ahead: 5,
        track_temp_c: conditions.track_temp_c,
        fuel_kg: focus?.fuel_kg ?? 50,
      }),
    [circuitId, driverA, focus?.compound, focus?.tyre_age, conditions.track_temp_c],
    { enabled: !!focus },
  );

  const mapDrivers = React.useMemo(() => {
    if (!state) return [];
    return state.records
      .filter((record) => record.status === "RUNNING")
      .map((record) => ({
        id: record.driver_id,
        code: drivers.get(record.driver_id)?.code ?? "",
        colour: drivers.get(record.driver_id)?.colour ?? "#5E666E",
        distance_m: positions.get(record.driver_id) ?? 0,
        inPit: record.in_pit,
        isPrimary: record.driver_id === driverA,
      }));
  }, [state, positions, drivers, driverA]);

  const activeSafetyCar = race?.safety_car_periods.find(
    (period) => lap >= period.start_lap && lap <= period.end_lap,
  );

  return (
    <>
      <PageHeader
        title="Race"
        description="Pit-wall view of a simulated race, with the engineer wired to the focus car's actual state."
      >
        <CircuitPicker />
        <div className="flex min-w-[220px] flex-1 items-end gap-2">
          <div className="flex-1">
            <Label className="mb-1">Lap {lap} of {totalLaps}</Label>
            <input
              type="range"
              min={1}
              max={totalLaps}
              value={lap}
              onChange={(event) => setLap(Number(event.target.value))}
              aria-label="Race lap"
              className={cn(
                "h-1 w-full cursor-pointer appearance-none bg-rule-strong",
                "[&::-webkit-slider-thumb]:h-3.5 [&::-webkit-slider-thumb]:w-1",
                "[&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:bg-signal",
                "[&::-moz-range-thumb]:h-3.5 [&::-moz-range-thumb]:w-1",
                "[&::-moz-range-thumb]:rounded-none [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:bg-signal",
              )}
            />
          </div>
        </div>
      </PageHeader>

      {error ? (
        <div className="p-4">
          <ErrorState message={error.message} code={error.code} hint={error.hint} />
        </div>
      ) : null}
      {loading && !race ? <LoadingPanel label="Simulating race" className="py-20" /> : null}

      {race && circuit ? (
        <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[248px_minmax(0,1fr)_380px]">
          {/* Timing */}
          <Panel className="border-0">
            <PanelHeader
              title="Order"
              meta={`Lap ${lap}`}
              actions={
                activeSafetyCar ? (
                  <span className="flex items-center gap-1">
                    <StatusDot tone="warn" live />
                    <span className="font-display text-[9px] uppercase tracking-[0.1em] text-warn">
                      SC
                    </span>
                  </span>
                ) : (
                  <StatusDot tone="ok" />
                )
              }
            />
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

          {/* Map + focus */}
          <div className="flex min-w-0 flex-col gap-px bg-rule">
            <Panel className="border-0">
              <PanelHeader
                title="Track"
                meta={circuit.short_name}
                actions={
                  <Segmented
                    size="sm"
                    ariaLabel="Map mode"
                    value={mode}
                    onChange={setMode}
                    options={[
                      { value: "SPEED", label: "Speed" },
                      { value: "TYRE_LOAD", label: "Load" },
                      { value: "SECTOR", label: "Sector" },
                    ]}
                  />
                }
              />
              <div className="h-[360px]">
                <CircuitMap
                  circuit={circuit}
                  mode={mode}
                  drivers={mapDrivers}
                  showCorners={false}
                  className="h-full"
                />
              </div>
            </Panel>

            {/* Focus car state */}
            {focus ? (
              <Panel className="border-0">
                <PanelHeader
                  title="Focus car"
                  meta={drivers.get(driverA)?.name}
                  actions={<ProvenanceTag provenance="SIMULATED" />}
                />
                <div className="grid grid-cols-3 gap-3 p-3 sm:grid-cols-6">
                  <Stat label="Position" value={`P${focus.position}`} />
                  <Stat label="Last lap" value={lapTime(focus.lap_time_s)} />
                  <Stat
                    label="Gap ahead"
                    value={focus.position === 1 ? "LEAD" : gap(focus.gap_to_ahead_s)}
                  />
                  <Stat
                    label="Gap to leader"
                    value={focus.position === 1 ? "—" : gap(focus.gap_to_leader_s)}
                  />
                  <div>
                    <Label className="mb-1">Tyre</Label>
                    <CompoundBadge compound={focus.compound} age={focus.tyre_age} />
                  </div>
                  <Stat label="Fuel" value={num(focus.fuel_kg, 1)} unit="kg" />
                </div>
              </Panel>
            ) : null}

            {/* Tyre projection */}
            {projection ? (
              <Panel className="border-0">
                <PanelHeader
                  title="Tyre projection"
                  meta={`${projection.compound} · ${projection.current_age_laps} laps · five laps ahead`}
                  actions={<ProvenanceTag provenance="ESTIMATED" />}
                />
                <div className="grid grid-cols-2 gap-4 p-3 sm:grid-cols-4 lg:grid-cols-7">
                  <Stat
                    label="Grip now"
                    value={pct(projection.current_grip_fraction, 1)}
                    tone={projection.current_grip_fraction > 0.95 ? "ok" : "warn"}
                  />
                  <Stat
                    label="Grip in 5"
                    value={pct(projection.projected_grip_fraction, 1)}
                    tone={projection.projected_grip_fraction > 0.94 ? "ok" : "warn"}
                  />
                  <Stat
                    label="Degradation"
                    value={num(projection.degradation_rate_s_per_lap, 3)}
                    unit="s/lap"
                  />
                  <Stat
                    label="Extra loss"
                    value={`+${num(projection.additional_loss_s, 2)}`}
                    unit="s"
                    tone="warn"
                  />
                  <Stat
                    label="Usable life"
                    value={num(projection.usable_life_laps, 0)}
                    unit="laps"
                  />
                  <Stat label="Condition" value={projection.condition} size="sm" />
                  <Stat
                    label="Confidence"
                    value={pct(projection.confidence, 0)}
                    size="sm"
                    tone={projection.confidence > 0.7 ? "ok" : "warn"}
                  />
                </div>

                {/* The model's working, broken out */}
                <div className="border-t border-rule px-3 py-2">
                  <Label className="mb-1.5">Degradation breakdown</Label>
                  <div className="flex flex-wrap gap-x-5 gap-y-1">
                    {[
                      { label: "Warm-up", key: "warmup_deficit" },
                      { label: "Linear wear", key: "linear_wear" },
                      { label: "Cliff", key: "cliff" },
                      { label: "Temperature", key: "temperature" },
                      { label: "Compound offset", key: "compound_offset" },
                      { label: "Severity ×", key: "severity_multiplier" },
                      { label: "Grip sens.", key: "grip_sensitivity_s_per_grip" },
                    ].map((item) => (
                      <span key={item.key} className="flex items-baseline gap-1.5">
                        <span className="label-micro">{item.label}</span>
                        <span className="readout text-micro text-ink-dim">
                          {num(projection.breakdown[item.key] ?? 0, item.key.includes("sens") ? 1 : 4)}
                        </span>
                      </span>
                    ))}
                  </div>
                </div>
              </Panel>
            ) : null}
          </div>

          {/* Engineer */}
          <div className="flex min-w-0 flex-col gap-px bg-rule">
            {focus ? (
              <EngineerPanel
                circuitId={circuitId}
                driverId={driverA}
                currentLap={lap}
                position={focus.position}
                compound={focus.compound}
                tyreAge={focus.tyre_age}
                gapAhead={focus.position === 1 ? null : focus.gap_to_ahead_s}
                conditions={conditions}
                className="border-0"
              />
            ) : null}
          </div>
        </div>
      ) : null}
    </>
  );
}
