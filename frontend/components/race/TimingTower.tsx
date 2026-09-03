"use client";

/**
 * Timing tower.
 *
 * The densest component in the platform, and deliberately so: position, code,
 * team colour, gap, tyre, tyre age and pit state for the whole field in a
 * column narrow enough to sit beside the map. Rows animate on position change
 * only, because a tower that moves constantly is harder to read than one that
 * moves when something happens.
 */

import * as React from "react";
import { cn, gap as formatGap, lapTime } from "@/lib/format";
import { CompoundBadge, Label } from "@/components/ui/primitives";
import type { DriverSummary, LapRecord } from "@/lib/types";

export function TimingTower({
  records,
  drivers,
  selectedIds = [],
  onSelect,
  showGapTo = "LEADER",
  fastestLapDriverId,
  className,
}: {
  records: LapRecord[];
  drivers: Map<string, DriverSummary>;
  selectedIds?: string[];
  onSelect?: (driverId: string) => void;
  showGapTo?: "LEADER" | "AHEAD";
  fastestLapDriverId?: string | null;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <div className="grid grid-cols-[22px_minmax(0,1fr)_54px_46px] gap-x-1.5 border-b border-rule px-2 py-1">
        <Label>P</Label>
        <Label>Driver</Label>
        <Label className="text-right">
          {showGapTo === "LEADER" ? "Leader" : "Ahead"}
        </Label>
        <Label className="text-right">Tyre</Label>
      </div>

      <div>
        {records.map((record) => {
          const driver = drivers.get(record.driver_id);
          const selected = selectedIds.includes(record.driver_id);
          const retired = record.status !== "RUNNING";
          const value =
            showGapTo === "LEADER" ? record.gap_to_leader_s : record.gap_to_ahead_s;

          return (
            <button
              key={record.driver_id}
              onClick={() => onSelect?.(record.driver_id)}
              disabled={!onSelect}
              className={cn(
                "grid w-full grid-cols-[22px_minmax(0,1fr)_54px_46px] items-center gap-x-1.5",
                "border-b border-rule/60 px-2 py-1 text-left",
                "transition-colors duration-150",
                onSelect && "hover:bg-raised",
                selected && "bg-raised",
                retired && "opacity-40",
              )}
            >
              {/* Position */}
              <span className="readout text-xs text-ink-dim">
                {record.position}
              </span>

              {/* Driver identity */}
              <span className="flex min-w-0 items-center gap-1.5">
                <span
                  className="h-3.5 w-[3px] shrink-0"
                  style={{ backgroundColor: driver?.colour ?? "#5E666E" }}
                  aria-hidden
                />
                <span
                  className={cn(
                    "font-display text-tiny uppercase tracking-[0.09em]",
                    selected ? "text-signal" : "text-ink",
                  )}
                >
                  {driver?.code ?? record.driver_id.slice(0, 3).toUpperCase()}
                </span>
                {record.in_pit ? (
                  <span className="border border-warn/50 px-0.5 font-display text-[8px] uppercase leading-tight tracking-[0.1em] text-warn">
                    Pit
                  </span>
                ) : null}
                {record.driver_id === fastestLapDriverId ? (
                  <span
                    className="h-1.5 w-1.5 rounded-full bg-sector-purple"
                    title="Fastest lap"
                    aria-label="Fastest lap"
                  />
                ) : null}
                {retired ? (
                  <span className="font-display text-[8px] uppercase tracking-[0.1em] text-alert">
                    DNF
                  </span>
                ) : null}
              </span>

              {/* Gap */}
              <span
                className={cn(
                  "readout text-right text-xs",
                  record.position === 1 ? "text-signal" : "text-ink-dim",
                )}
              >
                {retired
                  ? "—"
                  : record.position === 1 && showGapTo === "LEADER"
                    ? "LEAD"
                    : formatGap(value, value < 10 ? 3 : 1)}
              </span>

              {/* Tyre */}
              <span className="flex justify-end">
                <CompoundBadge
                  compound={record.compound}
                  age={record.tyre_age}
                  size="sm"
                />
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

/**
 * Stint timeline: one horizontal bar per driver showing compound and stops.
 *
 * This is the clearest way to read a race's strategy at a glance -- a whole
 * field's tyre plan in one block, with pit stops as the boundaries between
 * coloured runs.
 */
export function StrategyTimeline({
  results,
  drivers,
  raceLaps,
  safetyCarPeriods = [],
  highlightIds = [],
  className,
}: {
  results: Array<{
    driver_id: string;
    stints: Array<{ compound: string; start_lap: number; laps: number }>;
    finishing_position: number;
  }>;
  drivers: Map<string, DriverSummary>;
  raceLaps: number;
  safetyCarPeriods?: Array<{ start_lap: number; end_lap: number }>;
  highlightIds?: string[];
  className?: string;
}) {
  const compoundColours: Record<string, string> = {
    SOFT: "#FF3B3B",
    MEDIUM: "#FFD23F",
    HARD: "#EAEAEA",
    INTERMEDIATE: "#3DD68C",
    WET: "#3B8CFF",
  };

  return (
    <div className={cn("min-w-0", className)}>
      {/* Lap ruler */}
      <div className="relative mb-1.5 ml-[52px] h-3">
        {[0, 0.25, 0.5, 0.75, 1].map((fraction) => (
          <span
            key={fraction}
            className="absolute font-mono text-micro text-ink-ghost"
            style={{
              left: `${fraction * 100}%`,
              transform:
                fraction === 0
                  ? "none"
                  : fraction === 1
                    ? "translateX(-100%)"
                    : "translateX(-50%)",
            }}
          >
            {Math.round(fraction * raceLaps)}
          </span>
        ))}
      </div>

      <div className="space-y-0.5">
        {results.map((result) => {
          const driver = drivers.get(result.driver_id);
          const highlighted = highlightIds.includes(result.driver_id);
          return (
            <div key={result.driver_id} className="flex items-center gap-2">
              <span className="flex w-[46px] shrink-0 items-center gap-1">
                <span
                  className="h-2.5 w-[3px]"
                  style={{ backgroundColor: driver?.colour ?? "#5E666E" }}
                  aria-hidden
                />
                <span
                  className={cn(
                    "font-display text-micro uppercase tracking-[0.08em]",
                    highlighted ? "text-signal" : "text-ink-dim",
                  )}
                >
                  {driver?.code ?? "???"}
                </span>
              </span>

              <div
                className={cn(
                  "relative flex h-3.5 flex-1 overflow-hidden",
                  highlighted && "ring-1 ring-signal/50",
                )}
              >
                {/* Safety car bands sit behind the stints */}
                {safetyCarPeriods.map((period, index) => (
                  <span
                    key={index}
                    className="absolute top-0 h-full bg-warn/15"
                    style={{
                      left: `${((period.start_lap - 1) / raceLaps) * 100}%`,
                      width: `${((period.end_lap - period.start_lap + 1) / raceLaps) * 100}%`,
                    }}
                    title={`Safety car, laps ${period.start_lap}–${period.end_lap}`}
                  />
                ))}

                {result.stints.map((stint, index) => (
                  <span
                    key={index}
                    className="relative h-full border-r border-void last:border-r-0"
                    style={{
                      width: `${(stint.laps / raceLaps) * 100}%`,
                      backgroundColor: compoundColours[stint.compound] ?? "#5E666E",
                      opacity: highlighted ? 0.95 : 0.62,
                    }}
                    title={`${stint.compound}, laps ${stint.start_lap}–${stint.start_lap + stint.laps - 1} (${stint.laps} laps)`}
                  >
                    {stint.laps / raceLaps > 0.12 ? (
                      <span className="absolute inset-0 flex items-center justify-center font-mono text-[8px] text-void">
                        {stint.compound[0]}
                        {stint.laps}
                      </span>
                    ) : null}
                  </span>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
