"use client";

/**
 * Small multi-series line chart with a shared readout.
 *
 * Hovering, or moving with the arrow keys, picks an x value; the caller decides
 * what to show for it through `readout`. Points with a null y leave a gap.
 */

import * as React from "react";
import { ticks, useSize } from "@/components/charts/Charts";

export interface LineSeries {
  id: string;
  label: string;
  colour: string;
  points: Array<{ x: number; y: number | null }>;
  dashed?: boolean;
  faint?: boolean;
}

export function LineChart({
  series,
  xLabel,
  yLabel,
  ariaLabel,
  height = 220,
  yFormat = (value) => String(value),
  readout,
  markers = [],
}: {
  series: LineSeries[];
  xLabel: string;
  yLabel: string;
  ariaLabel: string;
  height?: number;
  yFormat?: (value: number) => string;
  readout?: (x: number) => React.ReactNode;
  markers?: Array<{ x: number; label: string }>;
}) {
  const { ref, width } = useSize<HTMLDivElement>();
  const [active, setActive] = React.useState<number | null>(null);

  const { xs, minX, maxX, minY, maxY } = React.useMemo(() => {
    const all = series.flatMap((s) => s.points);
    const ys = all.flatMap((p) => (p.y == null ? [] : [p.y]));
    const unique = Array.from(new Set(all.map((p) => p.x))).sort((a, b) => a - b);
    const low = Math.min(...ys);
    const high = Math.max(...ys);
    const margin = (high - low || 1) * 0.06;
    return {
      xs: unique,
      minX: unique[0] ?? 0,
      maxX: unique[unique.length - 1] ?? 1,
      minY: low >= 0 ? Math.max(0, low - margin) : low - margin,
      maxY: high + margin,
    };
  }, [series]);

  const left = 46;
  const right = 10;
  const top = 10;
  const bottom = 30;
  const sx = (x: number) =>
    left + ((x - minX) / Math.max(1e-9, maxX - minX)) * Math.max(1, width - left - right);
  const sy = (y: number) =>
    top + (1 - (y - minY) / Math.max(1e-9, maxY - minY)) * (height - top - bottom);

  const pathOf = (points: LineSeries["points"]) => {
    let pen = "M";
    return points
      .map((p) => {
        if (p.y == null) {
          pen = "M";
          return "";
        }
        const command = `${pen}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`;
        pen = "L";
        return command;
      })
      .join("");
  };

  const step = (by: number) =>
    setActive((current) => {
      const index = current == null ? (by > 0 ? -1 : xs.length) : xs.indexOf(current);
      return xs[Math.max(0, Math.min(xs.length - 1, index + by))] ?? null;
    });

  return (
    <div>
      <div ref={ref} style={{ height }} className="w-full">
        {width > 0 && xs.length > 0 ? (
          <svg
            width={width}
            height={height}
            role="img"
            aria-label={ariaLabel}
            tabIndex={readout ? 0 : undefined}
            className="outline-none focus-visible:ring-1 focus-visible:ring-signal"
            onPointerMove={(event) => {
              const box = event.currentTarget.getBoundingClientRect();
              const x = event.clientX - box.left;
              setActive(
                xs.reduce((a, b) => (Math.abs(sx(b) - x) < Math.abs(sx(a) - x) ? b : a)),
              );
            }}
            onPointerLeave={() => setActive(null)}
            onKeyDown={(event) => {
              if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
                event.preventDefault();
                step(event.key === "ArrowRight" ? 1 : -1);
              }
            }}
          >
            {ticks(minY, maxY, 4)
              .filter((t) => t >= minY && t <= maxY)
              .map((t) => (
                <g key={t}>
                  <line x1={left} x2={width - right} y1={sy(t)} y2={sy(t)} stroke="#1A1E23" />
                  <text x={left - 6} y={sy(t) + 3} textAnchor="end" fontSize={10} className="font-mono" fill="#9AA3AC">
                    {yFormat(t)}
                  </text>
                </g>
              ))}
            {[minX, Math.round((minX + maxX) / 2), maxX].map((x, i) => (
              <text
                key={i}
                x={sx(x)}
                y={height - 16}
                textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"}
                fontSize={10}
                className="font-mono"
                fill="#9AA3AC"
              >
                {x}
              </text>
            ))}
            <text x={(left + width - right) / 2} y={height - 3} textAnchor="middle" fontSize={10} fill="#9AA3AC">
              {xLabel}
            </text>
            <text x={left} y={top - 1} fontSize={10} fill="#9AA3AC">
              {yLabel}
            </text>
            {markers.map((marker, i) => (
              <g key={i}>
                <line x1={sx(marker.x)} x2={sx(marker.x)} y1={top} y2={height - bottom} stroke="#D9FF47" strokeDasharray="3 3" />
                <text x={sx(marker.x) + 4} y={top + 10} fontSize={10} fill="#D9FF47">
                  {marker.label}
                </text>
              </g>
            ))}
            {active != null ? (
              <line x1={sx(active)} x2={sx(active)} y1={top} y2={height - bottom} stroke="#5E666E" />
            ) : null}
            {series.map((s) => (
              <path
                key={s.id}
                d={pathOf(s.points)}
                fill="none"
                stroke={s.colour}
                strokeWidth={s.faint ? 1.25 : 2}
                opacity={s.faint ? 0.45 : 1}
                strokeDasharray={s.dashed ? "5 4" : undefined}
              />
            ))}
          </svg>
        ) : null}
      </div>
      {readout ? (
        <div className="min-h-[34px] pt-1 text-xs text-ink-dim" aria-live="polite">
          {active != null ? readout(active) : "Move across the chart for details."}
        </div>
      ) : null}
    </div>
  );
}
