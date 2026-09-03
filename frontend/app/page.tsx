"use client";

/**
 * Landing page.
 *
 * The interface is the visual identity: the hero is a live circuit solved by
 * the actual lap-time model with a car running the actual speed profile, not a
 * decorative loop. If the backend is down the page says so plainly rather than
 * faking a graphic -- which is the same data-honesty rule the rest of the
 * platform follows.
 */

import * as React from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { cn, distanceKm, lapTime, num, pct } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { CircuitMap, type MapMode } from "@/components/circuit/CircuitMap";
import {
  BarMeter,
  Button,
  Label,
  LoadingPanel,
  Panel,
  ProvenanceTag,
  StatusDot,
} from "@/components/ui/primitives";

const HERO_CIRCUIT = "spa";

/** Cycles the hero map through visualisation modes so the data reads as live. */
const HERO_MODES: MapMode[] = ["SPEED", "THROTTLE", "BRAKING", "TYRE_LOAD"];

export default function LandingPage() {
  const { data: circuit, error, loading } = useAsync(
    () => api.circuit(HERO_CIRCUIT, 2),
    [],
    { cacheKey: `circuit:${HERO_CIRCUIT}` },
  );
  const { data: validation } = useAsync(() => api.circuitValidation(), [], {
    cacheKey: "validation",
  });

  const [modeIndex, setModeIndex] = React.useState(0);
  const [carDistance, setCarDistance] = React.useState(0);

  // Rotate the visualisation mode.
  React.useEffect(() => {
    const timer = setInterval(
      () => setModeIndex((index) => (index + 1) % HERO_MODES.length),
      5200,
    );
    return () => clearInterval(timer);
  }, []);

  /**
   * Drive the car around the lap at the model's own speed.
   *
   * Advancing by `speed * dt` rather than by a constant means the marker slows
   * for the corners and accelerates down the straights exactly as the solved
   * lap does -- the motion itself is a readout.
   */
  React.useEffect(() => {
    if (!circuit) return;
    let raf = 0;
    let last = performance.now();

    const step = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      setCarDistance((previous) => {
        const lapLength = circuit.length_m;
        const track = circuit.track;
        const index = Math.min(
          track.length - 1,
          Math.floor((previous / lapLength) * track.length),
        );
        const speedMs = (track[index]?.speed ?? 200) / 3.6;
        return (previous + speedMs * dt * 2.2) % lapLength;
      });
      raf = requestAnimationFrame(step);
    };

    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [circuit]);

  const mode = HERO_MODES[modeIndex];

  return (
    <div className="min-h-screen bg-void">
      {/* ---- Top bar ------------------------------------------------------ */}
      <header className="sticky top-0 z-30 border-b border-rule bg-void/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1500px] items-center justify-between gap-4 px-5 py-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-6 w-6 items-center justify-center border border-signal/50">
              <span className="h-2 w-2 bg-signal" />
            </span>
            <span className="font-display text-xs uppercase tracking-[0.18em] text-ink">
              Race Intelligence
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Link href="/circuits">
              <Button variant="ghost" size="md">
                Circuits
              </Button>
            </Link>
            <Link href="/dashboard">
              <Button variant="default" size="md">
                Explore the platform
              </Button>
            </Link>
            <Link href="/simulator">
              <Button variant="primary" size="md">
                Run a simulation
              </Button>
            </Link>
          </div>
        </div>
      </header>

      {/* ---- Hero --------------------------------------------------------- */}
      <section className="relative overflow-hidden border-b border-rule">
        <div className="mx-auto grid max-w-[1500px] grid-cols-1 gap-0 lg:grid-cols-[minmax(0,0.86fr)_minmax(0,1.14fr)]">
          {/* Copy */}
          <div className="flex flex-col justify-center px-5 py-14 lg:py-20">
            <div className="stagger">
              <div className="mb-5 flex items-center gap-2">
                <StatusDot tone="ok" live />
                <Label>Motorsport simulation &amp; strategy platform</Label>
              </div>

              <h1 className="font-display text-4xl uppercase leading-[0.88] tracking-[-0.01em] text-ink sm:text-5xl">
                Understand
                <br />
                <span className="text-ink-faint">the</span> race
                <span className="text-signal">.</span>
              </h1>

              <p className="mt-6 max-w-md text-md leading-relaxed text-ink-dim">
                Simulation, strategy and telemetry intelligence for modern
                motorsport.
              </p>

              <p className="mt-4 max-w-md text-sm leading-relaxed text-ink-faint">
                A quasi-steady-state lap-time solver drives a tyre degradation
                model, a strategy optimiser and a vectorised Monte Carlo race
                engine. Every number on screen is traceable to the model that
                produced it.
              </p>

              {/* The thesis, as a diagram */}
              <div className="mt-8 flex flex-wrap items-center gap-x-1.5 gap-y-2">
                {["Data", "Model", "Simulation", "Strategy", "Visualisation"].map(
                  (stage, index, all) => (
                    <React.Fragment key={stage}>
                      <span
                        className={cn(
                          "border px-2 py-1 font-display text-micro uppercase tracking-[0.13em]",
                          index === all.length - 1
                            ? "border-signal/50 text-signal"
                            : "border-rule-strong text-ink-faint",
                        )}
                      >
                        {stage}
                      </span>
                      {index < all.length - 1 ? (
                        <span className="text-ink-ghost">→</span>
                      ) : null}
                    </React.Fragment>
                  ),
                )}
              </div>

              <div className="mt-9 flex flex-wrap gap-2">
                <Link href="/dashboard">
                  <Button variant="primary" size="lg">
                    Explore the platform
                  </Button>
                </Link>
                <Link href="/simulator">
                  <Button variant="default" size="lg">
                    Run 10,000 races
                  </Button>
                </Link>
              </div>
            </div>
          </div>

          {/* Live map */}
          <div className="relative min-h-[420px] border-l border-rule bg-panel lg:min-h-[620px]">
            <div className="absolute left-0 right-0 top-0 z-10 flex items-center justify-between gap-3 border-b border-rule bg-panel/80 px-3 py-2 backdrop-blur">
              <div className="flex items-baseline gap-2.5">
                <span className="label-micro text-ink-dim">
                  {circuit ? circuit.name : "Loading circuit"}
                </span>
                {circuit ? (
                  <span className="font-mono text-micro text-ink-ghost">
                    {distanceKm(circuit.length_m)} · {circuit.corner_count} corners
                  </span>
                ) : null}
              </div>
              <div className="flex items-center gap-2">
                <span className="label-micro text-signal">{mode.replace("_", " ")}</span>
                <ProvenanceTag provenance="MODEL_OUTPUT" />
              </div>
            </div>

            {/* Inset for the header strip above and the readout strip below, so
                the map is never drawn underneath either. */}
            <div className="h-full pb-[57px] pt-[37px]">
              {loading ? <LoadingPanel label="Solving lap" className="h-full" /> : null}

              {error ? (
                <div className="flex h-full flex-col items-center justify-center gap-3 p-8 text-center">
                  <StatusDot tone="alert" />
                  <p className="max-w-sm text-sm text-ink-dim">{error.message}</p>
                  {error.hint ? (
                    <code className="border border-rule bg-panel px-2 py-1 font-mono text-micro text-ink-faint">
                      {error.hint}
                    </code>
                  ) : null}
                </div>
              ) : null}

              {circuit ? (
                <CircuitMap
                  circuit={circuit}
                  mode={mode}
                  interactive={false}
                  showCorners={false}
                  showSectorMarkers={false}
                  drivers={[
                    {
                      id: "hero",
                      code: "",
                      colour: "#D9FF47",
                      distance_m: carDistance,
                      isPrimary: true,
                    },
                  ]}
                  className="h-full"
                />
              ) : null}
            </div>

            {/* Live readout strip */}
            {circuit ? (
              <div className="absolute bottom-0 left-0 right-0 grid grid-cols-4 border-t border-rule bg-panel/85 backdrop-blur">
                {[
                  { label: "Modelled lap", value: lapTime(circuit.reference_lap_time_s) },
                  { label: "Top speed", value: `${Math.round(circuit.top_speed_kph)}`, unit: "kph" },
                  { label: "Min speed", value: `${Math.round(circuit.min_speed_kph)}`, unit: "kph" },
                  { label: "Elevation", value: `${Math.round(circuit.characteristics.elevation_range_m)}`, unit: "m" },
                ].map((item) => (
                  <div key={item.label} className="border-r border-rule px-3 py-2 last:border-r-0">
                    <Label className="mb-0.5">{item.label}</Label>
                    <div className="readout text-sm text-ink">
                      {item.value}
                      {item.unit ? (
                        <span className="ml-0.5 text-micro text-ink-ghost">{item.unit}</span>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      </section>

      {/* ---- Capability previews ------------------------------------------ */}
      <section className="mx-auto max-w-[1500px] px-5 py-14">
        <div className="mb-7 flex items-end justify-between gap-4">
          <div>
            <Label className="mb-2">The workflow</Label>
            <h2 className="font-display text-2xl uppercase tracking-[0.04em] text-ink">
              From geometry to a ranked strategy
            </h2>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
          {[
            {
              step: "01",
              title: "Circuit intelligence",
              body: "Circuits are authored as curvature spines and integrated into geometry, so corner speeds come from physics rather than from a picture.",
              href: "/circuits",
              cta: "Explore circuits",
              metric: circuit
                ? { label: "Corners solved", value: String(circuit.corners.length) }
                : null,
            },
            {
              step: "02",
              title: "Telemetry analysis",
              body: "Speed, throttle, brake, gear and RPM all derive from one solved lap, so the channels are mutually consistent. Move the cursor and the track highlights.",
              href: "/telemetry",
              cta: "Compare drivers",
              metric: circuit
                ? {
                    label: "Samples per lap",
                    value: String(circuit.track.length),
                  }
                : null,
            },
            {
              step: "03",
              title: "Strategy optimiser",
              body: "Race time decomposes so that strategies compare exactly on tyre cost plus pit loss. The optimal stint split is solved by dynamic programming, not sampled.",
              href: "/strategy",
              cta: "Optimise a race",
              metric: { label: "Search", value: "Exact DP" },
            },
            {
              step: "04",
              title: "Monte Carlo",
              body: "Ten thousand races as array operations over a (simulations × drivers) state matrix. Distributions, not a single prediction.",
              href: "/simulator",
              cta: "Run a simulation",
              metric: { label: "Throughput", value: "~5,800/s" },
            },
          ].map((card) => (
            <Panel key={card.step} className="ticked group flex flex-col p-4 transition-colors hover:border-rule-strong">
              <div className="mb-3 flex items-baseline justify-between">
                <span className="font-mono text-2xl leading-none text-ink-ghost transition-colors group-hover:text-signal">
                  {card.step}
                </span>
                {card.metric ? (
                  <div className="text-right">
                    <Label className="mb-0.5">{card.metric.label}</Label>
                    <div className="readout text-xs text-ink-dim">{card.metric.value}</div>
                  </div>
                ) : null}
              </div>
              <h3 className="mb-2 font-display text-md uppercase tracking-[0.08em] text-ink">
                {card.title}
              </h3>
              <p className="mb-4 flex-1 text-xs leading-relaxed text-ink-faint">
                {card.body}
              </p>
              <Link
                href={card.href}
                className="font-display text-micro uppercase tracking-[0.14em] text-ink-dim transition-colors hover:text-signal"
              >
                {card.cta} →
              </Link>
            </Panel>
          ))}
        </div>
      </section>

      {/* ---- Validation --------------------------------------------------- */}
      <section className="border-t border-rule bg-panel/40">
        <div className="mx-auto grid max-w-[1500px] grid-cols-1 gap-8 px-5 py-14 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
          <div>
            <Label className="mb-2">Model validation</Label>
            <h2 className="mb-4 font-display text-2xl uppercase tracking-[0.04em] text-ink">
              The model shows its error
            </h2>
            <p className="mb-4 max-w-md text-sm leading-relaxed text-ink-dim">
              A simulation platform that cannot show how far it sits from
              reality is asking to be taken on trust. Every modelled qualifying
              lap is compared against the published lap record, using one global
              grip calibration for the whole library — never a per-circuit
              correction that would hide a bad geometry behind a good-looking
              table.
            </p>
            {validation ? (
              <div className="flex gap-6">
                <div>
                  <Label className="mb-1">RMS error</Label>
                  <div className="readout text-xl text-signal">
                    {pct(validation.rms_relative_error, 2)}
                  </div>
                </div>
                <div>
                  <Label className="mb-1">Mean bias</Label>
                  <div className="readout text-xl text-ink">
                    {validation.mean_bias > 0 ? "+" : "−"}
                    {pct(Math.abs(validation.mean_bias), 2)}
                  </div>
                </div>
                <div>
                  <Label className="mb-1">Calibration</Label>
                  <div className="readout text-xl text-ink">
                    {num(validation.grip_calibration, 3)}
                  </div>
                </div>
              </div>
            ) : null}
          </div>

          <Panel className="overflow-hidden">
            <div className="panel-head">
              <span className="label-micro text-ink-dim">
                Modelled qualifying vs published lap record
              </span>
              <ProvenanceTag provenance="PUBLIC" />
            </div>
            <table className="w-full">
              <thead>
                <tr className="border-b border-rule">
                  {["Circuit", "Modelled", "Record", "Error"].map((heading, index) => (
                    <th
                      key={heading}
                      className={cn(
                        "label-micro px-3 py-1.5 font-normal",
                        index === 0 ? "text-left" : "text-right",
                      )}
                    >
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {validation?.rows.map((row) => (
                  <tr key={row.circuit_id} className="border-b border-rule last:border-b-0">
                    <td className="px-3 py-1.5 text-xs text-ink">{row.circuit_name}</td>
                    <td className="readout px-3 py-1.5 text-right text-xs text-ink-dim">
                      {lapTime(row.modelled_qualifying_s)}
                    </td>
                    <td className="readout px-3 py-1.5 text-right text-xs text-ink-faint">
                      {lapTime(row.published_lap_record_s)}
                    </td>
                    <td
                      className={cn(
                        "readout px-3 py-1.5 text-right text-xs",
                        row.relative_error == null
                          ? "text-ink-ghost"
                          : Math.abs(row.relative_error) < 0.035
                            ? "text-ok"
                            : "text-warn",
                      )}
                    >
                      {row.relative_error == null
                        ? "—"
                        : `${row.relative_error > 0 ? "+" : "−"}${pct(Math.abs(row.relative_error), 2)}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
      </section>

      {/* ---- Circuit fingerprint ------------------------------------------ */}
      {circuit ? (
        <section className="border-t border-rule">
          <div className="mx-auto grid max-w-[1500px] grid-cols-1 gap-8 px-5 py-14 lg:grid-cols-2">
            <div>
              <Label className="mb-2">Derived, not asserted</Label>
              <h2 className="mb-4 font-display text-2xl uppercase tracking-[0.04em] text-ink">
                Circuit character is computed
              </h2>
              <p className="max-w-md text-sm leading-relaxed text-ink-dim">
                These indices are functionals of the solved speed profile —
                the share of the lap at full throttle, the integral of lateral
                force, the kinetic energy shed under braking. They are model
                output with stated definitions, not editorial ratings.
              </p>
            </div>
            <Panel className="p-4">
              <div className="mb-3 flex items-center justify-between">
                <span className="label-micro text-ink-dim">
                  {circuit.short_name} fingerprint
                </span>
                <ProvenanceTag provenance="MODEL_OUTPUT" />
              </div>
              <div className="space-y-2">
                <BarMeter
                  label="High speed"
                  value={circuit.characteristics.high_speed_fraction}
                  valueLabel={pct(circuit.characteristics.high_speed_fraction, 0)}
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
              </div>
            </Panel>
          </div>
        </section>
      ) : null}

      {/* ---- Honesty note -------------------------------------------------- */}
      <footer className="border-t border-rule bg-panel">
        <div className="mx-auto max-w-[1500px] px-5 py-10">
          <div className="grid grid-cols-1 gap-8 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <div>
              <Label className="mb-2.5">What this is, and is not</Label>
              <p className="max-w-2xl text-xs leading-relaxed text-ink-faint">
                Race Intelligence is an open engineering demonstration. It does
                not reproduce any Formula 1 team&rsquo;s internal simulator, and
                it has no access to proprietary telemetry. The drivers and
                constructors are fictional. Circuit geometry is an approximation
                authored from public layout information; lap distance, corner
                count and lap records are public data. Every other number is
                produced by the models in this repository, and each response
                carries a provenance label saying which.
              </p>
            </div>
            <div className="flex flex-wrap content-start gap-1.5">
              {(["PUBLIC", "MODEL_OUTPUT", "SIMULATED", "ESTIMATED"] as const).map(
                (provenance) => (
                  <ProvenanceTag key={provenance} provenance={provenance} />
                ),
              )}
            </div>
          </div>
          <div className="mt-8 flex items-center justify-between border-t border-rule pt-4">
            <span className="font-mono text-micro text-ink-ghost">
              Race Intelligence · Motorsport simulation, strategy &amp; telemetry
            </span>
            <Link
              href="/dashboard"
              className="font-display text-micro uppercase tracking-[0.14em] text-ink-dim transition-colors hover:text-signal"
            >
              Enter the platform →
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
