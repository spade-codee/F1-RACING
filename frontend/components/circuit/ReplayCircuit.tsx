"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import type { CircuitDetail } from "@/lib/types";
import { sampleTrack } from "@/lib/trackReplay";
import { Button, Segmented } from "@/components/ui/primitives";
import { CircuitMap, type MapDriver } from "./CircuitMap";
import type { SceneMode, SceneProps } from "./CircuitScene";

const CircuitScene = dynamic(() => import("./CircuitScene"), {
  ssr: false,
  loading: () => <div role="status" className="flex h-full items-center justify-center text-sm text-ink-dim">Loading circuit view…</div>,
});

class SceneBoundary extends React.Component<{ children: React.ReactNode; onError: () => void }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onError(); }
  render() { return this.state.failed ? null : this.props.children; }
}

export function ReplayCircuit({ circuit, drivers, onSelect }: {
  circuit: CircuitDetail;
  drivers: MapDriver[];
  onSelect: (id: string) => void;
}) {
  const [view, setView] = React.useState<"2D" | "3D">("3D");
  const [mode, setMode] = React.useState<SceneMode>("SPEED");
  const [inspect, setInspect] = React.useState<number | null>(null);
  const [unavailable, setUnavailable] = React.useState(false);
  const [camera, setCamera] = React.useState<SceneProps["camera"]>({ view: "overview", revision: 0 });
  const supported = circuit.id === "silverstone";
  const show3D = supported && view === "3D" && !unavailable;
  const primary = drivers.find(driver => driver.isPrimary);
  React.useEffect(() => { setInspect(null); }, [primary?.id]);
  const distance = inspect ?? primary?.distance_m ?? 0;
  const point = sampleTrack(circuit.track, circuit.length_m, distance);
  const corner = circuit.corners.find(c => distance >= c.entry_distance_m && distance <= c.exit_distance_m);
  const cameraTo = (next: SceneProps["camera"]["view"]) => setCamera(previous => ({ view: next, revision: previous.revision + 1 }));
  const fail = React.useCallback(() => { setUnavailable(true); setView("2D"); }, []);
  const path = React.useMemo(() => circuit.track.map((p, i) => `${i ? "L" : "M"}${p.d / circuit.length_m * 1000},${65 - (p.speed - circuit.min_speed_kph) / Math.max(1, circuit.top_speed_kph - circuit.min_speed_kph) * 55}`).join(" "), [circuit]);

  return (
    <section aria-label="Circuit replay" className="bg-panel">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule px-4 py-3">
        <div className="flex items-center gap-3">
          <span className="h-2 w-2 bg-signal" />
          <h2 className="font-display text-lg uppercase tracking-wider">{circuit.short_name} <span className="text-ink-faint">/ Circuit table</span></h2>
        </div>
        <div className="flex flex-wrap gap-3">
          <Segmented<SceneMode> ariaLabel="Track overlay" value={mode} onChange={setMode} className="[&>button]:h-9 [&>button]:text-sm" options={[{ value: "SPEED", label: "Speed" }, { value: "BRAKING", label: "Braking" }, { value: "SECTOR", label: "Sectors" }]} />
          {supported && !unavailable && <Segmented<"2D" | "3D"> ariaLabel="Circuit view" value={view} onChange={setView} className="[&>button]:h-9 [&>button]:text-sm" options={[{ value: "2D", label: "2D" }, { value: "3D", label: "3D" }]} />}
        </div>
      </div>
      {(!supported || unavailable) && <p role="status" className="border-b border-rule px-4 py-2 text-sm text-ink-dim">{unavailable ? "3D is unavailable in this browser. The interactive 2D view is ready." : "The 3D prototype is available at Silverstone. This circuit uses the 2D view."}</p>}
      <div className="relative h-[440px] sm:h-[520px]">
        {show3D ? <SceneBoundary onError={fail}><CircuitScene circuit={circuit} drivers={drivers} mode={mode} cursorDistance={distance} camera={camera} onSelect={onSelect} onInspect={setInspect} onUnavailable={fail} /></SceneBoundary> : <CircuitMap circuit={circuit} drivers={drivers} mode={mode} cursorDistance={distance} onCursorChange={setInspect} showCorners={false} className="h-full" />}
        <div className="pointer-events-none absolute left-4 top-4 max-w-[75%]">
          <p className="text-xs uppercase tracking-[0.18em] text-ink-dim">{show3D ? "Silverstone / 3D prototype" : "Circuit overview"}</p>
          <p className="mt-1 text-xs text-ink-faint">{show3D ? "Drag to orbit · scroll to zoom · click to inspect" : "Move over the track to inspect"}</p>
        </div>
        {show3D && <div className="absolute bottom-4 right-4 flex flex-wrap gap-1.5" aria-label="Camera controls">
          {([['overview', 'Reset view'], ['top', 'Top view'], ['driver', 'Follow driver']] as const).map(([value, label]) => <Button key={value} className="h-9 bg-panel/95 px-3 text-sm" aria-pressed={camera.view === value} disabled={value === "driver" && !primary} onClick={() => cameraTo(value)}>{label}</Button>)}
        </div>}
        <div className="pointer-events-none absolute bottom-16 left-4 text-xs text-ink-dim sm:bottom-4">
          {mode === "SPEED" ? <><div className="mb-1 h-1.5 w-32" style={{ background: "linear-gradient(to right, rgb(40,62,120), rgb(58,150,160) 45%, rgb(190,226,74) 75%, rgb(255,255,240))" }} />{Math.round(circuit.min_speed_kph)} — {Math.round(circuit.top_speed_kph)} km/h</> : mode === "BRAKING" ? "Red = harder braking" : "Purple S1 · Green S2 · Yellow S3"}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-y border-rule px-4 py-3" aria-label="Focus driver">
        <span className="mr-1 text-sm text-ink-dim">Focus</span>
        {drivers.map(driver => <button key={driver.id} type="button" aria-pressed={driver.isPrimary} onClick={() => { onSelect(driver.id); setInspect(null); }} className={`flex min-h-9 items-center gap-2 border px-2.5 font-mono text-sm ${driver.isPrimary ? "border-signal bg-signal/10 text-signal" : "border-rule text-ink-dim hover:border-ink-faint"}`}><span className="h-2 w-2 rounded-full" style={{ background: driver.colour }} />{driver.code}{driver.inPit ? " · PIT" : ""}</button>)}
      </div>
      <div className="px-4 py-3">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-ink-dim">{inspect == null ? `${primary?.code ?? "Reference"} · ` : "Inspecting · "}<span className="text-ink">{corner ? `T${corner.number} ${corner.name}` : `Sector ${point.sector} straight`}</span></p>
          <label className="flex items-center gap-2 text-sm text-ink-dim">Inspect corner
            <select aria-label="Inspect corner" value={inspect == null ? "" : corner?.number ?? "point"} onChange={event => { const selected = circuit.corners.find(c => c.number === Number(event.target.value)); setInspect(selected?.apex_distance_m ?? null); }} className="h-9 max-w-[190px] border border-rule bg-panel px-2 text-sm text-ink">
              <option value="">Follow selected driver</option><option value="point" disabled>Track point</option>
              {circuit.corners.map(c => <option key={c.number} value={c.number}>T{c.number} · {c.name}</option>)}
            </select>
          </label>
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[["Reference speed", `${Math.round(point.speed)} km/h`], ["Throttle", `${Math.round(point.throttle)}%`], ["Brake", `${Math.round(point.brake)}%`], ["Distance", `${Math.round(distance)} m`]].map(([label, value]) => <div key={label}><p className="text-xs text-ink-faint">{label}</p><p className="font-mono text-lg text-ink">{value}</p></div>)}
        </div>
        <svg viewBox="0 0 1000 74" className="mt-3 h-16 w-full" preserveAspectRatio="none" role="img" aria-label="Modelled reference speed around the lap, with the current inspection position">
          <path d={`${path} L1000,74 L0,74 Z`} fill="#D9FF47" opacity="0.06" /><path d={path} fill="none" stroke="#81959f" strokeWidth="1.5" vectorEffect="non-scaling-stroke" /><line x1={distance / circuit.length_m * 1000} x2={distance / circuit.length_m * 1000} y1="0" y2="74" stroke="#D9FF47" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
        </svg>
        <input aria-label="Inspect lap distance" type="range" min="0" max={circuit.length_m - 1} value={distance} onChange={event => setInspect(Number(event.target.value))} className="w-full accent-[#D9FF47]" />
        {inspect != null && <Button className="mt-2 h-9 text-sm" onClick={() => setInspect(null)}>Follow selected driver</Button>}
        <p className="mt-2 text-xs leading-relaxed text-ink-faint">Modelled reference telemetry · reconstructed car positions · approximate geometry{show3D ? " and road width" : ""}. Playback compresses each lap to 3 seconds at 1×.</p>
      </div>
    </section>
  );
}
