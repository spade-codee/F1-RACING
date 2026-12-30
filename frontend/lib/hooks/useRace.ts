"use client";

/**
 * Race simulation hook plus the lap-indexed views the dashboard and replay
 * both need.
 *
 * A simulated race is the shared substrate for the dashboard, the race view
 * and the replay. Rather than each of those re-running a simulation, they run
 * one and index into it. `useRaceState` turns the flat lap-record list into a
 * per-lap lookup once, so scrubbing the lap slider is a map read rather than a
 * scan of ten thousand records.
 */

import * as React from "react";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks/useApi";
import { createLapDistanceLookup } from "@/lib/trackReplay";
import type { Conditions, LapRecord, RaceResult, TrackPoint } from "@/lib/types";

export function useRaceSimulation({
  circuitId,
  seed,
  conditions,
  enabled = true,
}: {
  circuitId: string;
  seed: number;
  conditions?: Partial<Conditions>;
  enabled?: boolean;
}) {
  return useAsync<RaceResult>(
    () =>
      api.simulateRace({
        circuit_id: circuitId,
        seed,
        conditions,
      }),
    [circuitId, seed, JSON.stringify(conditions ?? {})],
    { enabled },
  );
}

export interface LapState {
  lap: number;
  records: LapRecord[];
  byDriver: Map<string, LapRecord>;
  underSafetyCar: boolean;
  leaderId: string | null;
}

/**
 * Index a race by lap.
 *
 * Built once per race with `useMemo`. The alternative -- filtering the flat
 * record list on every slider tick -- is O(laps x drivers) per frame and makes
 * scrubbing visibly laggy on a long race.
 */
export function useLapIndex(race: RaceResult | null): Map<number, LapState> {
  return React.useMemo(() => {
    const index = new Map<number, LapState>();
    if (!race) return index;

    for (const record of race.lap_records) {
      let state = index.get(record.lap);
      if (!state) {
        state = {
          lap: record.lap,
          records: [],
          byDriver: new Map(),
          underSafetyCar: false,
          leaderId: null,
        };
        index.set(record.lap, state);
      }
      state.records.push(record);
      state.byDriver.set(record.driver_id, record);
      if (record.under_safety_car) state.underSafetyCar = true;
      if (record.position === 1) state.leaderId = record.driver_id;
    }

    for (const state of index.values()) {
      state.records.sort((a, b) => a.position - b.position);
    }
    return index;
  }, [race]);
}

/**
 * Estimate where each car is on the track at a fractional point in a lap.
 *
 * The simulation is lap-discretised: it knows a car's elapsed time at the end
 * of each lap, not its position within one. For the map, position is
 * reconstructed by spreading the field over the lap according to their gap to
 * the leader. When a reference speed trace is supplied, time is integrated
 * along that trace so the display slows in corners. Other views retain
 * proportional interpolation.
 *
 * This is presentation only, and it is honest about what it is: the gaps are
 * simulation output, the within-lap interpolation is a display convenience.
 */
export function useTrackPositions(
  state: LapState | undefined,
  lapFraction: number,
  lapLengthM: number,
  referenceLapTimeS: number,
  track?: TrackPoint[],
): Map<string, number> {
  const distanceAtFraction = React.useMemo(() => createLapDistanceLookup(track ?? [], lapLengthM), [track, lapLengthM]);
  return React.useMemo(() => {
    const positions = new Map<string, number>();
    if (!state) return positions;

    for (const record of state.records) {
      // Reconstruct movement from the solved reference speed curve when available.
      // Race gaps remain lap-level estimates, not measured within-lap positions.
      const fractionBehind = record.gap_to_leader_s / Math.max(1, referenceLapTimeS);
      const distance = distanceAtFraction(lapFraction - fractionBehind);
      positions.set(record.driver_id, distance);
    }
    return positions;
  }, [state, lapFraction, distanceAtFraction, referenceLapTimeS]);
}

/** Per-driver lap-time series, for the pace chart. */
export function useLapTimeSeries(
  race: RaceResult | null,
  driverIds: string[],
): Map<string, { laps: number[]; times: number[] }> {
  return React.useMemo(() => {
    const series = new Map<string, { laps: number[]; times: number[] }>();
    if (!race) return series;

    for (const id of driverIds) series.set(id, { laps: [], times: [] });

    for (const record of race.lap_records) {
      const entry = series.get(record.driver_id);
      // Pit laps and safety car laps are excluded: leaving them in makes the
      // pace chart unreadable, because a 40-second pit lap compresses every
      // real lap time into a flat line.
      if (!entry || record.in_pit || record.under_safety_car || record.lap_time_s <= 0) {
        continue;
      }
      entry.laps.push(record.lap);
      entry.times.push(record.lap_time_s);
    }
    return series;
  }, [race, driverIds]);
}
