"use client";

/**
 * Championship: thousands of seasons, and who tends to win them.
 *
 * As in the simulator, the answer is a distribution. The page leads with title
 * odds, then shows how much they lean on the assumption that matters most: how
 * far a team's form can drift from the baseline.
 */

import * as React from "react";
import { api, pollJob, RaceIntelligenceError } from "@/lib/api";
import { integer, num, pct } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { useCircuits, useDrivers } from "@/components/layout/Controls";
import { LineChart } from "@/components/charts/LineChart";
import {
  Button,
  EmptyState,
  ErrorState,
  Label,
  Panel,
  PanelHeader,
  ProgressBar,
  ProvenanceTag,
  Segmented,
  Slider,
  Stat,
} from "@/components/ui/primitives";
import type { JobProgress, SeasonEntry, SeasonResult } from "@/lib/types";

const LENGTHS = [
  { value: "1", label: "5 rounds" },
  { value: "2", label: "10 rounds" },
  { value: "4", label: "20 rounds" },
];
const COUNTS = [
  { value: "1000", label: "1,000" },
  { value: "2000", label: "2,000" },
  { value: "5000", label: "5,000" },
];

export default function ChampionshipPage() {
  const { seed } = useSession();
  const { data: circuits } = useCircuits();
  const { data: driverList } = useDrivers();
  const { data: teamList } = useAsync(() => api.teams(), [], { cacheKey: "teams" });

  const [laps, setLaps] = React.useState("2");
  const [count, setCount] = React.useState("2000");
  const [uncertainty, setUncertainty] = React.useState(1);
  const [progress, setProgress] = React.useState<JobProgress | null>(null);
  const [result, setResult] = React.useState<SeasonResult | null>(null);
  const [error, setError] = React.useState<RaceIntelligenceError | null>(null);
  const [running, setRunning] = React.useState(false);

  const run = async () => {
    setRunning(true);
    setError(null);
    setProgress(null);
    try {
      const calendar = Array.from({ length: Number(laps) }).flatMap(() => (circuits ?? []).map((c) => c.id));
      const job = await api.startSeason({ calendar, n_seasons: Number(count), seed, uncertainty });
      setResult(await pollJob<SeasonResult>(job.job_id, setProgress));
    } catch (cause) {
      setError(
        cause instanceof RaceIntelligenceError
          ? cause
          : new RaceIntelligenceError(String(cause), "UNKNOWN", 0),
      );
    } finally {
      setRunning(false);
    }
  };

  const drivers = new Map((driverList ?? []).map((d) => [d.id, d]));
  const teams = new Map((teamList ?? []).map((t) => [t.id, t]));
  const driverName = (id: string) => drivers.get(id)?.name ?? id;
  const rank = (table: Record<string, SeasonEntry>) =>
    Object.entries(table).sort(
      ([, a], [, b]) => b.title_probability - a.title_probability || b.expected_points - a.expected_points,
    );
  const ranked = result ? rank(result.drivers) : [];
  const leaders = ranked.slice(0, 4).map(([id]) => id);

  return (
    <>
      <PageHeader
        title="Championship"
        description="Simulate whole seasons, race by race, and see how often each driver ends up champion."
      />
      <div className="flex flex-wrap items-end gap-5 border-b border-rule bg-panel px-4 py-3">
        <div>
          <Label className="mb-1.5">Season length</Label>
          <Segmented ariaLabel="Season length" value={laps} onChange={setLaps} options={LENGTHS} />
        </div>
        <div>
          <Label className="mb-1.5">Seasons to simulate</Label>
          <Segmented ariaLabel="Seasons to simulate" value={count} onChange={setCount} options={COUNTS} />
        </div>
        <Slider
          className="w-56"
          label="How much form can change"
          value={uncertainty}
          min={0}
          max={3}
          step={0.25}
          onChange={setUncertainty}
          format={(v) => (v === 0 ? "None" : `${v}×`)}
        />
        <Button variant="primary" size="lg" disabled={running || !circuits} onClick={run}>
          {running ? "Simulating" : result ? "Run again" : "Run the seasons"}
        </Button>
      </div>

      <div className="space-y-4 p-4">
        {error ? (
          <ErrorState message={error.message} code={error.code} hint={error.hint} onRetry={run} />
        ) : null}
        {running ? (
          <ProgressBar progress={progress?.progress ?? 0} label="Simulating seasons" detail={progress?.message ?? ""} />
        ) : null}
        {!result && !running && !error ? (
          <EmptyState
            title="No seasons yet"
            message="Run the seasons to see who takes the title, how often it goes to the last race, and the closest fight of them all."
          />
        ) : null}

        {result ? (
          <>
            <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
              <Stat
                label="Title favourite"
                value={driverName(ranked[0][0])}
                size="lg"
                tone="signal"
                sub={<Detail>Champion in {pct(ranked[0][1].title_probability, 0)} of seasons</Detail>}
              />
              <Stat label="Goes to the last race" value={pct(result.final_round_deciders, 0)} size="lg" sub={<Detail>of seasons</Detail>} />
              <Stat label="Average winning margin" value={num(result.average_margin, 0)} unit="points" size="lg" />
              <Stat
                label="Simulated"
                value={integer(result.n_seasons * result.calendar.length)}
                unit="races"
                size="lg"
                sub={<Detail>{integer(result.n_seasons)} seasons of {result.calendar.length}</Detail>}
              />
            </div>

            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <OddsTable
                title="Drivers' title"
                rows={ranked.map(([id, entry]) => ({
                  id,
                  name: driverName(id),
                  colour: drivers.get(id)?.colour,
                  entry,
                }))}
              />
              <OddsTable
                title="Teams' title"
                rows={rank(result.teams).map(([id, entry]) => ({
                  id,
                  name: teams.get(id)?.name ?? id,
                  colour: teams.get(id)?.colour,
                  entry,
                }))}
              />
            </div>

            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <Panel>
                <PanelHeader title="When is it decided?" actions={<ProvenanceTag provenance="SIMULATED" />} />
                <div className="p-3">
                  <LineChart
                    ariaLabel="Share of seasons in which the title is already decided after each round"
                    xLabel="Round"
                    yLabel="Seasons already decided"
                    yFormat={(v) => `${v}%`}
                    series={[
                      {
                        id: "decided",
                        label: "Decided",
                        colour: "#D9FF47",
                        points: result.rounds.map((r, i) => ({ x: i + 1, y: r.decided_probability * 100 })),
                      },
                    ]}
                    readout={(x) => {
                      const round = result.rounds[x - 1];
                      const [favourite, chance] = Object.entries(round.win_probability).sort(([, a], [, b]) => b - a)[0];
                      return `After round ${x}, ${round.circuit_name}: decided in ${pct(round.decided_probability, 0)} of seasons. Most likely race winner: ${driverName(favourite)}, ${pct(chance, 0)}.`;
                    }}
                  />
                </div>
              </Panel>
              <Panel>
                <PanelHeader title="The closest season" actions={<ProvenanceTag provenance="SIMULATED" />} />
                <div className="p-3">
                  <ClosestSeason result={result} name={driverName} />
                </div>
              </Panel>
            </div>

            <Panel>
              <PanelHeader title="Average points through the season" meta="Top four contenders" />
              <div className="p-3">
                <div className="mb-1 flex flex-wrap gap-4 text-xs text-ink-dim">
                  {leaders.map((id, i) => (
                    <span key={id} className="flex items-center gap-1.5">
                      <svg width="18" height="4" aria-hidden>
                        <line x1="0" x2="18" y1="2" y2="2" stroke={drivers.get(id)?.colour} strokeWidth="2" strokeDasharray={sharesColour(leaders, i, drivers) ? "5 4" : undefined} />
                      </svg>
                      {driverName(id)}
                    </span>
                  ))}
                </div>
                <LineChart
                  ariaLabel="Average points after each round for the top four drivers"
                  xLabel="Round"
                  yLabel="Points"
                  series={leaders.map((id, i) => ({
                    id,
                    label: driverName(id),
                    colour: drivers.get(id)?.colour ?? "#9AA3AC",
                    dashed: sharesColour(leaders, i, drivers),
                    points: result.rounds.map((r, x) => ({ x: x + 1, y: r.expected_points[id] })),
                  }))}
                  readout={(x) =>
                    leaders.map((id) => `${driverName(id)} ${num(result.rounds[x - 1].expected_points[id], 0)}`).join(" · ")
                  }
                />
              </div>
            </Panel>

            <p className="max-w-3xl text-xs leading-relaxed text-ink-dim">
              Drivers and teams are fictional. Form changes are estimates: at 1×, a team&apos;s season can
              differ from the baseline by about 0.25 s a lap, a driver&apos;s by 0.1 s and a weekend by 0.2 s.
              Set it to None to see how one-sided the title looks when the baseline is taken as certain.
            </p>
          </>
        ) : null}
      </div>
    </>
  );
}

/** Secondary text under a stat, at a size that can be read at a glance. */
function Detail({ children }: { children: React.ReactNode }) {
  return <span className="text-xs text-ink-dim">{children}</span>;
}

/** Team-mates share a colour, so the second one on a chart is dashed. */
function sharesColour(ids: string[], index: number, drivers: Map<string, { colour: string }>): boolean {
  const colour = drivers.get(ids[index])?.colour;
  return ids.slice(0, index).some((id) => drivers.get(id)?.colour === colour);
}

function OddsTable({
  title,
  rows,
}: {
  title: string;
  rows: Array<{ id: string; name: string; colour?: string; entry: SeasonEntry }>;
}) {
  return (
    <Panel>
      <PanelHeader title={title} actions={<ProvenanceTag provenance="SIMULATED" />} />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[430px] text-xs">
          <thead>
            <tr className="border-b border-rule text-left text-ink-dim">
              <th className="px-3 py-2 font-normal">Name</th>
              <th className="px-3 py-2 font-normal">Champion</th>
              <th className="px-3 py-2 text-right font-normal">Points</th>
              <th className="px-3 py-2 text-right font-normal">Likely range</th>
              <th className="px-3 py-2 text-right font-normal">Wins</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ id, name, colour, entry }) => (
              <tr key={id} className="border-b border-rule/60 last:border-0">
                <th scope="row" className="whitespace-nowrap px-3 py-2 text-left font-normal text-ink">
                  <span className="mr-2 inline-block h-3 w-[3px] align-middle" style={{ backgroundColor: colour }} />
                  {name}
                </th>
                <td className="w-[34%] px-3 py-2">
                  <span className="flex items-center gap-2">
                    <span className="h-2 flex-1 bg-rule">
                      <span
                        className="block h-full"
                        style={{ width: `${entry.title_probability * 100}%`, backgroundColor: colour }}
                      />
                    </span>
                    <span className="readout w-11 text-right text-ink">{pct(entry.title_probability, 1)}</span>
                  </span>
                </td>
                <td className="readout px-3 py-2 text-right text-ink">{num(entry.expected_points, 0)}</td>
                <td className="readout whitespace-nowrap px-3 py-2 text-right text-ink-dim">
                  {num(entry.points_p10, 0)} to {num(entry.points_p90, 0)}
                </td>
                <td className="readout px-3 py-2 text-right text-ink-dim">{num(entry.expected_wins, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function ClosestSeason({ result, name }: { result: SeasonResult; name: (id: string) => string }) {
  const { champion_id, runner_up_id, margin, champion_points, runner_up_points } = result.closest_season;
  const lead = champion_points.map((points, i) => points - runner_up_points[i]);
  return (
    <>
      <p className="mb-2 text-sm text-ink">
        {margin === 0
          ? `${name(champion_id)} and ${name(runner_up_id)} finished level on points, and ${name(champion_id)} took it on race wins or better finishes.`
          : `${name(champion_id)} beat ${name(runner_up_id)} by ${margin} ${margin === 1 ? "point" : "points"}.`}
      </p>
      <LineChart
        ariaLabel={`Points lead of ${name(champion_id)} over ${name(runner_up_id)} after each round`}
        xLabel="Round"
        yLabel={`${name(champion_id)}'s lead, points`}
        height={190}
        yFormat={(v) => `${v > 0 ? "+" : ""}${v}`}
        series={[
          { id: "zero", label: "Level", colour: "#5E666E", dashed: true, points: lead.map((_, i) => ({ x: i + 1, y: 0 })) },
          { id: "lead", label: "Lead", colour: "#D9FF47", points: lead.map((y, i) => ({ x: i + 1, y })) },
        ]}
        readout={(x) =>
          `After round ${x}: ${name(champion_id)} ${champion_points[x - 1]}, ${name(runner_up_id)} ${runner_up_points[x - 1]}`
        }
      />
    </>
  );
}
