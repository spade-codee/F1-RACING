"use client";

/**
 * Individual circuit intelligence.
 *
 * Everything the models know about one circuit, with the map, the speed trace
 * and the elevation profile all sharing a distance cursor so a corner can be
 * read across all three at once.
 */

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { cn, lapTime, num, pct } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { CircuitMap, MAP_MODES, MapLegend, type MapMode } from "@/components/circuit/CircuitMap";
import { ElevationProfile, Trace } from "@/components/charts/Charts";
import {
  BarMeter,
  Button,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Segmented,
  Stat,
} from "@/components/ui/primitives";

export default function CircuitDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id ?? "silverstone";
  const setCircuit = useSession((state) => state.setCircuit);

  const [mode, setMode] = React.useState<MapMode>("SPEED");
  const [cursor, setCursor] = React.useState<number | null>(null);

  const { data: circuit, error, loading, reload } = useAsync(
    () => api.circuit(id, 2),
    [id],
    { cacheKey: `circuit:${id}` },
  );
  const { data: elevation } = useAsync(() => api.circuitElevation(id, 3), [id], {
    cacheKey: `elevation:${id}`,
  });
  const { data: validation } = useAsync(() => api.circuitValidation(), [], {
    cacheKey: "validation",
  });

  const validationRow = validation?.rows.find((row) => row.circuit_id === id);

  const cursorCorner = React.useMemo(() => {
    if (cursor == null || !circuit) return null;
    let best = null as (typeof circuit.corners)[number] | null;
    let bestDistance = Infinity;
    for (const corner of circuit.corners) {
      const distance = Math.abs(corner.apex_distance_m - cursor);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = corner;
      }
    }
    return bestDistance < 200 ? best : null;
  }, [cursor, circuit]);

  const speedSeries = React.useMemo(() => {
    if (!circuit) return null;
    return {
      xs: circuit.track.map((point) => point.d),
      speed: circuit.track.map((point) => point.speed),
      throttle: circuit.track.map((point) => point.throttle),
      brake: circuit.track.map((point) => point.brake),
      lateral: circuit.track.map((point) => point.lateral_g),
    };
  }, [circuit]);

  if (error) {
    return (
      <>
        <PageHeader title="Circuit" />
        <div className="p-4">
          <ErrorState
            title="Circuit not found"
            message={error.message}
            code={error.code}
            hint={error.hint}
            onRetry={reload}
          />
          <div className="mt-3">
            <Link href="/circuits">
              <Button size="md">Back to circuits</Button>
            </Link>
          </div>
        </div>
      </>
    );
  }

  if (loading || !circuit) return <LoadingPanel label="Integrating geometry" className="py-24" />;

  return (
    <>
      <PageHeader
        title={circuit.short_name}
        description={`${circuit.name} · ${circuit.locality}, ${circuit.country}`}
      >
        <Link href="/circuits">
          <Button size="md" variant="ghost">
            All circuits
          </Button>
        </Link>
        <Button
          size="md"
          variant="primary"
          onClick={() => setCircuit(circuit.id)}
          title="Make this the active circuit across the platform"
        >
          Set as active
        </Button>
      </PageHeader>

      {/* ---- Key figures ------------------------------------------------- */}
      <div className="grid grid-cols-2 border-b border-rule bg-panel sm:grid-cols-4 xl:grid-cols-8">
        {[
          { label: "Length", value: (circuit.length_m / 1000).toFixed(3), unit: "km" },
          { label: "Corners", value: String(circuit.corner_count) },
          { label: "Race laps", value: String(circuit.race_laps) },
          { label: "Direction", value: circuit.direction === "CLOCKWISE" ? "CW" : "CCW" },
          { label: "Altitude", value: num(circuit.altitude_m, 0), unit: "m" },
          {
            label: "Elevation range",
            value: num(circuit.characteristics.elevation_range_m, 0),
            unit: "m",
          },
          { label: "DRS zones", value: String(circuit.drs_zones.length) },
          { label: "Pit loss", value: num(circuit.pit_lane_loss_s, 1), unit: "s" },
        ].map((item) => (
          <div key={item.label} className="border-b border-r border-rule px-3 py-2 last:border-r-0 xl:border-b-0">
            <Label className="mb-1 truncate">{item.label}</Label>
            <div className="readout text-md text-ink">
              {item.value}
              {item.unit ? <span className="ml-0.5 text-micro text-ink-ghost">{item.unit}</span> : null}
            </div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[minmax(0,1fr)_320px]">
        {/* ---- Map + traces --------------------------------------------- */}
        <div className="flex min-w-0 flex-col gap-px bg-rule">
          <Panel className="border-0">
            <PanelHeader
              title="Track map"
              meta={
                cursorCorner
                  ? `T${cursorCorner.number} ${cursorCorner.name} · ${Math.round(cursorCorner.apex_speed_kph)} kph apex · R${Math.round(cursorCorner.radius_m)}m`
                  : `${circuit.corners.length} corners · ${circuit.track.length} samples`
              }
              actions={
                <>
                  <Segmented
                    size="sm"
                    ariaLabel="Map mode"
                    value={mode}
                    onChange={setMode}
                    options={MAP_MODES.filter((m) => m.value !== "DELTA")}
                  />
                  <ProvenanceTag provenance="MODEL_OUTPUT" />
                </>
              }
            />
            <div className="h-[440px]">
              <CircuitMap
                circuit={circuit}
                mode={mode}
                cursorDistance={cursor}
                onCursorChange={setCursor}
                className="h-full"
              />
            </div>
            <div className="border-t border-rule">
              <MapLegend mode={mode} circuit={circuit} />
            </div>
          </Panel>

          {/* Traces */}
          {speedSeries ? (
            <Panel className="border-0">
              <PanelHeader
                title="Reference lap"
                meta={`${lapTime(circuit.reference_lap_time_s)} · half fuel · no DRS`}
                actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
              />
              <div className="space-y-2 px-3 py-2.5">
                <Trace
                  label="Speed"
                  unit="kph"
                  height={128}
                  cursorX={cursor}
                  onCursor={setCursor}
                  formatY={(v) => v.toFixed(0)}
                  series={[{ xs: speedSeries.xs, ys: speedSeries.speed, colour: "#D9FF47", fill: true }]}
                  zones={circuit.drs_zones.map((zone) => ({
                    from: zone.start_m,
                    to: zone.end_m,
                    colour: "rgba(217,255,71,0.06)",
                  }))}
                />
                <Trace
                  label="Throttle"
                  unit="%"
                  height={54}
                  cursorX={cursor}
                  onCursor={setCursor}
                  yMin={0}
                  yMax={100}
                  formatY={(v) => v.toFixed(0)}
                  series={[{ xs: speedSeries.xs, ys: speedSeries.throttle, colour: "#3DD68C" }]}
                />
                <Trace
                  label="Brake"
                  unit="%"
                  height={54}
                  cursorX={cursor}
                  onCursor={setCursor}
                  yMin={0}
                  yMax={100}
                  formatY={(v) => v.toFixed(0)}
                  series={[{ xs: speedSeries.xs, ys: speedSeries.brake, colour: "#FF4D4D" }]}
                />
                <Trace
                  label="Lateral load"
                  unit="g"
                  height={54}
                  showX
                  cursorX={cursor}
                  onCursor={setCursor}
                  formatX={(v) => `${(v / 1000).toFixed(1)}k`}
                  formatY={(v) => v.toFixed(1)}
                  series={[{ xs: speedSeries.xs, ys: speedSeries.lateral, colour: "#FFB020" }]}
                />
              </div>
            </Panel>
          ) : null}

          {/* Elevation */}
          {elevation && elevation.length > 0 ? (
            <Panel className="border-0">
              <PanelHeader
                title="Elevation profile"
                meta={`${num(circuit.characteristics.elevation_range_m, 1)} m range`}
                actions={<ProvenanceTag provenance="ESTIMATED" />}
              />
              <div className="px-3 py-2.5">
                <ElevationProfile
                  distances={elevation.map((point) => point.distance_m)}
                  elevations={elevation.map((point) => point.elevation_m)}
                  cursorX={cursor}
                  onCursor={setCursor}
                  corners={circuit.corners.map((corner) => ({
                    number: corner.number,
                    distance: corner.apex_distance_m,
                  }))}
                />
                <p className="mt-2 text-micro leading-relaxed text-ink-ghost">
                  Elevation is authored per segment as an approximation, not surveyed.
                  It is carried through the geometry but only weakly coupled to the
                  vehicle model.
                </p>
              </div>
            </Panel>
          ) : null}

          {/* Corner table */}
          <Panel className="border-0">
            <PanelHeader title="Corner analysis" meta="Solved from the reference lap" />
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px]">
                <thead>
                  <tr className="border-b border-rule">
                    {["T", "Name", "Type", "Dir", "Radius", "Entry", "Apex", "Exit", "Sector"].map(
                      (heading, index) => (
                        <th
                          key={heading}
                          className={cn(
                            "label-micro whitespace-nowrap px-3 py-1.5 font-normal",
                            index <= 1 ? "text-left" : "text-right",
                          )}
                        >
                          {heading}
                        </th>
                      ),
                    )}
                  </tr>
                </thead>
                <tbody>
                  {circuit.corners.map((corner) => (
                    <tr
                      key={corner.number}
                      onMouseEnter={() => setCursor(corner.apex_distance_m)}
                      onMouseLeave={() => setCursor(null)}
                      className={cn(
                        "cursor-pointer border-b border-rule/60 transition-colors hover:bg-raised",
                        cursorCorner?.number === corner.number && "bg-raised",
                      )}
                    >
                      <td className="readout px-3 py-1 text-xs text-ink-faint">{corner.number}</td>
                      <td className="px-3 py-1 text-xs text-ink">{corner.name}</td>
                      <td className="px-3 py-1 text-right">
                        <span
                          className={cn(
                            "font-display text-[9px] uppercase tracking-[0.1em]",
                            corner.kind === "SLOW"
                              ? "text-alert"
                              : corner.kind === "MEDIUM"
                                ? "text-warn"
                                : corner.kind === "FAST"
                                  ? "text-ok"
                                  : "text-info",
                          )}
                        >
                          {corner.kind}
                        </span>
                      </td>
                      <td className="px-3 py-1 text-right font-mono text-xs text-ink-faint">
                        {corner.direction === "LEFT" ? "L" : "R"}
                      </td>
                      <td className="readout px-3 py-1 text-right text-xs text-ink-dim">
                        {Math.round(corner.radius_m)}m
                      </td>
                      <td className="readout px-3 py-1 text-right text-xs text-ink-faint">
                        {Math.round(corner.entry_speed_kph)}
                      </td>
                      <td className="readout px-3 py-1 text-right text-xs text-ink">
                        {Math.round(corner.apex_speed_kph)}
                      </td>
                      <td className="readout px-3 py-1 text-right text-xs text-ink-faint">
                        {Math.round(corner.exit_speed_kph)}
                      </td>
                      <td className="readout px-3 py-1 text-right text-xs text-ink-ghost">
                        S{corner.sector}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>

        {/* ---- Right rail ------------------------------------------------ */}
        <div className="flex min-w-0 flex-col gap-px bg-rule">
          <Panel className="border-0">
            <PanelHeader
              title="Circuit characteristics"
              actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
            />
            <div className="space-y-2 p-3">
              <BarMeter
                label="High speed"
                value={circuit.characteristics.high_speed_fraction}
                valueLabel={pct(circuit.characteristics.high_speed_fraction, 0)}
              />
              <BarMeter
                label="Full throttle"
                value={circuit.characteristics.full_throttle_fraction}
                valueLabel={pct(circuit.characteristics.full_throttle_fraction, 0)}
              />
              <BarMeter
                label="Braking demand"
                value={circuit.characteristics.braking_energy_index}
                colour="#FF4D4D"
                valueLabel={pct(circuit.characteristics.braking_energy_index, 0)}
              />
              <BarMeter
                label="Tyre energy"
                value={circuit.characteristics.tyre_energy_index}
                colour="#FFB020"
                valueLabel={pct(circuit.characteristics.tyre_energy_index, 0)}
              />
              <BarMeter
                label="Downforce"
                value={circuit.characteristics.downforce_demand}
                colour="#4DA3FF"
                valueLabel={pct(circuit.characteristics.downforce_demand, 0)}
              />
              <BarMeter
                label="Overtaking"
                value={circuit.characteristics.overtaking_index}
                colour="#3DD68C"
                valueLabel={pct(circuit.characteristics.overtaking_index, 0)}
              />
              <p className="pt-1 text-micro leading-relaxed text-ink-ghost">
                Each index is a documented functional of the solved speed profile,
                normalised against reference bounds. These are model outputs with
                stated definitions, not editorial ratings.
              </p>
            </div>
          </Panel>

          <Panel className="border-0">
            <PanelHeader title="Performance" actions={<ProvenanceTag provenance="MODEL_OUTPUT" />} />
            <div className="grid grid-cols-2 gap-3 p-3">
              <Stat label="Modelled quali" value={lapTime(circuit.modelled_qualifying_lap_s)} size="sm" />
              <Stat label="Reference lap" value={lapTime(circuit.reference_lap_time_s)} size="sm" />
              <Stat label="Top speed" value={num(circuit.top_speed_kph, 0)} unit="kph" size="sm" />
              <Stat label="Min speed" value={num(circuit.min_speed_kph, 0)} unit="kph" size="sm" />
              <Stat label="Average" value={num(circuit.average_speed_kph, 0)} unit="kph" size="sm" />
              <Stat
                label="Grip sensitivity"
                value={num(circuit.grip_sensitivity_s_per_grip, 1)}
                unit="s"
                size="sm"
                title="Seconds per unit of tyre grip fraction at this circuit"
              />
              <Stat
                label="Fuel effect"
                value={num(circuit.fuel_effect_s_per_kg * 1000, 1)}
                unit="ms/kg"
                size="sm"
              />
              <Stat label="Sectors" value={circuit.reference_sector_times_s.map((t) => t.toFixed(1)).join(" / ")} size="sm" />
            </div>
          </Panel>

          {/* Validation */}
          {validationRow ? (
            <Panel className="border-0">
              <PanelHeader title="Validation" actions={<ProvenanceTag provenance="PUBLIC" />} />
              <div className="space-y-2.5 p-3">
                <div className="grid grid-cols-2 gap-3">
                  <Stat
                    label="Modelled quali"
                    value={lapTime(validationRow.modelled_qualifying_s)}
                    size="sm"
                  />
                  <Stat
                    label="Lap record"
                    value={lapTime(validationRow.published_lap_record_s)}
                    size="sm"
                    tone="dim"
                  />
                </div>
                <div>
                  <Label className="mb-1">Relative error</Label>
                  <div
                    className={cn(
                      "readout text-lg",
                      validationRow.relative_error == null
                        ? "text-ink-ghost"
                        : Math.abs(validationRow.relative_error) < 0.035
                          ? "text-ok"
                          : "text-warn",
                    )}
                  >
                    {validationRow.relative_error == null
                      ? "—"
                      : `${validationRow.relative_error > 0 ? "+" : "−"}${pct(Math.abs(validationRow.relative_error), 2)}`}
                  </div>
                </div>
                {validationRow.lap_record_holder ? (
                  <p className="text-micro text-ink-ghost">
                    Record: {validationRow.lap_record_holder}, {validationRow.lap_record_year}
                  </p>
                ) : null}
                <p className="border-l border-rule-strong pl-2 text-micro leading-relaxed text-ink-faint">
                  {validationRow.note}
                </p>
              </div>
            </Panel>
          ) : null}

          {/* DRS zones */}
          <Panel className="border-0">
            <PanelHeader title="DRS zones" meta={`${circuit.drs_zones.length} zones`} />
            <div className="divide-y divide-rule/60">
              {circuit.drs_zones.map((zone) => (
                <div key={zone.name} className="flex items-center justify-between gap-2 px-3 py-2">
                  <span className="min-w-0">
                    <span className="block truncate text-xs text-ink">{zone.name}</span>
                    <span className="block text-micro text-ink-ghost">
                      {(zone.start_m / 1000).toFixed(2)}–{(zone.end_m / 1000).toFixed(2)} km
                    </span>
                  </span>
                  <span className="readout shrink-0 text-xs text-signal">
                    {Math.round(zone.length_m)}m
                  </span>
                </div>
              ))}
            </div>
          </Panel>

          {/* Notes */}
          {circuit.notes ? (
            <Panel className="border-0">
              <PanelHeader title="Engineering notes" />
              <p className="p-3 text-micro leading-relaxed text-ink-faint">{circuit.notes}</p>
            </Panel>
          ) : null}

          {/* Assumptions */}
          <Panel className="border-0">
            <PanelHeader title="Assumptions" actions={<ProvenanceTag provenance="MODEL_OUTPUT" />} />
            <div className="space-y-2.5 p-3">
              <p className="text-micro font-medium text-ink-dim">
                {circuit.assumptions.model_name}
              </p>
              <ul className="space-y-1">
                {circuit.assumptions.assumptions.map((item) => (
                  <li
                    key={item}
                    className="border-l border-rule-strong pl-2 text-micro leading-relaxed text-ink-ghost"
                  >
                    {item}
                  </li>
                ))}
              </ul>
              <Label className="text-warn">Limitations</Label>
              <ul className="space-y-1">
                {circuit.assumptions.limitations.map((item) => (
                  <li
                    key={item}
                    className="border-l border-warn/30 pl-2 text-micro leading-relaxed text-ink-ghost"
                  >
                    {item}
                  </li>
                ))}
              </ul>
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}
