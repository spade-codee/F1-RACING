"use client";

/**
 * Driver analytics index.
 *
 * There is deliberately no overall rating. Each driver is described by the
 * coefficients the simulation actually consumes, because a composite score
 * would be an arbitrary weighted sum while every column here has a unit and a
 * defined entry point in the models.
 */

import * as React from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { cn, delta, num, pct } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { PageHeader } from "@/components/layout/AppShell";
import {
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Segmented,
  Stat,
} from "@/components/ui/primitives";
import type { DriverSummary, Team } from "@/lib/types";

type View = "DRIVERS" | "TEAMS";

/** A coefficient rendered as a bar relative to the field's range. */
function CoefficientBar({
  value,
  min,
  max,
  invert,
  colour = "#D9FF47",
}: {
  value: number;
  min: number;
  max: number;
  invert?: boolean;
  colour?: string;
}) {
  const span = max - min || 1;
  const raw = (value - min) / span;
  const fraction = invert ? 1 - raw : raw;
  return (
    <span className="inline-flex w-full items-center gap-1.5">
      <span className="h-1 flex-1 bg-rule">
        <span
          className="block h-full transition-all duration-300"
          style={{ width: `${Math.max(3, fraction * 100)}%`, backgroundColor: colour }}
        />
      </span>
    </span>
  );
}

export default function DriversPage() {
  const [view, setView] = React.useState<View>("DRIVERS");
  const { data: drivers, error, loading, reload } = useAsync(() => api.drivers(), [], {
    cacheKey: "drivers",
  });
  const { data: teams } = useAsync(() => api.teams(), [], { cacheKey: "teams" });

  const ranges = React.useMemo(() => {
    if (!drivers?.length) return null;
    const pick = (accessor: (d: DriverSummary) => number) => {
      const values = drivers.map(accessor);
      return { min: Math.min(...values), max: Math.max(...values) };
    };
    return {
      pace: pick((d) => d.coefficients.pace_scale),
      consistency: pick((d) => d.coefficients.consistency_sigma_s),
      tyre: pick((d) => d.coefficients.tyre_management),
      racecraft: pick((d) => d.coefficients.racecraft),
      wet: pick((d) => d.coefficients.wet_skill),
      start: pick((d) => d.coefficients.start_delta_s),
    };
  }, [drivers]);

  return (
    <>
      <PageHeader
        title="Drivers"
        description="Synthetic competitors described by the coefficients the simulation consumes. No composite ratings."
      >
        <Segmented
          ariaLabel="View"
          value={view}
          onChange={setView}
          options={[
            { value: "DRIVERS", label: "Drivers" },
            { value: "TEAMS", label: "Teams" },
          ]}
        />
      </PageHeader>

      {error ? (
        <div className="p-4">
          <ErrorState message={error.message} code={error.code} hint={error.hint} onRetry={reload} />
        </div>
      ) : null}
      {loading ? <LoadingPanel label="Loading entry list" className="py-20" /> : null}

      {view === "DRIVERS" && drivers && ranges ? (
        <>
          {/* Cards */}
          <div className="stagger grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-5">
            {drivers.map((driver) => (
              <Link key={driver.id} href={`/drivers/${driver.id}`}>
                <Panel className="ticked group h-full transition-colors hover:border-rule-strong">
                  <div
                    className="h-0.5 w-full"
                    style={{ backgroundColor: driver.colour }}
                    aria-hidden
                  />
                  <div className="p-3">
                    <div className="mb-2.5 flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-display text-lg uppercase leading-none tracking-[0.06em] text-ink">
                          {driver.code}
                        </div>
                        <div className="mt-1 truncate text-xs text-ink-dim">{driver.name}</div>
                        <div className="mt-0.5 truncate text-micro text-ink-ghost">
                          {driver.team_name}
                        </div>
                      </div>
                      <span
                        className="font-mono text-2xl leading-none text-ink-ghost transition-colors group-hover:text-signal"
                        style={{ color: undefined }}
                      >
                        {driver.number}
                      </span>
                    </div>

                    <div className="space-y-1.5">
                      {[
                        {
                          label: "Pace",
                          value: driver.coefficients.pace_scale,
                          range: ranges.pace,
                          text: pct(driver.coefficients.pace_scale, 2),
                        },
                        {
                          label: "Consistency",
                          value: driver.coefficients.consistency_sigma_s,
                          range: ranges.consistency,
                          invert: true,
                          text: `±${num(driver.coefficients.consistency_sigma_s, 3)}s`,
                        },
                        {
                          label: "Tyre care",
                          value: driver.coefficients.tyre_management,
                          range: ranges.tyre,
                          invert: true,
                          text: `×${num(driver.coefficients.tyre_management, 2)}`,
                        },
                        {
                          label: "Racecraft",
                          value: driver.coefficients.racecraft,
                          range: ranges.racecraft,
                          text: `×${num(driver.coefficients.racecraft, 2)}`,
                        },
                      ].map((row) => (
                        <div key={row.label} className="flex items-center gap-2">
                          <span className="label-micro w-[62px] shrink-0">{row.label}</span>
                          <CoefficientBar
                            value={row.value}
                            min={row.range.min}
                            max={row.range.max}
                            invert={row.invert}
                            colour={driver.colour}
                          />
                          <span className="readout w-12 shrink-0 text-right text-micro text-ink-dim">
                            {row.text}
                          </span>
                        </div>
                      ))}
                    </div>

                    <div className="mt-2.5 flex items-center justify-between border-t border-rule pt-2">
                      <span className="text-micro text-ink-ghost">
                        {driver.experience_races} races
                      </span>
                      <span className="font-display text-micro uppercase tracking-[0.14em] text-ink-faint transition-colors group-hover:text-signal">
                        Analyse →
                      </span>
                    </div>
                  </div>
                </Panel>
              </Link>
            ))}
          </div>

          {/* Coefficient table */}
          <div className="border-t border-rule p-4">
            <Panel>
              <PanelHeader
                title="Simulation coefficients"
                meta="Every value here has a defined entry point in the models"
                actions={<ProvenanceTag provenance="SIMULATED" />}
              />
              <div className="overflow-x-auto">
                <table className="w-full min-w-[860px]">
                  <thead>
                    <tr className="border-b border-rule">
                      {[
                        "Driver",
                        "Team",
                        "No.",
                        "Pace scale",
                        "Consistency σ",
                        "Tyre mgmt",
                        "Quali delta",
                        "Wet skill",
                        "Racecraft",
                        "Start",
                        "Races",
                      ].map((heading, index) => (
                        <th
                          key={heading}
                          className={cn(
                            "label-micro whitespace-nowrap px-3 py-1.5 font-normal",
                            index <= 1 ? "text-left" : "text-right",
                          )}
                        >
                          {heading}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {drivers.map((driver) => (
                      <tr
                        key={driver.id}
                        className="border-b border-rule/60 transition-colors hover:bg-raised"
                      >
                        <td className="px-3 py-1.5">
                          <Link
                            href={`/drivers/${driver.id}`}
                            className="flex items-center gap-1.5"
                          >
                            <span
                              className="h-3.5 w-[3px]"
                              style={{ backgroundColor: driver.colour }}
                            />
                            <span className="font-display text-tiny uppercase tracking-[0.09em] text-ink transition-colors hover:text-signal">
                              {driver.code}
                            </span>
                          </Link>
                        </td>
                        <td className="px-3 py-1.5 text-xs text-ink-dim">{driver.team_name}</td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink-faint">
                          {driver.number}
                        </td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink">
                          {driver.coefficients.pace_scale.toFixed(4)}
                        </td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                          {driver.coefficients.consistency_sigma_s.toFixed(3)}
                        </td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                          {driver.coefficients.tyre_management.toFixed(2)}
                        </td>
                        <td
                          className={cn(
                            "readout px-3 py-1.5 text-right text-xs",
                            driver.coefficients.qualifying_delta_s < 0 ? "text-ok" : "text-ink-faint",
                          )}
                        >
                          {delta(driver.coefficients.qualifying_delta_s, 2)}
                        </td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                          {driver.coefficients.wet_skill.toFixed(3)}
                        </td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                          {driver.coefficients.racecraft.toFixed(2)}
                        </td>
                        <td
                          className={cn(
                            "readout px-3 py-1.5 text-right text-xs",
                            driver.coefficients.start_delta_s < 0 ? "text-ok" : "text-ink-faint",
                          )}
                        >
                          {delta(driver.coefficients.start_delta_s, 2)}
                        </td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink-ghost">
                          {driver.experience_races}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="border-t border-rule px-3 py-2">
                <p className="text-micro leading-relaxed text-ink-ghost">
                  Drivers and constructors in this platform are fictional and do not
                  represent real competitors. Pace scale multiplies grip in the lap-time
                  solver, so a pace deficit costs more at a corner-dominated circuit
                  than at a power circuit — the penalty is not a flat time offset.
                </p>
              </div>
            </Panel>
          </div>
        </>
      ) : null}

      {view === "TEAMS" && teams ? (
        <div className="p-4">
          <Panel>
            <PanelHeader
              title="Constructor specifications"
              meta="Car parameters that scale the vehicle model"
              actions={<ProvenanceTag provenance="SIMULATED" />}
            />
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px]">
                <thead>
                  <tr className="border-b border-rule">
                    {[
                      "Team",
                      "Power",
                      "Downforce",
                      "Drag",
                      "Pit crew mean",
                      "Pit crew σ",
                      "Reliability",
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
                  {teams.map((team: Team) => (
                    <tr key={team.id} className="border-b border-rule/60">
                      <td className="px-3 py-2">
                        <span className="flex items-center gap-2">
                          <span
                            className="h-4 w-[3px]"
                            style={{ backgroundColor: team.colour }}
                          />
                          <span className="text-xs text-ink">{team.name}</span>
                        </span>
                      </td>
                      <td className="readout px-3 py-2 text-right text-xs text-ink-dim">
                        {team.power_scale.toFixed(3)}
                      </td>
                      <td className="readout px-3 py-2 text-right text-xs text-ink-dim">
                        {team.downforce_scale.toFixed(3)}
                      </td>
                      <td className="readout px-3 py-2 text-right text-xs text-ink-dim">
                        {team.drag_scale.toFixed(3)}
                      </td>
                      <td className="readout px-3 py-2 text-right text-xs text-ink">
                        {team.pit_crew_mean_s.toFixed(2)}s
                      </td>
                      <td className="readout px-3 py-2 text-right text-xs text-ink-faint">
                        ±{team.pit_crew_sigma_s.toFixed(2)}
                      </td>
                      <td
                        className={cn(
                          "readout px-3 py-2 text-right text-xs",
                          team.reliability > 0.95 ? "text-ok" : team.reliability > 0.93 ? "text-warn" : "text-alert",
                        )}
                      >
                        {pct(team.reliability, 1)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      ) : null}
    </>
  );
}
