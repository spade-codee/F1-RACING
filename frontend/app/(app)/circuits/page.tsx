"use client";

/**
 * Circuit explorer.
 *
 * A comparison grid rather than a gallery: the point is not to admire five
 * track shapes but to see how they differ. Each card shows the same
 * model-derived fingerprint, so the differences read across the row.
 */

import * as React from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { cn, lapTime, num, pct } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { PageHeader } from "@/components/layout/AppShell";
import { CircuitMap } from "@/components/circuit/CircuitMap";
import {
  BarMeter,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Segmented,
  Skeleton,
  Stat,
} from "@/components/ui/primitives";
import type { CircuitDetail, CircuitSummary } from "@/lib/types";

type SortKey = "name" | "length" | "lap" | "tyre" | "overtaking";

/** Loads full geometry for one circuit so the card can draw a real map. */
function CircuitCard({ summary }: { summary: CircuitSummary }) {
  const { data: detail } = useAsync<CircuitDetail>(
    () => api.circuit(summary.id, 3),
    [summary.id],
    { cacheKey: `circuit:${summary.id}:3` },
  );

  return (
    <Panel className="group flex flex-col transition-colors hover:border-rule-strong">
      <PanelHeader
        title={summary.short_name}
        meta={`${summary.country} · ${summary.race_laps} laps`}
        actions={
          <span className="font-mono text-micro text-ink-ghost">
            {(summary.length_m / 1000).toFixed(3)} km
          </span>
        }
      />

      <Link href={`/circuits/${summary.id}`} className="block">
        <div className="relative h-[188px] border-b border-rule bg-void">
          {detail ? (
            <CircuitMap
              circuit={detail}
              mode="SPEED"
              interactive={false}
              compact
              showCorners={false}
              showDrs={false}
              showPitLane={false}
              showSectorMarkers={false}
              className="h-full transition-opacity duration-300 group-hover:opacity-90"
            />
          ) : (
            <Skeleton className="h-full w-full opacity-30" />
          )}
        </div>
      </Link>

      <div className="grid grid-cols-3 divide-x divide-rule border-b border-rule">
        <div className="px-2.5 py-2">
          <Label className="mb-0.5">Modelled lap</Label>
          <div className="readout text-sm text-ink">
            {lapTime(summary.modelled_qualifying_lap_s)}
          </div>
        </div>
        <div className="px-2.5 py-2">
          <Label className="mb-0.5">Corners</Label>
          <div className="readout text-sm text-ink-dim">{summary.corner_count}</div>
        </div>
        <div className="px-2.5 py-2">
          <Label className="mb-0.5">Downforce</Label>
          <div className="readout text-sm text-ink-dim">
            {pct(summary.downforce_level, 0)}
          </div>
        </div>
      </div>

      <div className="flex-1 space-y-1.5 p-2.5">
        <BarMeter
          label="High speed"
          value={summary.characteristics.high_speed_fraction}
          valueLabel={pct(summary.characteristics.high_speed_fraction, 0)}
        />
        <BarMeter
          label="Braking"
          value={summary.characteristics.braking_energy_index}
          colour="#FF4D4D"
          valueLabel={pct(summary.characteristics.braking_energy_index, 0)}
        />
        <BarMeter
          label="Tyre energy"
          value={summary.characteristics.tyre_energy_index}
          colour="#FFB020"
          valueLabel={pct(summary.characteristics.tyre_energy_index, 0)}
        />
        <BarMeter
          label="Overtaking"
          value={summary.characteristics.overtaking_index}
          colour="#3DD68C"
          valueLabel={pct(summary.characteristics.overtaking_index, 0)}
        />
      </div>

      <Link
        href={`/circuits/${summary.id}`}
        className="border-t border-rule px-2.5 py-2 font-display text-micro uppercase tracking-[0.14em] text-ink-dim transition-colors hover:bg-raised hover:text-signal"
      >
        Circuit intelligence →
      </Link>
    </Panel>
  );
}

export default function CircuitsPage() {
  const { data: circuits, error, loading, reload } = useAsync(() => api.circuits(), [], {
    cacheKey: "circuits",
  });
  const { data: validation } = useAsync(() => api.circuitValidation(), [], {
    cacheKey: "validation",
  });
  const [sort, setSort] = React.useState<SortKey>("name");

  const sorted = React.useMemo(() => {
    const list = [...(circuits ?? [])];
    const comparators: Record<SortKey, (a: CircuitSummary, b: CircuitSummary) => number> = {
      name: (a, b) => a.short_name.localeCompare(b.short_name),
      length: (a, b) => b.length_m - a.length_m,
      lap: (a, b) => a.modelled_qualifying_lap_s - b.modelled_qualifying_lap_s,
      tyre: (a, b) =>
        b.characteristics.tyre_energy_index - a.characteristics.tyre_energy_index,
      overtaking: (a, b) =>
        b.characteristics.overtaking_index - a.characteristics.overtaking_index,
    };
    return list.sort(comparators[sort]);
  }, [circuits, sort]);

  return (
    <>
      <PageHeader
        title="Circuits"
        description="Every circuit is authored as a curvature spine and integrated into geometry, so corner speeds are solved rather than drawn."
      >
        <Segmented
          ariaLabel="Sort circuits"
          value={sort}
          onChange={setSort}
          options={[
            { value: "name", label: "A–Z" },
            { value: "length", label: "Length" },
            { value: "lap", label: "Lap time" },
            { value: "tyre", label: "Tyre" },
            { value: "overtaking", label: "Overtaking" },
          ]}
        />
      </PageHeader>

      {error ? (
        <div className="p-4">
          <ErrorState message={error.message} code={error.code} hint={error.hint} onRetry={reload} />
        </div>
      ) : null}
      {loading ? <LoadingPanel label="Solving circuits" className="py-20" /> : null}

      {circuits ? (
        <>
          <div className="stagger grid grid-cols-1 gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
            {sorted.map((circuit) => (
              <CircuitCard key={circuit.id} summary={circuit} />
            ))}
          </div>

          {/* Comparison table */}
          <div className="border-t border-rule p-4">
            <Panel>
              <PanelHeader
                title="Comparison"
                meta="Model output at reference conditions"
                actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
              />
              <div className="overflow-x-auto">
                <table className="w-full min-w-[860px]">
                  <thead>
                    <tr className="border-b border-rule">
                      {[
                        "Circuit",
                        "Length",
                        "Laps",
                        "Corners",
                        "Modelled lap",
                        "Record",
                        "Error",
                        "Top speed",
                        "Full throttle",
                        "Tyre energy",
                        "SC rate",
                        "Pit loss",
                      ].map((heading, index) => (
                        <th
                          key={heading}
                          className={cn(
                            "label-micro whitespace-nowrap px-3 py-1.5 font-normal",
                            index === 0 ? "text-left" : "text-right",
                          )}
                        >
                          {heading}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {sorted.map((circuit) => {
                      const row = validation?.rows.find((r) => r.circuit_id === circuit.id);
                      return (
                        <tr
                          key={circuit.id}
                          className="border-b border-rule/60 transition-colors hover:bg-raised"
                        >
                          <td className="px-3 py-1.5">
                            <Link
                              href={`/circuits/${circuit.id}`}
                              className="text-xs text-ink transition-colors hover:text-signal"
                            >
                              {circuit.short_name}
                            </Link>
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                            {(circuit.length_m / 1000).toFixed(3)}
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                            {circuit.race_laps}
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                            {circuit.corner_count}
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink">
                            {lapTime(circuit.modelled_qualifying_lap_s)}
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-faint">
                            {lapTime(circuit.lap_record_s)}
                          </td>
                          <td
                            className={cn(
                              "readout px-3 py-1.5 text-right text-xs",
                              row?.relative_error == null
                                ? "text-ink-ghost"
                                : Math.abs(row.relative_error) < 0.035
                                  ? "text-ok"
                                  : "text-warn",
                            )}
                          >
                            {row?.relative_error == null
                              ? "—"
                              : `${row.relative_error > 0 ? "+" : "−"}${pct(Math.abs(row.relative_error), 1)}`}
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                            —
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                            {pct(circuit.characteristics.full_throttle_fraction, 0)}
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                            {pct(circuit.characteristics.tyre_energy_index, 0)}
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                            {pct(circuit.safety_car_probability, 0)}
                          </td>
                          <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                            {num(circuit.pit_lane_loss_s, 1)}s
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {validation ? (
                <div className="border-t border-rule px-3 py-2">
                  <p className="text-micro leading-relaxed text-ink-ghost">
                    {validation.method} RMS error {pct(validation.rms_relative_error, 2)},
                    mean bias {validation.mean_bias > 0 ? "+" : "−"}
                    {pct(Math.abs(validation.mean_bias), 2)}.
                  </p>
                </div>
              ) : null}
            </Panel>
          </div>
        </>
      ) : null}
    </>
  );
}
