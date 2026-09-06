import type { TrackPoint } from "./types";

export const wrap = (value: number, length: number) => ((value % length) + length) % length;

/** Periodic interpolation, including the last sample to the start/finish line. */
export function sampleTrack(track: TrackPoint[], length: number, distance: number): TrackPoint {
  const d = wrap(distance, length);
  let lo = 0;
  let hi = track.length - 1;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (track[mid].d <= d) lo = mid;
    else hi = mid - 1;
  }
  const a = track[lo];
  const b = track[(lo + 1) % track.length];
  const end = lo === track.length - 1 ? length : b.d;
  const t = Math.max(0, Math.min(1, (d - a.d) / Math.max(1e-6, end - a.d)));
  const lerp = (x: number, y: number) => x + (y - x) * t;
  return { ...a, d, x: lerp(a.x, b.x), y: lerp(a.y, b.y),
    elevation: lerp(a.elevation, b.elevation), speed: lerp(a.speed, b.speed),
    throttle: lerp(a.throttle, b.throttle), brake: lerp(a.brake, b.brake),
    lateral_g: lerp(a.lateral_g, b.lateral_g) };
}

/** Integrate the reference speed trace; normalize to the simulated lap clock. */
export function createLapDistanceLookup(track: TrackPoint[], length: number) {
  if (track.length < 2) return (fraction: number) => wrap(fraction, 1) * length;
  const times = [0];
  for (let i = 0; i < track.length; i++) {
    const a = track[i];
    const b = track[(i + 1) % track.length];
    const ds = (i === track.length - 1 ? length : b.d) - a.d;
    times.push(times[i] + ds * 3.6 * 0.5 * (1 / Math.max(1, a.speed) + 1 / Math.max(1, b.speed)));
  }
  return (fraction: number) => {
    const t = wrap(fraction, 1) * times[times.length - 1];
    let lo = 0;
    let hi = times.length - 2;
    while (lo < hi) {
      const mid = Math.ceil((lo + hi) / 2);
      if (times[mid] <= t) lo = mid;
      else hi = mid - 1;
    }
    const start = track[lo].d;
    const end = lo === track.length - 1 ? length : track[lo + 1].d;
    return start + (end - start) * (t - times[lo]) / Math.max(1e-6, times[lo + 1] - times[lo]);
  };
}

/** A single bounded clock avoids state updates inside other state updaters. */
export function advanceReplay(progress: number, elapsed: number, rate: number, laps: number) {
  return Math.min(laps, Math.max(0, progress + Math.min(0.1, Math.max(0, elapsed)) * rate / 3));
}
