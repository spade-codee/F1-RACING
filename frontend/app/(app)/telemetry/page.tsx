"use client";

/**
 * Telemetry analysis.
 *
 * The defining interaction: one cursor, shared by every trace and by the track
 * map. Move it anywhere and every channel plus the corresponding point on the
 * circuit updates together. That synchronisation is what turns a stack of
 * charts into an analysis tool -- you stop reading "speed dips at 3.2 km" and
 * start reading "he is slower through Stowe".
 */

import * as React from "react";
import { api } from "@/lib/api";
import { cn, delta as formatDelta, lapTime, num } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { CircuitPicker, DriverPicker, useDrivers } from "@/components/layout/Controls";
import { CircuitMap, MapLegend, type MapMode } from "@/components/circuit/CircuitMap";
import { DeltaChart, Trace } from "@/components/charts/Charts";
import {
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

const CHANNELS = [
  { key: "speed_kph", label: "Speed", unit: "kph", height: 128 },
  { key: "throttle_pct", label: "Throttle", unit: "%", height: 62 },
  { key: "brake_pct", label: "Brake", unit: "%", height: 62 },
  { key: "gear", label: "Gear", unit: "", height: 56, step: true },
  { key: "rpm", label: "RPM", unit: "", height: 62 },
  { key: "lateral_g", label: "Lateral", unit: "g", height: 62 },
] as const;

export default function TelemetryPage() {
  const { circuitId, driverA, driverB, swapDrivers } = useSession();
  const [cursor, setCursor] = React.useState<number | null>(null);
  const [mapMode, setMapMode] = React.useState<MapMode>("SPEED");
  const [compoundA, setCompoundA] = React.useState("SOFT");
  const [compoundB, setCompoundB] = React.useState("SOFT");

  const { data: circuit } = useAsync(() => api.circuit(circuitId, 2), [circuitId], {
    cacheKey: `circuit:${circuitId}`,
  });

  const { data: comparison, error, loading, reload } = useAsync(
    () =>
      api.telemetryCompare(circuitId, driverA, driverB, {
        compoundA,
        compoundB,
      }),
    [circuitId, driverA, driverB, compoundA, compoundB],
  );

  const { data: driverList } = useDrivers();
  const drivers = React.useMemo(
    () => new Map((driverList ?? []).map((d) => [d.id, d])),
    [driverList],
  );

  const colourA = drivers.get(driverA)?.colour ?? "#D9FF47";
  const colourB = drivers.get(driverB)?.colour ?? "#9AA3AC";

  /** The corner the cursor is currently in, for the readout header. */
  const cursorCorner = React.useMemo(() => {
    if (cursor == null || !circuit) return null;
    let best: (typeof circuit.corners)[number] | null = null;
    let bestDistance = Infinity;
    for (const corner of circuit.corners) {
      const distance = Math.abs(corner.apex_distance_m - cursor);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = corner;
      }
    }
    return bestDistance < 180 ? best : null;
  }, [cursor, circuit]);

  const cursorSector = React.useMemo(() => {
    if (cursor == null || !circuit) return null;
    const [s1, s2] = circuit.sector_boundaries_m;
    return cursor < s1 ? 1 : cursor < s2 ? 2 : 3;
  }, [cursor, circuit]);

  const drsZones = React.useMemo(
    () =>
      (circuit?.drs_zones ?? []).map((zone) => ({
        from: zone.start_m,
        to: zone.end_m,
        colour: "rgba(217,255,71,0.05)",
        label: zone.name,
      })),
    [circuit],
  );

  return (
    <>
      <PageHeader
        title="Telemetry"
        description="Synthetic telemetry derived from the lap-time model. Move the cursor on any trace or on the map and every channel follows."
      >
        <CircuitPicker />
        <DriverPicker slot="A" />
        <Button
          size="md"
          className="mb-px self-end"
          onClick={swapDrivers}
          title="Swap the two drivers"
        >
          Swap
        </Button>
        <DriverPicker slot="B" />
      </PageHeader>

      {error ? (
        <div className="p-4">
          <ErrorState
            title="Telemetry unavailable"
            message={error.message}
            code={error.code}
            hint={error.hint}
            onRetry={reload}
          />
        </div>
      ) : null}

      {loading && !comparison ? <LoadingPanel label="Solving both laps" className="py-20" /> : null}

      {comparison && circuit ? (
        <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[minmax(0,1fr)_minmax(0,440px)]">
          {/* ---- Traces column ------------------------------------------ */}
          <div className="flex min-w-0 flex-col gap-px bg-rule">
            {/* Lap summary */}
            <Panel className="border-0">
              <PanelHeader
                title="Lap comparison"
                meta={`${circuit.short_name} · flying lap · low fuel`}
                actions={<ProvenanceTag provenance="SIMULATED" />}
              />
              <div className="grid grid-cols-2 divide-x divide-rule sm:grid-cols-4">
                {[comparison.lap_a, comparison.lap_b].map((lap, index) => (
                  <React.Fragment key={lap.driver_id}>
                    <div className="px-3 py-2.5">
                      <div className="mb-1.5 flex items-center gap-1.5">
                        <span
                          className="h-3 w-[3px]"
                          style={{ backgroundColor: index === 0 ? colourA : colourB }}
                        />
                        <span className="font-display text-tiny uppercase tracking-[0.1em] text-ink">
                          {lap.driver_code}
                        </span>
                      </div>
                      <div className="readout text-lg text-ink">{lapTime(lap.lap_time_s)}</div>
                      <div className="mt-0.5 text-micro text-ink-ghost">
                        {drivers.get(lap.driver_id)?.team_name}
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-x-3 gap-y-2 px-3 py-2.5">
                      <Stat label="Top" value={num(lap.top_speed_kph, 0)} unit="kph" size="sm" />
                      <Stat label="Min" value={num(lap.min_speed_kph, 0)} unit="kph" size="sm" />
                      <Stat label="Full throttle" value={num(lap.full_throttle_pct, 0)} unit="%" size="sm" />
                      <Stat label="Braking" value={num(lap.braking_pct, 0)} unit="%" size="sm" />
                    </div>
                  </React.Fragment>
                ))}
              </div>
            </Panel>

            {/* Sector breakdown */}
            <Panel className="border-0">
              <PanelHeader
                title="Sector analysis"
                meta={`Total ${formatDelta(comparison.delta.total_delta_s)}s`}
                actions={
                  <span
                    className={cn(
                      "readout text-sm",
                      comparison.delta.total_delta_s < 0 ? "text-ok" : "text-alert",
                    )}
                  >
                    {formatDelta(comparison.delta.total_delta_s)}
                  </span>
                }
              />
              <div className="grid grid-cols-3 divide-x divide-rule">
                {comparison.delta.sectors.map((sector) => {
                  const faster = sector.delta_s < 0;
                  return (
                    <div key={sector.sector} className="px-3 py-2.5">
                      <Label className="mb-1.5">Sector {sector.sector}</Label>
                      <div className="space-y-1">
                        <div className="flex items-baseline justify-between gap-2">
                          <span className="font-display text-micro uppercase tracking-[0.08em] text-ink-faint">
                            {comparison.lap_a.driver_code}
                          </span>
                          <span className="readout text-xs text-ink">
                            {sector.driver_a_s.toFixed(3)}
                          </span>
                        </div>
                        <div className="flex items-baseline justify-between gap-2">
                          <span className="font-display text-micro uppercase tracking-[0.08em] text-ink-faint">
                            {comparison.lap_b.driver_code}
                          </span>
                          <span className="readout text-xs text-ink-dim">
                            {sector.driver_b_s.toFixed(3)}
                          </span>
                        </div>
                        <div className="flex items-baseline justify-between gap-2 border-t border-rule pt-1">
                          <span className="label-micro">Delta</span>
                          <span
                            className={cn(
                              "readout text-xs",
                              faster ? "text-ok" : "text-alert",
                            )}
                          >
                            {formatDelta(sector.delta_s)}
                          </span>
                        </div>
                      </div>
                      {/* Signed bar: length is the delta, side is who is ahead */}
                      <div className="relative mt-2 h-1 bg-rule">
                        <div
                          className={cn(
                            "absolute top-0 h-full",
                            faster ? "right-1/2 bg-ok" : "left-1/2 bg-alert",
                          )}
                          style={{
                            width: `${Math.min(50, (Math.abs(sector.delta_s) / 0.6) * 50)}%`,
                          }}
                        />
                        <div className="absolute left-1/2 top-0 h-full w-px bg-ink-ghost" />
                      </div>
                    </div>
                  );
                })}
              </div>
            </Panel>

            {/* Delta trace */}
            <Panel className="border-0">
              <PanelHeader
                title="Delta trace"
                meta={
                  comparison.delta.biggest_gain_corner
                    ? `Biggest gain at ${comparison.delta.biggest_gain_corner} · biggest loss at ${comparison.delta.biggest_loss_corner}`
                    : undefined
                }
              />
              <div className="px-3 py-2.5">
                <DeltaChart
                  xs={comparison.delta.distance_m}
                  ys={comparison.delta.delta_s}
                  cursorX={cursor}
                  onCursor={setCursor}
                  labelA={comparison.lap_a.driver_code}
                  labelB={comparison.lap_b.driver_code}
                />
              </div>
            </Panel>

            {/* Channel stack */}
            <Panel className="border-0">
              <PanelHeader
                title="Channels"
                meta={`${comparison.lap_a.distance_m.length} samples · distance domain`}
                actions={<ProvenanceTag provenance="SIMULATED" />}
              />
              <div className="space-y-2 px-3 py-2.5">
                {CHANNELS.map((channel, index) => (
                  <Trace
                    key={channel.key}
                    label={channel.label}
                    unit={channel.unit}
                    height={channel.height}
                    step={"step" in channel ? channel.step : false}
                    showX={index === CHANNELS.length - 1}
                    formatX={(value) => `${(value / 1000).toFixed(1)}k`}
                    formatY={(value) =>
                      channel.key === "rpm"
                        ? `${(value / 1000).toFixed(0)}k`
                        : value.toFixed(channel.key === "lateral_g" ? 1 : 0)
                    }
                    cursorX={cursor}
                    onCursor={setCursor}
                    zones={channel.key === "speed_kph" ? drsZones : undefined}
                    series={[
                      {
                        xs: comparison.lap_a.distance_m,
                        ys: comparison.lap_a[channel.key] as number[],
                        colour: colourA,
                      },
                      {
                        xs: comparison.lap_b.distance_m,
                        ys: comparison.lap_b[channel.key] as number[],
                        colour: colourB,
                        dashed: true,
                      },
                    ]}
                  />
                ))}
              </div>
            </Panel>
          </div>

          {/* ---- Map column --------------------------------------------- */}
          <div className="flex min-w-0 flex-col gap-px bg-rule">
            <Panel className="border-0 xl:sticky xl:top-[57px]">
              <PanelHeader
                title="Track"
                meta={circuit.short_name}
                actions={
                  <Segmented
                    size="sm"
                    ariaLabel="Map mode"
                    value={mapMode}
                    onChange={setMapMode}
                    options={[
                      { value: "SPEED", label: "Speed" },
                      { value: "DELTA", label: "Delta" },
                      { value: "BRAKING", label: "Brake" },
                      { value: "SECTOR", label: "Sector" },
                    ]}
                  />
                }
              />

              {/* Cursor readout */}
              <div className="grid grid-cols-4 divide-x divide-rule border-b border-rule">
                <div className="px-2.5 py-2">
                  <Label className="mb-1">Distance</Label>
                  <div className="readout text-sm text-ink">
                    {cursor != null ? `${(cursor / 1000).toFixed(3)}` : "—"}
                    <span className="ml-0.5 text-micro text-ink-ghost">km</span>
                  </div>
                </div>
                <div className="px-2.5 py-2">
                  <Label className="mb-1">Corner</Label>
                  <div className="readout truncate text-sm text-signal">
                    {cursorCorner ? `T${cursorCorner.number}` : "—"}
                  </div>
                  <div className="truncate text-micro text-ink-ghost">
                    {cursorCorner?.name ?? "On a straight"}
                  </div>
                </div>
                <div className="px-2.5 py-2">
                  <Label className="mb-1">Sector</Label>
                  <div className="readout text-sm text-ink">
                    {cursorSector ? `S${cursorSector}` : "—"}
                  </div>
                </div>
                <div className="px-2.5 py-2">
                  <Label className="mb-1">Delta here</Label>
                  <div className="readout text-sm text-ink">
                    {cursor != null
                      ? (() => {
                          const xs = comparison.delta.distance_m;
                          const index = Math.round(
                            ((cursor - xs[0]) / Math.max(1, xs[xs.length - 1] - xs[0])) *
                              (xs.length - 1),
                          );
                          const value =
                            comparison.delta.delta_s[
                              Math.max(0, Math.min(xs.length - 1, index))
                            ];
                          return (
                            <span className={value < 0 ? "text-ok" : "text-alert"}>
                              {formatDelta(value)}
                            </span>
                          );
                        })()
                      : "—"}
                  </div>
                </div>
              </div>

              <div className="h-[400px]">
                <CircuitMap
                  circuit={circuit}
                  mode={mapMode}
                  cursorDistance={cursor}
                  onCursorChange={setCursor}
                  deltaTrace={comparison.delta}
                  className="h-full"
                />
              </div>
              <div className="border-t border-rule">
                <MapLegend mode={mapMode} circuit={circuit} />
              </div>
            </Panel>

            {/* Corner table */}
            <Panel className="border-0">
              <PanelHeader title="Corner speeds" meta="Model output on approximate geometry" />
              <div className="max-h-[320px] overflow-y-auto">
                <table className="w-full">
                  <thead className="sticky top-0 bg-panel">
                    <tr className="border-b border-rule">
                      {["T", "Corner", "Apex", "Type"].map((heading, index) => (
                        <th
                          key={heading}
                          className={cn(
                            "label-micro px-2.5 py-1.5 font-normal",
                            index >= 2 ? "text-right" : "text-left",
                          )}
                        >
                          {heading}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {circuit.corners.map((corner) => (
                      <tr
                        key={corner.number}
                        onMouseEnter={() => setCursor(corner.apex_distance_m)}
                        className={cn(
                          "cursor-pointer border-b border-rule/60 transition-colors hover:bg-raised",
                          cursorCorner?.number === corner.number && "bg-raised",
                        )}
                      >
                        <td className="readout px-2.5 py-1 text-xs text-ink-faint">
                          {corner.number}
                        </td>
                        <td className="truncate px-2.5 py-1 text-xs text-ink">{corner.name}</td>
                        <td className="readout px-2.5 py-1 text-right text-xs text-ink-dim">
                          {Math.round(corner.apex_speed_kph)}
                        </td>
                        <td className="px-2.5 py-1 text-right">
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
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            {/* Assumptions */}
            <Panel className="border-0">
              <PanelHeader
                title="Model assumptions"
                actions={<ProvenanceTag provenance="SIMULATED" />}
              />
              <div className="space-y-2 px-3 py-2.5">
                <p className="text-micro leading-relaxed text-ink-faint">
                  {comparison.lap_a.assumptions.model_name}
                </p>
                <ul className="space-y-1">
                  {comparison.lap_a.assumptions.assumptions.slice(0, 3).map((item) => (
                    <li
                      key={item}
                      className="border-l border-rule-strong pl-2 text-micro leading-relaxed text-ink-ghost"
                    >
                      {item}
                    </li>
                  ))}
                </ul>
                <div className="pt-1">
                  <Label className="mb-1 text-warn">Limitations</Label>
                  <ul className="space-y-1">
                    {comparison.lap_a.assumptions.limitations.slice(0, 2).map((item) => (
                      <li
                        key={item}
                        className="border-l border-warn/30 pl-2 text-micro leading-relaxed text-ink-ghost"
                      >
                        {item}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            </Panel>
          </div>
        </div>
      ) : null}
    </>
  );
}
