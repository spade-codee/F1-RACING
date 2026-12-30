"use client";

/**
 * Pit wall: run a race and make the calls.
 *
 * The race already exists when it starts, as one simulation. Calling a stop asks
 * the server for the same race with one more stop in it. The engine guarantees
 * every lap already seen comes back identical, so the page swaps the race in and
 * carries on, and the future is the only thing that changed.
 */

import * as React from "react";
import { api, RaceIntelligenceError, type PitWallBody } from "@/lib/api";
import { cn, compoundColour, num, ordinal } from "@/lib/format";
import { useAsync, useHotkey } from "@/lib/hooks/useApi";
import { useLapIndex, useTrackPositions, type LapState } from "@/lib/hooks/useRace";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import { CircuitPicker, DriverPicker, useDrivers } from "@/components/layout/Controls";
import { CircuitMap } from "@/components/circuit/CircuitMap";
import { LineChart } from "@/components/charts/LineChart";
import { TimingTower } from "@/components/race/TimingTower";
import {
  BarMeter,
  Button,
  CompoundBadge,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Segmented,
  Slider,
  Stat,
  StatusDot,
} from "@/components/ui/primitives";
import type { LapRecord, PitWallDebrief, PitWallRace } from "@/lib/types";

const COMPOUNDS = ["SOFT", "MEDIUM", "HARD"] as const;
const SPEEDS = ["1", "2", "4", "8"].map((value) => ({ value, label: `${value}×` }));
const LENGTHS = [
  { value: "15", label: "15 laps" },
  { value: "30", label: "30 laps" },
  { value: "full", label: "Full race" },
];
const SECONDS_PER_LAP = 3;
const MAX_STOPS = 6;

const newSeed = () => 1 + Math.floor(Math.random() * 999_999);
const asError = (cause: unknown) =>
  cause instanceof RaceIntelligenceError
    ? cause
    : new RaceIntelligenceError(String(cause), "UNKNOWN", 0);

/** Where the car would come out if it stopped now, before anyone else reacts. */
function rejoinPosition(state: LapState, mine: LapRecord, loss: number): number {
  return (
    1 +
    state.records.filter(
      (r) =>
        r.driver_id !== mine.driver_id &&
        r.status === "RUNNING" &&
        r.gap_to_leader_s < mine.gap_to_leader_s + loss,
    ).length
  );
}

export default function PitWallPage() {
  const { circuitId, driverA } = useSession();
  const [grid, setGrid] = React.useState(6);
  const [length, setLength] = React.useState("30");
  const [compound, setCompound] = React.useState<string>("MEDIUM");

  // The race under way. `body` is what produced it, so a stop is `body` plus one.
  const [body, setBody] = React.useState<PitWallBody | null>(null);
  const [race, setRace] = React.useState<PitWallRace | null>(null);
  const [debrief, setDebrief] = React.useState<PitWallDebrief | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<RaceIntelligenceError | null>(null);

  // Laps completed, with the fraction of the next one.
  const [clock, setClock] = React.useState(1);
  const [playing, setPlaying] = React.useState(false);
  const [speed, setSpeed] = React.useState("2");

  const raceCircuit = body?.circuit_id ?? circuitId;
  const { data: circuit } = useAsync(() => api.circuit(raceCircuit, 2), [raceCircuit], {
    cacheKey: `circuit:${raceCircuit}`,
  });
  const { data: driverList } = useDrivers();
  const drivers = React.useMemo(
    () => new Map((driverList ?? []).map((d) => [d.id, d])),
    [driverList],
  );

  const total = race?.race_laps ?? 0;
  const lap = Math.min(Math.floor(clock), total);
  const lapIndex = useLapIndex(race);
  const state = lapIndex.get(lap);
  const me = body?.driver_id ?? driverA;
  const mine = state?.byDriver.get(me);
  const retired = mine != null && mine.status !== "RUNNING";
  const finished = race != null && (lap >= total || retired);
  const nextStop = body?.stops.find((stop) => stop.lap > lap);

  const positions = useTrackPositions(
    state,
    finished ? 0 : clock % 1,
    circuit?.length_m ?? 5000,
    circuit?.reference_lap_time_s ?? 90,
    circuit?.track,
  );

  const start = async (next: PitWallBody) => {
    setBusy(true);
    setError(null);
    setDebrief(null);
    try {
      setRace(await api.pitWall(next));
      setBody(next);
      setClock(1);
      setPlaying(true);
    } catch (cause) {
      setError(asError(cause));
    } finally {
      setBusy(false);
    }
  };

  const canBox =
    body != null && !finished && !busy && !nextStop && lap + 1 < total && body.stops.length < MAX_STOPS;

  const box = async (tyre: string) => {
    if (!body || !canBox) return;
    const next = { ...body, stops: [...body.stops, { lap: lap + 1, compound: tyre }] };
    // Hold the race while the call goes through, so the lap cannot slip past.
    const wasPlaying = playing;
    setPlaying(false);
    setBusy(true);
    setError(null);
    try {
      setRace(await api.pitWall(next));
      setBody(next);
      setPlaying(wasPlaying);
    } catch (cause) {
      setError(asError(cause));
    } finally {
      setBusy(false);
    }
  };

  /* -- clock ------------------------------------------------------------- */

  const clockRef = React.useRef(clock);
  React.useEffect(() => {
    clockRef.current = clock;
  }, [clock]);

  React.useEffect(() => {
    if (!playing || finished || !race) return;
    const safetyCarLaps = new Set(race.safety_car_periods.map((p) => p.start_lap));
    let frame = 0;
    let last = performance.now();
    let now = clockRef.current;
    const tick = (time: number) => {
      // A background tab pauses frames; do not skip laps when it returns.
      const elapsed = Math.min(0.25, (time - last) / 1000);
      last = time;
      const next = Math.min(race.race_laps, now + (elapsed * Number(speed)) / SECONDS_PER_LAP);
      // A safety car is the decision of the race, so stop and let the player think.
      if (Math.floor(next) > Math.floor(now) && safetyCarLaps.has(Math.floor(next))) {
        setClock(Math.floor(next));
        setPlaying(false);
        return;
      }
      now = next;
      setClock(next);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, finished, speed, race]);

  React.useEffect(() => {
    if (!finished || !body) return;
    let cancelled = false;
    api
      .pitWallDebrief(body)
      .then((result) => !cancelled && setDebrief(result))
      .catch((cause) => !cancelled && setError(asError(cause)));
    return () => {
      cancelled = true;
    };
  }, [finished, body]);

  useHotkey(
    " ",
    (event) => {
      // Space on a focused button must press that button.
      if (!race || finished || event.target instanceof HTMLButtonElement) return;
      event.preventDefault();
      setPlaying((value) => !value);
    },
    [race, finished],
  );

  const mapDrivers = (state?.records ?? [])
    .filter((r) => r.status === "RUNNING")
    .map((r) => ({
      id: r.driver_id,
      code: drivers.get(r.driver_id)?.code ?? "",
      colour: drivers.get(r.driver_id)?.colour ?? "#5E666E",
      distance_m: positions.get(r.driver_id) ?? 0,
      compound: r.compound,
      inPit: r.in_pit,
      isPrimary: r.driver_id === me,
    }));

  const radio = React.useMemo(
    () =>
      (race?.events ?? [])
        .filter(
          (e) =>
            e.lap <= lap &&
            // The engine logs these at the flag, not when they happen.
            e.kind !== "FASTEST_LAP" &&
            (e.driver_id === me ||
              e.detail.overtaken_driver_id === me ||
              ["RACE_START", "SAFETY_CAR_START", "SAFETY_CAR_END", "RETIREMENT", "LEAD_CHANGE", "RACE_END"].includes(e.kind)),
        )
        .reverse()
        .slice(0, 14),
    [race, lap, me],
  );

  const underSafetyCar = state?.underSafetyCar ?? false;
  const loss = race ? (underSafetyCar ? race.safety_car_pit_loss_s : race.pit_loss_s) : 0;

  return (
    <>
      <PageHeader
        title="Pit wall"
        description="Run the race and call the stops yourself. Your rivals follow their own plans."
      >
        {race ? (
          <Button
            onClick={() => {
              setRace(null);
              setBody(null);
              setDebrief(null);
              setPlaying(false);
            }}
          >
            New race
          </Button>
        ) : (
          <>
            <CircuitPicker />
            <DriverPicker slot="A" label="Your driver" />
          </>
        )}
      </PageHeader>

      {error ? (
        <div className="p-4">
          <ErrorState message={error.message} code={error.code} hint={error.hint} />
        </div>
      ) : null}

      {!race ? (
        <div className="mx-auto max-w-xl p-4 lg:py-10">
          <Panel>
            <PanelHeader title="Set up your race" />
            <div className="space-y-5 p-4">
              <p className="text-sm leading-relaxed text-ink-dim">
                Fresh tyres are faster, but every stop costs you about 20 seconds. Use at least two
                kinds of tyre before the flag. If a safety car comes out, stopping is much cheaper.
              </p>
              <Slider label="Starting position" value={grid} min={1} max={10} onChange={setGrid} format={(v) => `P${v}`} />
              <div>
                <Label className="mb-1.5">Race length</Label>
                <Segmented ariaLabel="Race length" value={length} onChange={setLength} options={LENGTHS} />
              </div>
              <div>
                <Label className="mb-1.5">Starting tyre</Label>
                <Segmented
                  ariaLabel="Starting tyre"
                  value={compound}
                  onChange={setCompound}
                  options={COMPOUNDS.map((c) => ({ value: c, label: c }))}
                />
                <p className="mt-1.5 text-xs text-ink-dim">Soft is quickest and wears out first. Hard is the reverse.</p>
              </div>
              <Button
                variant="primary"
                size="lg"
                disabled={busy}
                onClick={() =>
                  start({
                    circuit_id: circuitId,
                    driver_id: driverA,
                    race_laps: length === "full" ? null : Number(length),
                    grid_position: grid,
                    starting_compound: compound,
                    stops: [],
                    seed: newSeed(),
                  })
                }
              >
                {busy ? "Preparing" : "Lights out"}
              </Button>
            </div>
          </Panel>
        </div>
      ) : null}

      {race && body && state && mine ? (
        <>
          <div className="flex flex-wrap items-center gap-3 border-b border-rule bg-panel px-4 py-2">
            {!finished ? (
              <>
                <Button variant={playing ? "default" : "primary"} disabled={busy} onClick={() => setPlaying((v) => !v)}>
                  {playing ? "Pause" : "Continue"}
                </Button>
                <Segmented ariaLabel="Race speed" value={speed} onChange={setSpeed} options={SPEEDS} />
              </>
            ) : null}
            <span className="readout text-sm text-ink">
              Lap {lap}
              <span className="text-ink-faint"> / {total}</span>
            </span>
            {underSafetyCar && !finished ? (
              <span className="flex items-center gap-1.5 border border-warn/50 px-2 py-1 text-xs text-warn">
                <StatusDot tone="warn" live />
                Safety car. A stop costs {num(race.safety_car_pit_loss_s, 0)} s instead of {num(race.pit_loss_s, 0)} s.
              </span>
            ) : null}
            <span className="ml-auto">
              <ProvenanceTag provenance="SIMULATED" />
            </span>
          </div>

          {finished ? (
            <Debrief
              debrief={debrief}
              body={body}
              mine={mine}
              lap={lap}
              retired={retired}
              onSameRace={() => start({ ...body, stops: [] })}
              onNewRace={() => start({ ...body, stops: [], seed: newSeed() })}
              busy={busy}
            />
          ) : (
            <div className="grid grid-cols-2 gap-4 border-b border-rule bg-panel px-4 py-3 md:grid-cols-[repeat(3,minmax(0,1fr))_minmax(0,2.4fr)]">
              <Stat
                label="Position"
                value={`P${mine.position}`}
                size="lg"
                tone="signal"
                sub={<Detail>{mine.position === 1 ? "Leading" : `${num(mine.gap_to_ahead_s, 1)} s behind the car ahead`}</Detail>}
              />
              <Stat
                label="If you stop now"
                value={`P${rejoinPosition(state, mine, loss)}`}
                size="lg"
                tone={underSafetyCar ? "warn" : "default"}
                sub={<Detail>Costs about {num(loss, 0)} s</Detail>}
              />
              <div className="col-span-2 md:col-span-1">
                <Label className="mb-1">Tyres</Label>
                <CompoundBadge compound={mine.compound} age={mine.tyre_age} />
                <BarMeter
                  className="mt-2 [&>.label-micro]:w-8"
                  label="Grip"
                  value={mine.tyre_grip_fraction}
                  valueLabel={`${Math.round(mine.tyre_grip_fraction * 100)}%`}
                  colour={compoundColour(mine.compound)}
                />
              </div>
              <div className="col-span-2 md:col-span-1">
                <Label className="mb-1.5">{nextStop ? "Call made" : "Box next lap for"}</Label>
                {nextStop ? (
                  <p className="text-sm text-signal">
                    Box on lap {nextStop.lap} for {nextStop.compound.toLowerCase()} tyres.
                  </p>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {COMPOUNDS.map((c) => (
                      <Button key={c} size="lg" disabled={!canBox} onClick={() => box(c)} style={{ borderColor: compoundColour(c) }}>
                        {c}
                      </Button>
                    ))}
                  </div>
                )}
                {!nextStop && !canBox && !busy ? (
                  <p className="mt-1.5 text-xs text-ink-dim">
                    {body.stops.length >= MAX_STOPS ? "You have used every stop." : "Too late to stop now."}
                  </p>
                ) : null}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-px bg-rule xl:grid-cols-[minmax(0,1fr)_264px_280px]">
            <Panel className="border-0">
              <PanelHeader title="Track" meta={circuit?.short_name} />
              <div className="h-[420px]">
                {circuit ? (
                  <CircuitMap circuit={circuit} drivers={mapDrivers} showCorners={false} className="h-full" />
                ) : (
                  <LoadingPanel label="Loading circuit" />
                )}
              </div>
            </Panel>
            <Panel className="border-0">
              <PanelHeader title="Order" meta={`Lap ${lap}`} />
              <TimingTower records={state.records} drivers={drivers} selectedIds={[me]} />
            </Panel>
            <Panel className="border-0">
              <PanelHeader title="Team radio" />
              <ul className="divide-y divide-rule/60">
                {radio.map((event, index) => (
                  <li key={`${event.lap}-${index}`} className="flex gap-2.5 px-3 py-2 text-xs leading-snug">
                    <span className="readout w-7 shrink-0 text-ink-faint">L{event.lap}</span>
                    <span
                      className={cn(
                        event.kind.startsWith("SAFETY")
                          ? "text-warn"
                          : event.driver_id === me
                            ? "text-ink"
                            : "text-ink-dim",
                      )}
                    >
                      {event.description}
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>
        </>
      ) : null}
    </>
  );
}

/** Secondary text under a stat, at a size that can be read at a glance. */
function Detail({ children }: { children: React.ReactNode }) {
  return <span className="text-xs text-ink-dim">{children}</span>;
}

function describeStops(stops: PitWallBody["stops"]): string {
  return stops.map((s) => `lap ${s.lap} for ${s.compound.toLowerCase()}s`).join(", then ");
}

function verdict(debrief: PitWallDebrief, body: PitWallBody, retired: boolean, lap: number): string {
  if (retired) return `Your car broke down on lap ${lap}. No strategy would have changed that.`;
  if (!debrief.used_two_compounds) {
    return "You finished on one kind of tyre, which the rules do not allow. That is a disqualification.";
  }
  const { yours, best_one_stop: best } = debrief;
  const same =
    yours.stops.length === 1 &&
    yours.stops[0].lap === best.stops[0].lap &&
    yours.stops[0].compound === best.stops[0].compound;
  if (same) return "That was the best one-stop race possible. Perfect call.";
  if (yours.position < best.position) return "You beat every one-stop strategy. Outstanding.";
  const time = yours.total_time_s - best.total_time_s;
  const alternative = `Stopping on ${describeStops(best.stops)}`;
  if (yours.position > best.position) return `${alternative} would have finished ${ordinal(best.position)}.`;
  return time > 0
    ? `Nothing with one stop finishes higher. ${alternative} would have been ${num(time, 1)} s quicker.`
    : `Nothing with one stop finishes higher, and you were ${num(-time, 1)} s quicker than the best of them.`;
}

function Debrief({
  debrief,
  body,
  mine,
  lap,
  retired,
  onSameRace,
  onNewRace,
  busy,
}: {
  debrief: PitWallDebrief | null;
  body: PitWallBody;
  mine: LapRecord;
  lap: number;
  retired: boolean;
  onSameRace: () => void;
  onNewRace: () => void;
  busy: boolean;
}) {
  const gained = body.grid_position - mine.position;
  const byCompound = React.useMemo(() => {
    const groups = new Map<string, PitWallDebrief["alternatives"]>();
    for (const option of debrief?.alternatives ?? []) {
      const key = option.stops[0].compound;
      groups.set(key, [...(groups.get(key) ?? []), option]);
    }
    return groups;
  }, [debrief]);

  const disqualified = debrief != null && !retired && !debrief.used_two_compounds;
  return (
    <section className="border-b border-rule bg-panel p-4" aria-label="Result">
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)]">
        <div>
          <h2 className={cn("font-display text-3xl uppercase", retired || disqualified ? "text-alert" : "text-signal")}>
            {retired ? "Retired" : disqualified ? "Disqualified" : `${ordinal(mine.position)} place`}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-ink">
            {debrief ? verdict(debrief, body, retired, lap) : "Working out what else could have happened."}
          </p>
          {!retired && !disqualified ? (
            <p className="mt-2 text-sm text-ink-dim">
              You started {ordinal(body.grid_position)}
              {gained > 0 ? ` and gained ${gained}` : gained < 0 ? ` and lost ${-gained}` : " and held station"}. You
              stopped on {describeStops(body.stops)}.
              {debrief ? ` The standard plan would have finished ${ordinal(debrief.default_plan.position)}.` : ""}
            </p>
          ) : null}
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="primary" size="lg" disabled={busy} onClick={onSameRace}>
              Same race again
            </Button>
            <Button size="lg" disabled={busy} onClick={onNewRace}>
              Different luck
            </Button>
          </div>
        </div>
        {debrief && !retired ? (
          <div>
            <h3 className="mb-1 text-sm text-ink">Every one-stop race you could have run</h3>
            <div className="mb-1 flex gap-4 text-xs text-ink-dim">
              {[...byCompound.keys()].map((c) => (
                <span key={c} className="flex items-center gap-1.5">
                  <span className="h-0.5 w-4" style={{ backgroundColor: compoundColour(c) }} />
                  {c.toLowerCase()} for the second stint
                </span>
              ))}
            </div>
            <LineChart
              ariaLabel="Finishing time of each one-stop strategy compared with yours, by the lap of the stop"
              xLabel="Lap of the stop"
              yLabel="Seconds slower than you"
              height={210}
              yFormat={(v) => `${v > 0 ? "+" : ""}${v}`}
              markers={body.stops.map((s) => ({ x: s.lap, label: "You" }))}
              series={[...byCompound].map(([c, options]) => ({
                id: c,
                label: c,
                colour: compoundColour(c),
                points: options.map((o) => ({
                  x: o.stops[0].lap,
                  y: o.finished ? o.total_time_s - debrief.yours.total_time_s : null,
                })),
              }))}
              readout={(x) =>
                [...byCompound]
                  .flatMap(([c, options]) => {
                    const o = options.find((option) => option.stops[0].lap === x);
                    return o ? [`Lap ${x} for ${c.toLowerCase()}s: ${ordinal(o.position)}`] : [];
                  })
                  .join(". ")
              }
            />
          </div>
        ) : null}
      </div>
    </section>
  );
}
