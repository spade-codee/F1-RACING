/**
 * Formatting and colour utilities.
 *
 * Timing formats are not cosmetic. A lap time reads as `1:26.437`, a gap as
 * `+2.418`, a delta as `-0.112` with an explicit sign, and a sector as
 * `28.421`. Getting these conventions right is most of what makes a timing
 * screen legible, and getting them wrong makes it feel fake immediately.
 */

import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// tailwind-merge only knows the default font sizes. Without this it takes
// `text-micro`, `text-tiny` and `text-md` for colours, and drops them whenever
// a real colour such as `text-ink` follows.
const twMerge = extendTailwindMerge({
  extend: { classGroups: { "font-size": [{ text: ["micro", "tiny", "md"] }] } },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** `86.437` -> `1:26.437`. Minutes are omitted below 60 s. */
export function lapTime(seconds: number | null | undefined, decimals = 3): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  const sign = seconds < 0 ? "-" : "";
  const abs = Math.abs(seconds);
  const minutes = Math.floor(abs / 60);
  const rest = abs - minutes * 60;
  if (minutes === 0) return `${sign}${rest.toFixed(decimals)}`;
  return `${sign}${minutes}:${rest.toFixed(decimals).padStart(decimals + 3, "0")}`;
}

/** Race durations: `4893.9` -> `1:21:33.9`. */
export function raceTime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds - hours * 3600) / 60);
  const rest = seconds - hours * 3600 - minutes * 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${rest.toFixed(1).padStart(4, "0")}`;
  }
  return `${minutes}:${rest.toFixed(1).padStart(4, "0")}`;
}

/** Always-signed delta, for comparisons: `+0.171` / `-0.112`. */
export function delta(seconds: number | null | undefined, decimals = 3): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  const sign = seconds > 0 ? "+" : seconds < 0 ? "−" : "";
  return `${sign}${Math.abs(seconds).toFixed(decimals)}`;
}

/** Gap to a car ahead, which is always positive and always prefixed. */
export function gap(seconds: number | null | undefined, decimals = 3): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  if (seconds === 0) return "LEADER";
  return `+${seconds.toFixed(decimals)}`;
}

export function pct(value: number | null | undefined, decimals = 1): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(decimals)}%`;
}

export function num(
  value: number | null | undefined,
  decimals = 1,
  suffix = "",
): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${value.toFixed(decimals)}${suffix}`;
}

export function integer(value: number | null | undefined, suffix = ""): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${Math.round(value).toLocaleString()}${suffix}`;
}

/** `5891` -> `5.891 km` */
export function distanceKm(metres: number | null | undefined): string {
  if (metres == null || !Number.isFinite(metres)) return "—";
  return `${(metres / 1000).toFixed(3)} km`;
}

export function ordinal(position: number): string {
  const suffixes = ["th", "st", "nd", "rd"];
  const value = position % 100;
  return position + (suffixes[(value - 20) % 10] ?? suffixes[value] ?? suffixes[0]);
}

/* -------------------------------------------------------------------------- */
/* Colour                                                                      */
/* -------------------------------------------------------------------------- */

export const COMPOUND_COLOURS: Record<string, string> = {
  SOFT: "#FF3B3B",
  MEDIUM: "#FFD23F",
  HARD: "#EAEAEA",
  INTERMEDIATE: "#3DD68C",
  WET: "#3B8CFF",
};

export const COMPOUND_LABELS: Record<string, string> = {
  SOFT: "S",
  MEDIUM: "M",
  HARD: "H",
  INTERMEDIATE: "I",
  WET: "W",
};

export function compoundColour(compound: string): string {
  return COMPOUND_COLOURS[compound?.toUpperCase()] ?? "#9AA3AC";
}

export const SECTOR_COLOURS = ["#B36BFF", "#3DD68C", "#FFD23F"];

/** Condition state -> semantic colour, used by the tyre readouts. */
export function conditionColour(condition: string): string {
  switch (condition?.toUpperCase()) {
    case "NEW":
    case "OPTIMAL":
      return "#3DD68C";
    case "WORKING":
      return "#D9FF47";
    case "DEGRADED":
      return "#FFB020";
    case "CRITICAL":
      return "#FF4D4D";
    default:
      return "#9AA3AC";
  }
}

/**
 * Speed -> colour ramp for the circuit map.
 *
 * A three-stop ramp from deep blue (slow) through chartreuse to white-hot
 * (fast). Perceptually it reads as a heat scale without using the red-green
 * pairing that colour-blind viewers cannot separate.
 */
export function speedColour(speedKph: number, min: number, max: number): string {
  const t = Math.max(0, Math.min(1, (speedKph - min) / Math.max(1, max - min)));
  const stops: Array<[number, [number, number, number]]> = [
    [0.0, [40, 62, 120]],
    [0.45, [58, 150, 160]],
    [0.75, [190, 226, 74]],
    [1.0, [255, 255, 240]],
  ];
  for (let i = 0; i < stops.length - 1; i++) {
    const [t0, c0] = stops[i];
    const [t1, c1] = stops[i + 1];
    if (t >= t0 && t <= t1) {
      const f = (t - t0) / (t1 - t0);
      const rgb = c0.map((c, j) => Math.round(c + (c1[j] - c) * f));
      return `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`;
    }
  }
  return "rgb(255,255,240)";
}

/** Diverging ramp for the delta view: cyan = A gaining, magenta = A losing. */
export function deltaColour(rate: number, scale = 3): string {
  const t = Math.max(-1, Math.min(1, rate / scale));
  if (t < 0) {
    const f = -t;
    return `rgb(${Math.round(60 + 0 * f)},${Math.round(150 + 60 * f)},${Math.round(180 + 60 * f)})`;
  }
  return `rgb(${Math.round(160 + 95 * t)},${Math.round(90 - 40 * t)},${Math.round(150 - 20 * t)})`;
}

/** Throttle/brake ramp: dark -> saturated for a single-channel overlay. */
export function channelColour(value01: number, hue: "green" | "red"): string {
  const t = Math.max(0, Math.min(1, value01));
  if (hue === "green") {
    return `rgb(${Math.round(20 + 40 * t)},${Math.round(40 + 174 * t)},${Math.round(30 + 60 * t)})`;
  }
  return `rgb(${Math.round(50 + 205 * t)},${Math.round(30 + 30 * t)},${Math.round(30 + 30 * t)})`;
}

/** Add an alpha channel to a hex colour without pulling in a colour library. */
export function withAlpha(hex: string, alpha: number): string {
  const clean = hex.replace("#", "");
  const full =
    clean.length === 3
      ? clean
          .split("")
          .map((c) => c + c)
          .join("")
      : clean;
  const r = parseInt(full.slice(0, 2), 16);
  const g = parseInt(full.slice(2, 4), 16);
  const b = parseInt(full.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${alpha})`;
}
