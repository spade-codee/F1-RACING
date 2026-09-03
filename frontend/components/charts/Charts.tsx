"use client";

/**
 * Chart primitives.
 *
 * Hand-built SVG rather than a charting library. Three reasons that matter
 * here: the telemetry views need a shared cursor synchronised across five
 * stacked traces and a track map, which fights most libraries' event models;
 * the visual language is deliberately unlike a general-purpose chart library's
 * defaults; and a distance-domain trace with 700+ points per channel renders
 * faster as a single memoised path than as a component tree.
 *
 * Everything shares one coordinate helper so axes, cursors and traces stay in
 * lockstep.
 */

import * as React from "react";
import { cn } from "@/lib/format";

/* -------------------------------------------------------------------------- */
/* Scale helper                                                                */
/* -------------------------------------------------------------------------- */

export interface Plot {
  width: number;
  height: number;
  padLeft: number;
  padRight: number;
  padTop: number;
  padBottom: number;
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
  sx: (value: number) => number;
  sy: (value: number) => number;
  ix: (px: number) => number;
  innerWidth: number;
  innerHeight: number;
}

export function makePlot({
  width,
  height,
  xMin,
  xMax,
  yMin,
  yMax,
  padLeft = 34,
  padRight = 6,
  padTop = 8,
  padBottom = 14,
}: {
  width: number;
  height: number;
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
  padLeft?: number;
  padRight?: number;
  padTop?: number;
  padBottom?: number;
}): Plot {
  const innerWidth = Math.max(1, width - padLeft - padRight);
  const innerHeight = Math.max(1, height - padTop - padBottom);
  const xSpan = xMax - xMin || 1;
  const ySpan = yMax - yMin || 1;
  return {
    width,
    height,
    padLeft,
    padRight,
    padTop,
    padBottom,
    xMin,
    xMax,
    yMin,
    yMax,
    innerWidth,
    innerHeight,
    sx: (value) => padLeft + ((value - xMin) / xSpan) * innerWidth,
    sy: (value) => padTop + innerHeight - ((value - yMin) / ySpan) * innerHeight,
    ix: (px) => xMin + ((px - padLeft) / innerWidth) * xSpan,
  };
}

export function buildPath(
  xs: number[],
  ys: number[],
  plot: Plot,
  { step = false }: { step?: boolean } = {},
): string {
  if (xs.length === 0) return "";
  let path = "";
  for (let i = 0; i < xs.length; i++) {
    const x = plot.sx(xs[i]);
    const y = plot.sy(ys[i]);
    if (i === 0) {
      path += `M${x.toFixed(1)},${y.toFixed(1)}`;
    } else if (step) {
      path += `H${x.toFixed(1)}V${y.toFixed(1)}`;
    } else {
      path += `L${x.toFixed(1)},${y.toFixed(1)}`;
    }
  }
  return path;
}

/** Nice round tick values for an axis, avoiding 3.33333-style labels. */
export function ticks(min: number, max: number, count = 4): number[] {
  const span = max - min;
  if (span <= 0) return [min];
  const rawStep = span / count;
  const magnitude = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const normalised = rawStep / magnitude;
  const step =
    (normalised >= 5 ? 5 : normalised >= 2 ? 2 : normalised >= 1 ? 1 : 0.5) * magnitude;
  const first = Math.ceil(min / step) * step;
  const out: number[] = [];
  for (let value = first; value <= max + 1e-9; value += step) {
    out.push(Number(value.toFixed(6)));
  }
  return out;
}

/* -------------------------------------------------------------------------- */
/* Responsive wrapper                                                          */
/* -------------------------------------------------------------------------- */

export function useSize<T extends HTMLElement>() {
  const ref = React.useRef<T>(null);
  const [size, setSize] = React.useState({ width: 0, height: 0 });

  React.useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (rect) setSize({ width: rect.width, height: rect.height });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return { ref, ...size };
}

/* -------------------------------------------------------------------------- */
/* Axes and grid                                                               */
/* -------------------------------------------------------------------------- */

export function Grid({
  plot,
  yTicks,
  xTicks,
  formatY,
  formatX,
  showX = false,
}: {
  plot: Plot;
  yTicks?: number[];
  xTicks?: number[];
  formatY?: (value: number) => string;
  formatX?: (value: number) => string;
  showX?: boolean;
}) {
  const ys = yTicks ?? ticks(plot.yMin, plot.yMax, 3);
  const xs = xTicks ?? ticks(plot.xMin, plot.xMax, 6);

  return (
    <g aria-hidden>
      {ys.map((value) => (
        <g key={`y${value}`}>
          <line
            x1={plot.padLeft}
            x2={plot.width - plot.padRight}
            y1={plot.sy(value)}
            y2={plot.sy(value)}
            stroke="#1A1E23"
            strokeWidth={1}
          />
          <text
            x={plot.padLeft - 5}
            y={plot.sy(value) + 3}
            textAnchor="end"
            fontSize={9}
            className="font-mono"
            fill="#3A4148"
          >
            {formatY ? formatY(value) : value}
          </text>
        </g>
      ))}
      {showX
        ? xs.map((value) => (
            <g key={`x${value}`}>
              <line
                x1={plot.sx(value)}
                x2={plot.sx(value)}
                y1={plot.padTop}
                y2={plot.height - plot.padBottom}
                stroke="#141519"
                strokeWidth={1}
              />
              <text
                x={plot.sx(value)}
                y={plot.height - 3}
                textAnchor="middle"
                fontSize={9}
                className="font-mono"
                fill="#3A4148"
              >
                {formatX ? formatX(value) : value}
              </text>
            </g>
          ))
        : null}
    </g>
  );
}

/* -------------------------------------------------------------------------- */
/* Trace: one telemetry channel against distance                               */
/* -------------------------------------------------------------------------- */

export interface TraceSeries {
  xs: number[];
  ys: number[];
  colour: string;
  label?: string;
  dashed?: boolean;
  fill?: boolean;
  width?: number;
}

export function Trace({
  series,
  height = 96,
  yMin,
  yMax,
  formatY,
  cursorX,
  onCursor,
  label,
  unit,
  zones,
  className,
  step = false,
  showX = false,
  formatX,
}: {
  series: TraceSeries[];
  height?: number;
  yMin?: number;
  yMax?: number;
  formatY?: (value: number) => string;
  cursorX?: number | null;
  onCursor?: (x: number | null) => void;
  label?: string;
  unit?: string;
  /** Shaded distance bands, e.g. DRS zones. */
  zones?: Array<{ from: number; to: number; colour: string; label?: string }>;
  className?: string;
  step?: boolean;
  showX?: boolean;
  formatX?: (value: number) => string;
}) {
  const { ref, width } = useSize<HTMLDivElement>();

  const bounds = React.useMemo(() => {
    let lo = Infinity;
    let hi = -Infinity;
    let xLo = Infinity;
    let xHi = -Infinity;
    for (const s of series) {
      for (const y of s.ys) {
        if (y < lo) lo = y;
        if (y > hi) hi = y;
      }
      if (s.xs.length) {
        xLo = Math.min(xLo, s.xs[0]);
        xHi = Math.max(xHi, s.xs[s.xs.length - 1]);
      }
    }
    if (!Number.isFinite(lo)) {
      lo = 0;
      hi = 1;
      xLo = 0;
      xHi = 1;
    }
    const pad = (hi - lo) * 0.08 || 1;
    return {
      yMin: yMin ?? lo - pad,
      yMax: yMax ?? hi + pad,
      xMin: xLo,
      xMax: xHi,
    };
  }, [series, yMin, yMax]);

  const plot = React.useMemo(
    () =>
      makePlot({
        width: Math.max(width, 1),
        height,
        xMin: bounds.xMin,
        xMax: bounds.xMax,
        yMin: bounds.yMin,
        yMax: bounds.yMax,
        padBottom: showX ? 15 : 6,
      }),
    [width, height, bounds, showX],
  );

  const paths = React.useMemo(
    () => series.map((s) => buildPath(s.xs, s.ys, plot, { step })),
    [series, plot, step],
  );

  // Value at the cursor for each series, shown in the header.
  const readouts = React.useMemo(() => {
    if (cursorX == null) return null;
    return series.map((s) => {
      if (!s.xs.length) return null;
      const span = s.xs[s.xs.length - 1] - s.xs[0];
      const index = Math.round(((cursorX - s.xs[0]) / Math.max(1e-6, span)) * (s.xs.length - 1));
      return s.ys[Math.max(0, Math.min(s.ys.length - 1, index))] ?? null;
    });
  }, [cursorX, series]);

  return (
    <div className={cn("min-w-0", className)}>
      {label ? (
        <div className="mb-0.5 flex items-baseline justify-between gap-2 px-0.5">
          <span className="label-micro">
            {label}
            {unit ? <span className="ml-1 text-ink-ghost">{unit}</span> : null}
          </span>
          {readouts ? (
            <span className="flex gap-2.5">
              {readouts.map((value, index) =>
                value == null ? null : (
                  <span
                    key={index}
                    className="readout text-tiny"
                    style={{ color: series[index].colour }}
                  >
                    {formatY ? formatY(value) : value.toFixed(1)}
                  </span>
                ),
              )}
            </span>
          ) : null}
        </div>
      ) : null}

      <div ref={ref} className="relative w-full" style={{ height }}>
        {width > 0 ? (
          <svg
            width={width}
            height={height}
            className="block"
            onPointerMove={(event) => {
              if (!onCursor) return;
              const rect = event.currentTarget.getBoundingClientRect();
              onCursor(plot.ix(event.clientX - rect.left));
            }}
            onPointerLeave={() => onCursor?.(null)}
          >
            <Grid
              plot={plot}
              formatY={formatY}
              showX={showX}
              formatX={formatX}
            />

            {/* Shaded bands (DRS zones, braking zones, stint boundaries) */}
            {zones?.map((zone, index) => (
              <rect
                key={index}
                x={plot.sx(zone.from)}
                y={plot.padTop}
                width={Math.max(0, plot.sx(zone.to) - plot.sx(zone.from))}
                height={plot.innerHeight}
                fill={zone.colour}
              />
            ))}

            {series.map((s, index) =>
              s.fill ? (
                <path
                  key={`fill${index}`}
                  d={`${paths[index]}L${plot.sx(s.xs[s.xs.length - 1])},${plot.sy(bounds.yMin)}L${plot.sx(s.xs[0])},${plot.sy(bounds.yMin)}Z`}
                  fill={s.colour}
                  opacity={0.12}
                />
              ) : null,
            )}

            {series.map((s, index) => (
              <path
                key={index}
                d={paths[index]}
                fill="none"
                stroke={s.colour}
                strokeWidth={s.width ?? 1.3}
                strokeDasharray={s.dashed ? "3 2.5" : undefined}
                strokeLinejoin="round"
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
            ))}

            {cursorX != null && cursorX >= bounds.xMin && cursorX <= bounds.xMax ? (
              <g>
                <line
                  x1={plot.sx(cursorX)}
                  x2={plot.sx(cursorX)}
                  y1={plot.padTop}
                  y2={plot.height - plot.padBottom}
                  stroke="#D9FF47"
                  strokeWidth={1}
                  opacity={0.8}
                />
                {series.map((s, index) => {
                  const value = readouts?.[index];
                  if (value == null) return null;
                  return (
                    <circle
                      key={index}
                      cx={plot.sx(cursorX)}
                      cy={plot.sy(value)}
                      r={2.4}
                      fill={s.colour}
                      stroke="#08090A"
                      strokeWidth={1}
                    />
                  );
                })}
              </g>
            ) : null}
          </svg>
        ) : null}
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Delta trace: signed area around zero                                        */
/* -------------------------------------------------------------------------- */

export function DeltaChart({
  xs,
  ys,
  height = 86,
  cursorX,
  onCursor,
  labelA,
  labelB,
  className,
}: {
  xs: number[];
  ys: number[];
  height?: number;
  cursorX?: number | null;
  onCursor?: (x: number | null) => void;
  labelA: string;
  labelB: string;
  className?: string;
}) {
  const { ref, width } = useSize<HTMLDivElement>();

  const extent = React.useMemo(() => {
    let max = 0;
    for (const y of ys) max = Math.max(max, Math.abs(y));
    return Math.max(0.05, max * 1.15);
  }, [ys]);

  const plot = React.useMemo(
    () =>
      makePlot({
        width: Math.max(width, 1),
        height,
        xMin: xs[0] ?? 0,
        xMax: xs[xs.length - 1] ?? 1,
        yMin: -extent,
        yMax: extent,
        padBottom: 6,
      }),
    [width, height, xs, extent],
  );

  const path = React.useMemo(() => buildPath(xs, ys, plot), [xs, ys, plot]);
  const zero = plot.sy(0);

  const cursorValue = React.useMemo(() => {
    if (cursorX == null || !xs.length) return null;
    const span = xs[xs.length - 1] - xs[0];
    const index = Math.round(((cursorX - xs[0]) / Math.max(1e-6, span)) * (xs.length - 1));
    return ys[Math.max(0, Math.min(ys.length - 1, index))] ?? null;
  }, [cursorX, xs, ys]);

  return (
    <div className={cn("min-w-0", className)}>
      <div className="mb-0.5 flex items-baseline justify-between gap-2 px-0.5">
        <span className="label-micro">
          Delta <span className="text-ink-ghost">{labelA} vs {labelB}</span>
        </span>
        {cursorValue != null ? (
          <span
            className="readout text-tiny"
            style={{ color: cursorValue < 0 ? "#3DD68C" : "#FF4D4D" }}
          >
            {cursorValue > 0 ? "+" : "−"}
            {Math.abs(cursorValue).toFixed(3)}s
          </span>
        ) : null}
      </div>

      <div ref={ref} className="relative w-full" style={{ height }}>
        {width > 0 ? (
          <svg
            width={width}
            height={height}
            onPointerMove={(event) => {
              if (!onCursor) return;
              const rect = event.currentTarget.getBoundingClientRect();
              onCursor(plot.ix(event.clientX - rect.left));
            }}
            onPointerLeave={() => onCursor?.(null)}
          >
            <defs>
              <linearGradient id="delta-pos" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#FF4D4D" stopOpacity="0.28" />
                <stop offset="100%" stopColor="#FF4D4D" stopOpacity="0" />
              </linearGradient>
              <linearGradient id="delta-neg" x1="0" y1="1" x2="0" y2="0">
                <stop offset="0%" stopColor="#3DD68C" stopOpacity="0.28" />
                <stop offset="100%" stopColor="#3DD68C" stopOpacity="0" />
              </linearGradient>
              <clipPath id="clip-above">
                <rect x={0} y={0} width={width} height={zero} />
              </clipPath>
              <clipPath id="clip-below">
                <rect x={0} y={zero} width={width} height={Math.max(0, height - zero)} />
              </clipPath>
            </defs>

            <Grid plot={plot} formatY={(v) => v.toFixed(2)} />

            {/* Signed fills: red above the axis (losing), green below (gaining) */}
            <path
              d={`${path}L${plot.sx(xs[xs.length - 1] ?? 0)},${zero}L${plot.sx(xs[0] ?? 0)},${zero}Z`}
              fill="url(#delta-pos)"
              clipPath="url(#clip-above)"
            />
            <path
              d={`${path}L${plot.sx(xs[xs.length - 1] ?? 0)},${zero}L${plot.sx(xs[0] ?? 0)},${zero}Z`}
              fill="url(#delta-neg)"
              clipPath="url(#clip-below)"
            />

            <line
              x1={plot.padLeft}
              x2={width - plot.padRight}
              y1={zero}
              y2={zero}
              stroke="#3A4148"
              strokeWidth={1}
            />
            <path d={path} fill="none" stroke="#E9ECEF" strokeWidth={1.4} strokeLinejoin="round" />

            {cursorX != null ? (
              <line
                x1={plot.sx(cursorX)}
                x2={plot.sx(cursorX)}
                y1={plot.padTop}
                y2={height - plot.padBottom}
                stroke="#D9FF47"
                strokeWidth={1}
                opacity={0.8}
              />
            ) : null}
          </svg>
        ) : null}
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Distribution bars: Monte Carlo finishing positions                          */
/* -------------------------------------------------------------------------- */

export function DistributionBars({
  values,
  colour = "#D9FF47",
  height = 74,
  labels,
  highlightIndex,
  className,
  formatValue,
}: {
  values: number[];
  colour?: string;
  height?: number;
  labels?: string[];
  highlightIndex?: number;
  className?: string;
  formatValue?: (value: number) => string;
}) {
  const max = Math.max(...values, 0.0001);
  return (
    <div className={cn("flex items-end gap-px", className)} style={{ height }}>
      {values.map((value, index) => {
        const ratio = value / max;
        const isHighlight = highlightIndex === index;
        return (
          <div
            key={index}
            className="group relative flex-1"
            title={`${labels?.[index] ?? `P${index + 1}`}: ${formatValue ? formatValue(value) : `${(value * 100).toFixed(1)}%`}`}
          >
            <div
              className="w-full transition-all duration-300 ease-instrument"
              style={{
                height: Math.max(1, ratio * (height - 14)),
                backgroundColor: isHighlight ? "#FFFFFF" : colour,
                opacity: isHighlight ? 1 : 0.3 + 0.7 * ratio,
              }}
            />
            <div className="mt-1 text-center font-mono text-[8px] leading-none text-ink-ghost">
              {labels?.[index] ?? index + 1}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Sparkline                                                                   */
/* -------------------------------------------------------------------------- */

export function Sparkline({
  values,
  colour = "#9AA3AC",
  width = 72,
  height = 18,
  className,
}: {
  values: number[];
  colour?: string;
  width?: number;
  height?: number;
  className?: string;
}) {
  const path = React.useMemo(() => {
    if (values.length < 2) return "";
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    return values
      .map((value, index) => {
        const x = (index / (values.length - 1)) * width;
        const y = height - ((value - min) / span) * height;
        return `${index === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join("");
  }, [values, width, height]);

  return (
    <svg width={width} height={height} className={cn("block", className)} aria-hidden>
      <path d={path} fill="none" stroke={colour} strokeWidth={1} strokeLinejoin="round" />
    </svg>
  );
}

/* -------------------------------------------------------------------------- */
/* Elevation profile                                                           */
/* -------------------------------------------------------------------------- */

export function ElevationProfile({
  distances,
  elevations,
  height = 78,
  cursorX,
  onCursor,
  corners,
  className,
}: {
  distances: number[];
  elevations: number[];
  height?: number;
  cursorX?: number | null;
  onCursor?: (x: number | null) => void;
  corners?: Array<{ number: number; distance: number }>;
  className?: string;
}) {
  const { ref, width } = useSize<HTMLDivElement>();

  const plot = React.useMemo(() => {
    const lo = Math.min(...elevations, 0);
    const hi = Math.max(...elevations, 1);
    return makePlot({
      width: Math.max(width, 1),
      height,
      xMin: distances[0] ?? 0,
      xMax: distances[distances.length - 1] ?? 1,
      yMin: lo - (hi - lo) * 0.15,
      yMax: hi + (hi - lo) * 0.15,
      padLeft: 30,
      padBottom: 13,
    });
  }, [width, height, distances, elevations]);

  const path = React.useMemo(
    () => buildPath(distances, elevations, plot),
    [distances, elevations, plot],
  );

  return (
    <div ref={ref} className={cn("w-full", className)} style={{ height }}>
      {width > 0 ? (
        <svg
          width={width}
          height={height}
          onPointerMove={(event) => {
            if (!onCursor) return;
            const rect = event.currentTarget.getBoundingClientRect();
            onCursor(plot.ix(event.clientX - rect.left));
          }}
          onPointerLeave={() => onCursor?.(null)}
        >
          <defs>
            <linearGradient id="elev-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#4DA3FF" stopOpacity="0.26" />
              <stop offset="100%" stopColor="#4DA3FF" stopOpacity="0.01" />
            </linearGradient>
          </defs>

          <Grid
            plot={plot}
            formatY={(v) => `${v.toFixed(0)}m`}
            showX
            formatX={(v) => `${(v / 1000).toFixed(1)}k`}
          />

          <path
            d={`${path}L${plot.sx(distances[distances.length - 1] ?? 0)},${plot.sy(plot.yMin)}L${plot.sx(distances[0] ?? 0)},${plot.sy(plot.yMin)}Z`}
            fill="url(#elev-fill)"
          />
          <path d={path} fill="none" stroke="#4DA3FF" strokeWidth={1.3} />

          {corners?.map((corner) => (
            <line
              key={corner.number}
              x1={plot.sx(corner.distance)}
              x2={plot.sx(corner.distance)}
              y1={plot.padTop}
              y2={height - plot.padBottom}
              stroke="#272E36"
              strokeWidth={1}
            />
          ))}

          {cursorX != null ? (
            <line
              x1={plot.sx(cursorX)}
              x2={plot.sx(cursorX)}
              y1={plot.padTop}
              y2={height - plot.padBottom}
              stroke="#D9FF47"
              strokeWidth={1}
            />
          ) : null}
        </svg>
      ) : null}
    </div>
  );
}
