"use client";

/**
 * Interactive circuit visualisation.
 *
 * The track is drawn from the integrated centreline the backend computes, not
 * from an image. Every sample carries speed, throttle, brake, lateral load,
 * curvature, sector and DRS state, so a visualisation mode is a choice of
 * which channel colours the path -- the geometry never changes.
 *
 * Rendering approach
 * ------------------
 * The coloured track is one `<path>` per sample pair. At ~740 samples that is
 * well within what SVG handles smoothly, and it keeps every segment
 * individually addressable for hit-testing and colouring. The segment list is
 * memoised on (circuit, mode), so panning and zooming -- which only change a
 * transform on the parent `<g>` -- never rebuild it.
 *
 * Pan and zoom are applied as a single SVG transform rather than by
 * recomputing coordinates, so they stay at 60fps regardless of track
 * complexity.
 */

import * as React from "react";
import { useSize } from "@/components/charts/Charts";
import { cn, compoundColour, deltaColour, speedColour, withAlpha } from "@/lib/format";
import type { CircuitDetail, TrackPoint } from "@/lib/types";

export type MapMode =
  | "SPEED"
  | "THROTTLE"
  | "BRAKING"
  | "TYRE_LOAD"
  | "SECTOR"
  | "DELTA"
  | "RACING_LINE"
  | "ELEVATION";

export const MAP_MODES: Array<{ value: MapMode; label: string; title: string }> = [
  { value: "SPEED", label: "Speed", title: "Colour the track by modelled speed" },
  { value: "THROTTLE", label: "Throttle", title: "Throttle application around the lap" },
  { value: "BRAKING", label: "Brake", title: "Braking zones and intensity" },
  { value: "TYRE_LOAD", label: "Tyre load", title: "Estimated lateral tyre load" },
  { value: "SECTOR", label: "Sector", title: "Timing sector boundaries" },
  { value: "DELTA", label: "Delta", title: "Where driver A gains or loses to driver B" },
  { value: "RACING_LINE", label: "Line", title: "Racing line and corner sequence" },
  { value: "ELEVATION", label: "Elevation", title: "Elevation change around the lap" },
];

export interface MapDriver {
  id: string;
  code: string;
  colour: string;
  /** Distance along the lap, metres. Wraps automatically. */
  distance_m: number;
  position?: number;
  compound?: string;
  isPrimary?: boolean;
  inPit?: boolean;
}

interface CircuitMapProps {
  circuit: CircuitDetail;
  mode?: MapMode;
  drivers?: MapDriver[];
  /** Distance of the synchronised telemetry cursor, metres. */
  cursorDistance?: number | null;
  onCursorChange?: (distance: number | null) => void;
  /** Delta trace, required for DELTA mode. */
  deltaTrace?: { distance_m: number[]; gain_rate_s_per_km: number[] } | null;
  showCorners?: boolean;
  showDrs?: boolean;
  showPitLane?: boolean;
  showSectorMarkers?: boolean;
  interactive?: boolean;
  className?: string;
  /** Slim presentation for small panels: hides labels and legend. */
  compact?: boolean;
}

/** Margin around the track, as a share of its longer side: room for labels. */
const PADDING = 0.09;

/* -------------------------------------------------------------------------- */
/* Colour resolution per mode                                                  */
/* -------------------------------------------------------------------------- */

function segmentColour(
  mode: MapMode,
  point: TrackPoint,
  bounds: { minSpeed: number; maxSpeed: number; minElev: number; maxElev: number },
  deltaLookup: ((distance: number) => number) | null,
): string {
  switch (mode) {
    case "SPEED":
      return speedColour(point.speed, bounds.minSpeed, bounds.maxSpeed);

    case "THROTTLE": {
      const t = point.throttle / 100;
      // Dark slate where the driver is off the throttle, hi-vis where pinned.
      return `rgb(${Math.round(30 + 40 * t)},${Math.round(45 + 190 * t)},${Math.round(55 + 20 * t)})`;
    }

    case "BRAKING": {
      const b = point.brake / 100;
      if (b < 0.02) return "#20262C";
      return `rgb(${Math.round(120 + 135 * b)},${Math.round(50 - 20 * b)},${Math.round(50 - 20 * b)})`;
    }

    case "TYRE_LOAD": {
      // Lateral load is what actually wears the tyre; 5 g is the model's
      // practical ceiling for this class of car.
      const load = Math.min(1, Math.abs(point.lateral_g) / 5);
      return `rgb(${Math.round(35 + 220 * load)},${Math.round(40 + 130 * load)},${Math.round(60 - 30 * load)})`;
    }

    case "SECTOR":
      return ["#B36BFF", "#3DD68C", "#FFD23F"][point.sector - 1] ?? "#9AA3AC";

    case "DELTA": {
      if (!deltaLookup) return "#2A3138";
      return deltaColour(deltaLookup(point.d));
    }

    case "ELEVATION": {
      const t =
        (point.elevation - bounds.minElev) /
        Math.max(1e-6, bounds.maxElev - bounds.minElev);
      return `rgb(${Math.round(40 + 180 * t)},${Math.round(70 + 120 * t)},${Math.round(120 + 80 * t)})`;
    }

    case "RACING_LINE":
    default:
      return "#3A444E";
  }
}

/* -------------------------------------------------------------------------- */

export function CircuitMap({
  circuit,
  mode = "SPEED",
  drivers = [],
  cursorDistance = null,
  onCursorChange,
  deltaTrace = null,
  showCorners = true,
  showDrs = true,
  showPitLane = true,
  showSectorMarkers = true,
  interactive = true,
  className,
  compact = false,
}: CircuitMapProps) {
  const svgRef = React.useRef<SVGSVGElement>(null);
  const { ref: frameRef, ...size } = useSize<HTMLDivElement>();
  const [transform, setTransform] = React.useState({ k: 1, x: 0, y: 0 });
  const [dragging, setDragging] = React.useState(false);
  const dragOrigin = React.useRef<{ x: number; y: number; tx: number; ty: number } | null>(
    null,
  );

  const track = circuit.track;

  /* -- view box ---------------------------------------------------------- */
  const view = React.useMemo(() => {
    const [minX, minY, maxX, maxY] = circuit.bounds;
    const padding = Math.max(maxX - minX, maxY - minY) * PADDING;
    const width = maxX - minX + padding * 2;
    const height = maxY - minY + padding * 2;
    return { minX: minX - padding, minY: minY - padding, width, height };
  }, [circuit.bounds]);

  /* -- channel bounds ---------------------------------------------------- */
  const channelBounds = React.useMemo(() => {
    let minSpeed = Infinity;
    let maxSpeed = -Infinity;
    let minElev = Infinity;
    let maxElev = -Infinity;
    for (const point of track) {
      if (point.speed < minSpeed) minSpeed = point.speed;
      if (point.speed > maxSpeed) maxSpeed = point.speed;
      if (point.elevation < minElev) minElev = point.elevation;
      if (point.elevation > maxElev) maxElev = point.elevation;
    }
    return { minSpeed, maxSpeed, minElev, maxElev };
  }, [track]);

  /* -- delta lookup ------------------------------------------------------ */
  const deltaLookup = React.useMemo(() => {
    if (!deltaTrace || deltaTrace.distance_m.length === 0) return null;
    const xs = deltaTrace.distance_m;
    const ys = deltaTrace.gain_rate_s_per_km;
    return (distance: number) => {
      // Samples are uniformly spaced, so index arithmetic beats a binary search.
      const span = xs[xs.length - 1] - xs[0];
      const index = Math.round(((distance - xs[0]) / Math.max(1e-6, span)) * (xs.length - 1));
      return ys[Math.max(0, Math.min(ys.length - 1, index))] ?? 0;
    };
  }, [deltaTrace]);

  /* -- coloured segments ------------------------------------------------- */
  const segments = React.useMemo(() => {
    const list: Array<{ d: string; colour: string; width: number }> = [];
    for (let i = 0; i < track.length; i++) {
      const a = track[i];
      const b = track[(i + 1) % track.length];
      const colour = segmentColour(mode, a, channelBounds, deltaLookup);
      // Braking mode thickens the braking zones so they read as events rather
      // than as a colour wash.
      const width =
        mode === "BRAKING" && a.brake > 5
          ? 9 + (a.brake / 100) * 7
          : mode === "TYRE_LOAD"
            ? 8 + Math.min(1, Math.abs(a.lateral_g) / 5) * 6
            : 9;
      list.push({ d: `M${a.x},${a.y}L${b.x},${b.y}`, colour, width });
    }
    return list;
  }, [track, mode, channelBounds, deltaLookup]);

  const outlinePath = React.useMemo(() => {
    if (track.length === 0) return "";
    return (
      track.map((p, i) => `${i === 0 ? "M" : "L"}${p.x},${p.y}`).join("") + "Z"
    );
  }, [track]);

  /* -- interpolate a position at any distance ---------------------------- */
  const positionAt = React.useCallback(
    (distance: number): { x: number; y: number; heading: number } => {
      if (track.length < 2) return { x: 0, y: 0, heading: 0 };
      const lapLength = circuit.length_m;
      const d = ((distance % lapLength) + lapLength) % lapLength;
      const span = lapLength / track.length;
      const index = Math.min(track.length - 1, Math.floor(d / span));
      const next = track[(index + 1) % track.length];
      const current = track[index];
      const f = (d - current.d) / Math.max(1e-6, next.d - current.d || span);
      const x = current.x + (next.x - current.x) * (Number.isFinite(f) ? f : 0);
      const y = current.y + (next.y - current.y) * (Number.isFinite(f) ? f : 0);
      const heading = (Math.atan2(next.y - current.y, next.x - current.x) * 180) / Math.PI;
      return { x, y, heading };
    },
    [track, circuit.length_m],
  );

  /* -- pointer -> distance ----------------------------------------------- */
  const handlePointerMove = React.useCallback(
    (event: React.PointerEvent<SVGSVGElement>) => {
      if (dragging && dragOrigin.current) {
        const scale = view.width / (svgRef.current?.clientWidth || 1);
        setTransform((prev) => ({
          ...prev,
          x: dragOrigin.current!.tx + (event.clientX - dragOrigin.current!.x) * scale,
          y: dragOrigin.current!.ty + (event.clientY - dragOrigin.current!.y) * scale,
        }));
        return;
      }
      if (!onCursorChange || !svgRef.current) return;

      const rect = svgRef.current.getBoundingClientRect();
      const scale = view.width / rect.width;
      // Undo the pan/zoom transform to get back into track coordinates.
      const px = (event.clientX - rect.left) * scale + view.minX;
      const py = (event.clientY - rect.top) * scale + view.minY;
      const tx = (px - transform.x) / transform.k;
      const ty = (py - transform.y) / transform.k;

      let best = Infinity;
      let bestDistance = 0;
      for (const point of track) {
        const dx = point.x - tx;
        const dy = point.y - ty;
        const squared = dx * dx + dy * dy;
        if (squared < best) {
          best = squared;
          bestDistance = point.d;
        }
      }
      // Only report a cursor when the pointer is genuinely near the track,
      // otherwise moving across empty infield would drag the telemetry cursor.
      onCursorChange(Math.sqrt(best) < 120 ? bestDistance : null);
    },
    [dragging, onCursorChange, track, transform, view],
  );

  const handleWheel = React.useCallback(
    (event: React.WheelEvent<SVGSVGElement>) => {
      if (!interactive) return;
      event.preventDefault();
      const factor = event.deltaY < 0 ? 1.16 : 1 / 1.16;
      setTransform((prev) => {
        const k = Math.max(0.6, Math.min(9, prev.k * factor));
        if (!svgRef.current) return { ...prev, k };
        // Zoom about the pointer so the point under the cursor stays put.
        const rect = svgRef.current.getBoundingClientRect();
        const scale = view.width / rect.width;
        const px = (event.clientX - rect.left) * scale + view.minX;
        const py = (event.clientY - rect.top) * scale + view.minY;
        return {
          k,
          x: px - ((px - prev.x) / prev.k) * k,
          y: py - ((py - prev.y) / prev.k) * k,
        };
      });
    },
    [interactive, view],
  );

  const reset = React.useCallback(() => setTransform({ k: 1, x: 0, y: 0 }), []);

  /* -- derived render data ----------------------------------------------- */
  const startFinish = positionAt(0);
  const cursor = cursorDistance != null ? positionAt(cursorDistance) : null;
  const strokeScale = 1 / Math.sqrt(transform.k); // keep strokes visually even
  // The map is drawn in metres. Cars and labels are sized in screen pixels
  // instead, or they shrink to nothing on a long circuit or a small screen.
  const metresPerPixel =
    size.width > 0 ? Math.max(view.width / size.width, view.height / size.height) : 5;
  const markerScale = metresPerPixel * strokeScale;

  const sectorMarks = React.useMemo(
    () =>
      showSectorMarkers
        ? circuit.sector_boundaries_m.map((distance, index) => ({
            ...positionAt(distance),
            label: `S${index + 2}`,
            distance,
          }))
        : [],
    [circuit.sector_boundaries_m, positionAt, showSectorMarkers],
  );

  const drsPaths = React.useMemo(() => {
    if (!showDrs) return [];
    return circuit.drs_zones.map((zone) => {
      const points = track.filter((p) => p.d >= zone.start_m && p.d <= zone.end_m);
      return {
        name: zone.name,
        d: points.map((p, i) => `${i === 0 ? "M" : "L"}${p.x},${p.y}`).join(""),
        mid: points.length ? points[Math.floor(points.length / 2)] : null,
      };
    });
  }, [circuit.drs_zones, showDrs, track]);

  const pitLane = React.useMemo(() => {
    if (!showPitLane) return null;
    // The pit lane is drawn as an offset spur between entry and exit. The real
    // geometry is not part of the circuit definition, so this is an indicative
    // path -- it shows where the lane runs, not its exact shape.
    const entry = positionAt(circuit.pit_entry_m);
    const exit = positionAt(circuit.pit_exit_m);
    const lapLength = circuit.length_m;
    const samples: Array<{ x: number; y: number }> = [];
    const span =
      circuit.pit_exit_m > circuit.pit_entry_m
        ? circuit.pit_exit_m - circuit.pit_entry_m
        : lapLength - circuit.pit_entry_m + circuit.pit_exit_m;
    const steps = 26;
    for (let i = 0; i <= steps; i++) {
      const d = circuit.pit_entry_m + (span * i) / steps;
      const here = positionAt(d);
      const ahead = positionAt(d + 8);
      // Offset perpendicular to the direction of travel.
      const dx = ahead.x - here.x;
      const dy = ahead.y - here.y;
      const len = Math.hypot(dx, dy) || 1;
      const taper = Math.sin((i / steps) * Math.PI); // meet the track at both ends
      const offset = 26 * taper;
      samples.push({ x: here.x - (dy / len) * offset, y: here.y + (dx / len) * offset });
    }
    return {
      d: samples.map((p, i) => `${i === 0 ? "M" : "L"}${p.x},${p.y}`).join(""),
      entry,
      exit,
    };
  }, [circuit, positionAt, showPitLane]);

  // Label a car only where its code stays readable; the focused car goes first.
  const placed: { x: number; y: number }[] = [];
  const cars = [...drivers]
    .sort((a, b) => Number(b.isPrimary ?? false) - Number(a.isPrimary ?? false))
    .map((driver) => {
      const point = positionAt(driver.distance_m);
      const labelled =
        !compact &&
        placed.every(
          (other) =>
            Math.abs(other.x - point.x) > 46 * markerScale ||
            Math.abs(other.y - point.y) > 13 * markerScale,
        );
      if (labelled) placed.push(point);
      return { driver, point, labelled };
    })
    .reverse(); // drawn last, so the focused car sits on top

  return (
    <div ref={frameRef} className={cn("relative h-full w-full overflow-hidden bg-void", className)}>
      <svg
        ref={svgRef}
        viewBox={`${view.minX} ${view.minY} ${view.width} ${view.height}`}
        className={cn(
          "h-full w-full touch-none select-none",
          interactive && (dragging ? "cursor-grabbing" : "cursor-crosshair"),
        )}
        onWheel={handleWheel}
        onPointerMove={handlePointerMove}
        onPointerLeave={() => {
          onCursorChange?.(null);
          setDragging(false);
        }}
        onPointerDown={(event) => {
          if (!interactive || event.button !== 0) return;
          if (!event.shiftKey && !event.metaKey && event.pointerType === "mouse") {
            // Plain drag pans; the cursor readout continues to work on move.
          }
          setDragging(true);
          dragOrigin.current = {
            x: event.clientX,
            y: event.clientY,
            tx: transform.x,
            ty: transform.y,
          };
          (event.target as Element).setPointerCapture?.(event.pointerId);
        }}
        onPointerUp={() => setDragging(false)}
        role="img"
        aria-label={`${circuit.name} track map, coloured by ${mode.toLowerCase().replace("_", " ")}`}
      >
        <defs>
          <filter id="ri-glow" x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation="7" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
          <filter id="ri-soft" x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation="14" />
          </filter>
        </defs>

        <g transform={`translate(${transform.x},${transform.y}) scale(${transform.k})`}>
          {/* Track shadow: gives the ribbon physical presence against the grid */}
          <path
            d={outlinePath}
            fill="none"
            stroke="#000"
            strokeWidth={26 * strokeScale}
            strokeLinejoin="round"
            strokeLinecap="round"
            opacity={0.85}
            filter="url(#ri-soft)"
          />

          {/* Track kerb edge */}
          <path
            d={outlinePath}
            fill="none"
            stroke="#1C2228"
            strokeWidth={16 * strokeScale}
            strokeLinejoin="round"
            strokeLinecap="round"
          />

          {/* Pit lane */}
          {pitLane ? (
            <g>
              <path
                d={pitLane.d}
                fill="none"
                stroke="#1A2026"
                strokeWidth={7 * strokeScale}
                strokeLinecap="round"
              />
              <path
                d={pitLane.d}
                fill="none"
                stroke="#4A555F"
                strokeWidth={2 * strokeScale}
                strokeDasharray={`${5 * strokeScale} ${5 * strokeScale}`}
                strokeLinecap="round"
              />
            </g>
          ) : null}

          {/* DRS zones: a hi-vis rail alongside the racing surface */}
          {drsPaths.map((zone) => (
            <path
              key={zone.name}
              d={zone.d}
              fill="none"
              stroke="#D9FF47"
              strokeWidth={3 * strokeScale}
              strokeLinecap="round"
              opacity={0.5}
              transform={`translate(0, ${-13 * strokeScale})`}
            />
          ))}

          {/* The data ribbon */}
          <g strokeLinecap="round">
            {segments.map((segment, index) => (
              <path
                key={index}
                d={segment.d}
                stroke={segment.colour}
                strokeWidth={segment.width * strokeScale}
                fill="none"
              />
            ))}
          </g>

          {/* Racing line mode draws the geometric line over a muted ribbon */}
          {mode === "RACING_LINE" ? (
            <path
              d={outlinePath}
              fill="none"
              stroke="#D9FF47"
              strokeWidth={2.2 * strokeScale}
              strokeDasharray={`${14 * strokeScale} ${9 * strokeScale}`}
              opacity={0.9}
            />
          ) : null}

          {/* Sector boundaries */}
          {sectorMarks.map((mark) => (
            <g key={mark.label} transform={`translate(${mark.x},${mark.y})`}>
              <line
                x1={0}
                y1={-15 * strokeScale}
                x2={0}
                y2={15 * strokeScale}
                stroke="#5E666E"
                strokeWidth={1.6 * strokeScale}
                transform={`rotate(${mark.heading})`}
              />
              {!compact ? (
                <text
                  x={0}
                  y={-24 * strokeScale}
                  textAnchor="middle"
                  className="font-display"
                  fontSize={15 * strokeScale}
                  fill="#5E666E"
                  letterSpacing="1.4"
                >
                  {mark.label}
                </text>
              ) : null}
            </g>
          ))}

          {/* Start / finish */}
          <g transform={`translate(${startFinish.x},${startFinish.y}) rotate(${startFinish.heading})`}>
            <rect
              x={-1.6 * strokeScale}
              y={-16 * strokeScale}
              width={3.2 * strokeScale}
              height={32 * strokeScale}
              fill="#E9ECEF"
            />
            {!compact ? (
              <text
                x={0}
                y={-24 * strokeScale}
                textAnchor="middle"
                className="font-display"
                fontSize={15 * strokeScale}
                fill="#E9ECEF"
                letterSpacing="1.4"
                transform={`rotate(${-startFinish.heading})`}
              >
                S/F
              </text>
            ) : null}
          </g>

          {/* Corner numbers */}
          {showCorners && !compact
            ? circuit.corners.map((corner) => {
                const point = positionAt(corner.apex_distance_m);
                const ahead = positionAt(corner.apex_distance_m + 10);
                const dx = ahead.x - point.x;
                const dy = ahead.y - point.y;
                const len = Math.hypot(dx, dy) || 1;
                // Push the label to the outside of the corner.
                const sign = corner.direction === "LEFT" ? 1 : -1;
                const offset = 20 * markerScale;
                const lx = point.x + (dy / len) * offset * sign;
                const ly = point.y - (dx / len) * offset * sign;
                return (
                  <g key={corner.number}>
                    <line
                      x1={point.x}
                      y1={point.y}
                      x2={lx}
                      y2={ly}
                      stroke="#2A3138"
                      strokeWidth={1 * markerScale}
                    />
                    <circle cx={lx} cy={ly} r={8 * markerScale} fill="#0C0E10" stroke="#272E36" strokeWidth={1 * markerScale} />
                    <text
                      x={lx}
                      y={ly + 4 * markerScale}
                      textAnchor="middle"
                      className="font-mono"
                      fontSize={10 * markerScale}
                      fill="#9AA3AC"
                    >
                      {corner.number}
                    </text>
                  </g>
                );
              })
            : null}

          {/* Telemetry cursor */}
          {cursor ? (
            <g transform={`translate(${cursor.x},${cursor.y})`}>
              <circle r={11 * markerScale} fill="none" stroke="#D9FF47" strokeWidth={1.4 * markerScale} opacity={0.55} />
              <circle r={4.5 * markerScale} fill="#D9FF47" filter="url(#ri-glow)" />
            </g>
          ) : null}

          {/* Driver markers */}
          {cars.map(({ driver, point, labelled }) => {
            const radius = (driver.isPrimary ? 7 : 5) * markerScale;
            return (
              <g
                key={driver.id}
                // No transition: it would cut across the infield in a straight line.
                transform={`translate(${point.x},${point.y})`}
              >
                {driver.isPrimary ? (
                  <circle
                    r={radius + 7 * markerScale}
                    fill="none"
                    stroke={driver.colour}
                    strokeWidth={1.2 * markerScale}
                    opacity={0.4}
                  />
                ) : null}
                <circle
                  r={radius}
                  fill={driver.inPit ? "#0C0E10" : driver.colour}
                  stroke={driver.inPit ? driver.colour : "#08090A"}
                  strokeWidth={1.8 * markerScale}
                  filter={driver.isPrimary ? "url(#ri-glow)" : undefined}
                />
                {labelled ? (
                  <text
                    x={radius + (driver.isPrimary ? 11 : 5) * markerScale}
                    y={4 * markerScale}
                    className="font-display"
                    fontSize={11 * markerScale}
                    fill={driver.colour}
                    letterSpacing="1"
                  >
                    {driver.code}
                  </text>
                ) : null}
              </g>
            );
          })}
        </g>
      </svg>

      {/* Zoom controls */}
      {interactive && !compact ? (
        <div className="absolute bottom-2.5 right-2.5 flex flex-col border border-rule bg-panel/90 backdrop-blur-sm">
          {[
            { label: "+", action: () => setTransform((p) => ({ ...p, k: Math.min(9, p.k * 1.3) })) },
            { label: "−", action: () => setTransform((p) => ({ ...p, k: Math.max(0.6, p.k / 1.3) })) },
            { label: "⌂", action: reset },
          ].map((control) => (
            <button
              key={control.label}
              onClick={control.action}
              className="h-6 w-6 border-b border-rule text-xs text-ink-faint transition-colors last:border-b-0 hover:bg-raised hover:text-signal"
              aria-label={
                control.label === "+" ? "Zoom in" : control.label === "−" ? "Zoom out" : "Reset view"
              }
            >
              {control.label}
            </button>
          ))}
        </div>
      ) : null}

      {/* Zoom readout */}
      {interactive && !compact && transform.k !== 1 ? (
        <div className="absolute bottom-2.5 left-2.5 border border-rule bg-panel/90 px-1.5 py-0.5 font-mono text-micro text-ink-faint backdrop-blur-sm">
          {transform.k.toFixed(1)}×
        </div>
      ) : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Legend                                                                      */
/* -------------------------------------------------------------------------- */

export function MapLegend({
  mode,
  circuit,
  className,
}: {
  mode: MapMode;
  circuit: CircuitDetail;
  className?: string;
}) {
  const ramp = (stops: string[], from: string, to: string) => (
    <div className="flex items-center gap-2">
      <span className="font-mono text-micro text-ink-ghost">{from}</span>
      <div className="flex h-1.5 flex-1 overflow-hidden">
        {stops.map((colour, index) => (
          <span key={index} className="flex-1" style={{ backgroundColor: colour }} />
        ))}
      </div>
      <span className="font-mono text-micro text-ink-ghost">{to}</span>
    </div>
  );

  const speeds = [0, 0.25, 0.5, 0.75, 1].map((t) =>
    speedColour(circuit.min_speed_kph + t * (circuit.top_speed_kph - circuit.min_speed_kph), circuit.min_speed_kph, circuit.top_speed_kph),
  );

  return (
    <div className={cn("px-3 py-2", className)}>
      {mode === "SPEED"
        ? ramp(speeds, `${Math.round(circuit.min_speed_kph)}`, `${Math.round(circuit.top_speed_kph)} kph`)
        : null}
      {mode === "THROTTLE"
        ? ramp(["#1E2D37", "#2B6B3E", "#38A048", "#46D855"], "0", "100%")
        : null}
      {mode === "BRAKING" ? ramp(["#20262C", "#7A2020", "#B32828", "#FF3B3B"], "0", "100%") : null}
      {mode === "TYRE_LOAD" ? ramp(["#23283C", "#8A5A2E", "#D48A2A", "#FF9E1E"], "0", "5.0 g") : null}
      {mode === "ELEVATION" ? ramp(["#28466E", "#5A7FA8", "#8CA8C8", "#DCE8F0"], "low", "high") : null}
      {mode === "DELTA" ? (
        <div className="flex items-center gap-2">
          <span className="font-mono text-micro text-info">A gains</span>
          <div className="flex h-1.5 flex-1">
            {[-3, -1.5, 0, 1.5, 3].map((rate) => (
              <span key={rate} className="flex-1" style={{ backgroundColor: deltaColour(rate) }} />
            ))}
          </div>
          <span className="font-mono text-micro" style={{ color: deltaColour(3) }}>
            A loses
          </span>
        </div>
      ) : null}
      {mode === "SECTOR" ? (
        <div className="flex items-center gap-4">
          {["Sector 1", "Sector 2", "Sector 3"].map((name, index) => (
            <span key={name} className="flex items-center gap-1.5">
              <span
                className="h-1.5 w-4"
                style={{ backgroundColor: ["#B36BFF", "#3DD68C", "#FFD23F"][index] }}
              />
              <span className="label-micro">{name}</span>
            </span>
          ))}
        </div>
      ) : null}
      {mode === "RACING_LINE" ? (
        <div className="flex items-center gap-4">
          <span className="flex items-center gap-1.5">
            <span className="h-px w-5 border-t border-dashed border-signal" />
            <span className="label-micro">Modelled line</span>
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-1.5 w-4 bg-[#3A444E]" />
            <span className="label-micro">Track surface</span>
          </span>
        </div>
      ) : null}
    </div>
  );
}
