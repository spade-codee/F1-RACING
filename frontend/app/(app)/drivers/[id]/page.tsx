"use client";

/**
 * Individual driver analysis.
 *
 * The circuit-pace table is genuinely computed: the lap-time model is solved
 * at every circuit with this driver's coefficients and this team's car, then
 * ranked against the field. That is why a driver's standing moves between a
 * corner-dominated circuit and a power-dominated one.
 */

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { cn, delta, lapTime, num, pct } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import {
  Button,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Stat,
} from "@/components/ui/primitives";

export default function DriverDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id ?? "";
  const { circuitId, setDriverA } = useSession();

  const { data: driver, error, loading, reload } = useAsync(() => api.driver(id), [id], {
    cacheKey: `driver:${id}`,
  });
  const { data: analytics, loading: analyticsLoading } = useAsync(
    () => api.driverAnalytics(id, circuitId),
    [id, circuitId],
  );

  if (error) {
    return (
      <>
        <PageHeader title="Driver" />
        <div className="p-4">
          <ErrorState
            title="Driver not found"
            message={error.message}
            code={error.code}
            hint={error.hint}
            onRetry={reload}
          />
          <div className="mt-3">
            <Link href="/drivers">
              <Button size="md">Back to drivers</Button>
            </Link>
          </div>
        </div>
      </>
    );
  }

  if (loading || !driver) return <LoadingPanel label="Loading driver" className="py-24" />;

  const bestCircuit = analytics?.circuit_pace.find(
    (row) => row.circuit_id === analytics.best_circuit_id,
  );
  const worstCircuit = analytics?.circuit_pace.find(
    (row) => row.circuit_id === analytics.worst_circuit_id,
  );

  return (
    <>
      <PageHeader title={driver.name} description={`${driver.team_name} · #${driver.number} · ${driver.nationality}`}>
        <Link href="/drivers">
          <Button size="md" variant="ghost">
            All drivers
          </Button>
        </Link>
        <Button size="md" variant="primary" onClick={() => setDriverA(driver.id)}>
          Set as focus driver
        </Button>
      </PageHeader>

      {/* Identity strip */}
      <div
        className="h-0.5 w-full"
        style={{ backgroundColor: driver.colour }}
        aria-hidden
      />

      <div className="grid grid-cols-2 border-b border-rule bg-panel sm:grid-cols-4 xl:grid-cols-7">
        {[
          { label: "Code", value: driver.code },
          { label: "Number", value: String(driver.number) },
          { label: "Team", value: driver.team_name },
          { label: "Nationality", value: driver.nationality },
          { label: "Races", value: String(driver.experience_races) },
          {
            label: "Average rank",
            value: analytics ? num(analytics.average_rank, 2) : "—",
          },
          {
            label: "Lap spread",
            value: analytics ? `±${num(analytics.expected_lap_range_s / 2, 2)}s` : "—",
          },
        ].map((item) => (
          <div key={item.label} className="border-b border-r border-rule px-3 py-2 last:border-r-0 xl:border-b-0">
            <Label className="mb-1 truncate">{item.label}</Label>
            <div className="readout truncate text-md text-ink">{item.value}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[minmax(0,1fr)_330px]">
        <div className="flex min-w-0 flex-col gap-px bg-rule">
          {/* Circuit pace */}
          <Panel className="border-0">
            <PanelHeader
              title="Circuit pace"
              meta="Lap-time model solved with this driver's coefficients at every circuit"
              actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
            />
            {analyticsLoading ? <LoadingPanel label="Solving every circuit" /> : null}
            {analytics ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px]">
                  <thead>
                    <tr className="border-b border-rule">
                      {["Circuit", "Modelled lap", "Δ to fastest", "Rank", "Field position"].map(
                        (heading, index) => (
                          <th
                            key={heading}
                            className={cn(
                              "label-micro px-3 py-1.5 font-normal",
                              index === 0 || index === 4 ? "text-left" : "text-right",
                            )}
                          >
                            {heading}
                          </th>
                        ),
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {analytics.circuit_pace.map((row) => (
                      <tr key={row.circuit_id} className="border-b border-rule/60">
                        <td className="px-3 py-1.5">
                          <Link
                            href={`/circuits/${row.circuit_id}`}
                            className="text-xs text-ink transition-colors hover:text-signal"
                          >
                            {row.circuit_name}
                          </Link>
                        </td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink">
                          {lapTime(row.modelled_lap_time_s)}
                        </td>
                        <td
                          className={cn(
                            "readout px-3 py-1.5 text-right text-xs",
                            row.delta_to_fastest_s === 0 ? "text-signal" : "text-ink-dim",
                          )}
                        >
                          {row.delta_to_fastest_s === 0
                            ? "FASTEST"
                            : `+${num(row.delta_to_fastest_s, 3)}`}
                        </td>
                        <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                          {row.rank} / {row.field_size}
                        </td>
                        <td className="px-3 py-1.5">
                          {/* Rank as a position track: filled cell = this driver */}
                          <span className="flex gap-px">
                            {Array.from({ length: row.field_size }).map((_, index) => (
                              <span
                                key={index}
                                className="h-2.5 flex-1"
                                style={{
                                  backgroundColor:
                                    index === row.rank - 1 ? driver.colour : "#1A1E23",
                                }}
                              />
                            ))}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </Panel>

          {/* Teammate comparison */}
          {analytics?.teammate ? (
            <Panel className="border-0">
              <PanelHeader
                title="Teammate comparison"
                meta={`Same car · ${analytics.teammate.circuit_id}`}
                actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
              />
              <div className="p-4">
                <div className="mb-4 flex items-end gap-4">
                  <div>
                    <Label className="mb-1">{driver.code}</Label>
                    <div className="readout text-xl text-ink">
                      {lapTime(analytics.teammate.driver_lap_s)}
                    </div>
                  </div>
                  <div className="pb-1 text-lg text-ink-ghost">vs</div>
                  <div>
                    <Label className="mb-1">{analytics.teammate.teammate_code}</Label>
                    <div className="readout text-xl text-ink-dim">
                      {lapTime(analytics.teammate.teammate_lap_s)}
                    </div>
                  </div>
                  <div className="ml-auto text-right">
                    <Label className="mb-1">Delta</Label>
                    <div
                      className={cn(
                        "readout text-xl",
                        analytics.teammate.delta_s < 0 ? "text-ok" : "text-alert",
                      )}
                    >
                      {delta(analytics.teammate.delta_s)}
                    </div>
                  </div>
                </div>

                {/* Signed bar */}
                <div className="relative h-2 bg-rule">
                  <div className="absolute left-1/2 top-0 h-full w-px bg-ink-ghost" />
                  <div
                    className={cn(
                      "absolute top-0 h-full",
                      analytics.teammate.delta_s < 0 ? "right-1/2 bg-ok" : "left-1/2 bg-alert",
                    )}
                    style={{
                      width: `${Math.min(50, (Math.abs(analytics.teammate.delta_s) / 1.0) * 50)}%`,
                    }}
                  />
                </div>

                <p className="mt-3 text-xs leading-relaxed text-ink-dim">
                  {analytics.teammate.verdict}. Both cars run the same specification,
                  so this delta isolates the driver coefficients from the car.
                </p>

                <div className="mt-3">
                  <Link href={`/drivers/${analytics.teammate.teammate_id}`}>
                    <Button size="sm">View {analytics.teammate.teammate_code}</Button>
                  </Link>
                </div>
              </div>
            </Panel>
          ) : null}

          {/* Derived characteristics */}
          {analytics ? (
            <Panel className="border-0">
              <PanelHeader
                title="Derived characteristics"
                actions={<ProvenanceTag provenance="MODEL_OUTPUT" />}
              />
              <div className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-4">
                <Stat
                  label="Strongest circuit"
                  value={bestCircuit?.circuit_name ?? "—"}
                  sub={bestCircuit ? `Rank ${bestCircuit.rank}` : undefined}
                  size="sm"
                />
                <Stat
                  label="Weakest circuit"
                  value={worstCircuit?.circuit_name ?? "—"}
                  sub={worstCircuit ? `Rank ${worstCircuit.rank}` : undefined}
                  size="sm"
                  tone="dim"
                />
                <Stat
                  label="Tyre life"
                  value={`${analytics.tyre_life_delta_pct > 0 ? "+" : ""}${num(analytics.tyre_life_delta_pct, 1)}%`}
                  sub="vs a neutral driver"
                  size="sm"
                  tone={analytics.tyre_life_delta_pct > 0 ? "ok" : "warn"}
                />
                <Stat
                  label="Wet advantage"
                  value={`${analytics.wet_advantage_s > 0 ? "+" : ""}${num(analytics.wet_advantage_s, 2)}%`}
                  sub="grip multiplier"
                  size="sm"
                  tone={analytics.wet_advantage_s > 0 ? "ok" : "dim"}
                />
              </div>
            </Panel>
          ) : null}
        </div>

        {/* Right rail */}
        <div className="flex min-w-0 flex-col gap-px bg-rule">
          <Panel className="border-0">
            <PanelHeader
              title="Simulation coefficients"
              actions={<ProvenanceTag provenance="SIMULATED" />}
            />
            <div className="divide-y divide-rule/60">
              {[
                {
                  label: "Pace scale",
                  value: driver.coefficients.pace_scale.toFixed(4),
                  note: "Multiplies grip in the lap-time solver",
                },
                {
                  label: "Consistency σ",
                  value: `${driver.coefficients.consistency_sigma_s.toFixed(3)}s`,
                  note: "Standard deviation of lap-to-lap noise",
                },
                {
                  label: "Tyre management",
                  value: `×${driver.coefficients.tyre_management.toFixed(2)}`,
                  note: "Multiplies the tyre model's wear rate",
                },
                {
                  label: "Qualifying delta",
                  value: delta(driver.coefficients.qualifying_delta_s, 2),
                  note: "One-lap offset relative to race pace",
                },
                {
                  label: "Wet skill",
                  value: `×${driver.coefficients.wet_skill.toFixed(3)}`,
                  note: "Grip multiplier applied in the wet only",
                },
                {
                  label: "Racecraft",
                  value: `×${driver.coefficients.racecraft.toFixed(2)}`,
                  note: "Logistic slope in the overtaking model",
                },
                {
                  label: "Start delta",
                  value: delta(driver.coefficients.start_delta_s, 2),
                  note: "Mean time gained on lap one",
                },
              ].map((row) => (
                <div key={row.label} className="px-3 py-2">
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="font-display text-tiny uppercase tracking-[0.1em] text-ink-dim">
                      {row.label}
                    </span>
                    <span className="readout text-xs text-ink">{row.value}</span>
                  </div>
                  <p className="mt-0.5 text-micro leading-tight text-ink-ghost">{row.note}</p>
                </div>
              ))}
            </div>
          </Panel>

          <Panel className="border-0">
            <PanelHeader title="Car specification" meta={driver.team.name} />
            <div className="grid grid-cols-2 gap-3 p-3">
              <Stat label="Power" value={driver.team.power_scale.toFixed(3)} size="sm" />
              <Stat label="Downforce" value={driver.team.downforce_scale.toFixed(3)} size="sm" />
              <Stat label="Drag" value={driver.team.drag_scale.toFixed(3)} size="sm" />
              <Stat
                label="Reliability"
                value={pct(driver.team.reliability, 1)}
                size="sm"
                tone={driver.team.reliability > 0.95 ? "ok" : "warn"}
              />
              <Stat
                label="Pit crew"
                value={`${driver.team.pit_crew_mean_s.toFixed(2)}s`}
                sub={`±${driver.team.pit_crew_sigma_s.toFixed(2)}`}
                size="sm"
              />
              <Stat
                label="Teammate"
                value={driver.teammate_name?.split(" ").slice(-1)[0] ?? "—"}
                size="sm"
                tone="dim"
              />
            </div>
          </Panel>

          <Panel className="border-0">
            <PanelHeader title="Assumptions" actions={<ProvenanceTag provenance="SIMULATED" />} />
            <div className="space-y-2 p-3">
              <ul className="space-y-1">
                {driver.assumptions.assumptions.map((item) => (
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
                {driver.assumptions.limitations.map((item) => (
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
