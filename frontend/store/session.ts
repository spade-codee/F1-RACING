"use client";

/**
 * Cross-view session state.
 *
 * The selections a user makes -- circuit, the two drivers being compared, track
 * conditions -- are shared context, not page state. Choosing Suzuka and two
 * drivers on the telemetry page and then navigating to strategy should carry
 * that selection over; anything else makes the platform feel like a set of
 * unrelated tools rather than one workspace.
 *
 * Deliberately kept to *selections* only. Fetched data lives in the hooks that
 * fetch it, so there is exactly one source of truth for anything the server
 * owns.
 */

import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Conditions } from "@/lib/types";

interface SessionState {
  circuitId: string;
  driverA: string;
  driverB: string;
  conditions: Conditions;
  seed: number;

  setCircuit: (id: string) => void;
  setDriverA: (id: string) => void;
  setDriverB: (id: string) => void;
  swapDrivers: () => void;
  setConditions: (patch: Partial<Conditions>) => void;
  setSeed: (seed: number) => void;
  reset: () => void;
}

const DEFAULT_CONDITIONS: Conditions = {
  track_temp_c: 38,
  air_temp_c: 24,
  rain_probability: 0,
  humidity_pct: 55,
  wind_kph: 8,
  is_wet: false,
};

const DEFAULTS = {
  circuitId: "silverstone",
  driverA: "l-vance",
  driverB: "r-santos",
  conditions: DEFAULT_CONDITIONS,
  seed: 42,
};

export const useSession = create<SessionState>()(
  persist(
    (set) => ({
      ...DEFAULTS,

      setCircuit: (circuitId) => set({ circuitId }),
      setDriverA: (driverA) =>
        set((state) => ({
          driverA,
          // Never allow the two comparison slots to hold the same driver.
          driverB: state.driverB === driverA ? state.driverA : state.driverB,
        })),
      setDriverB: (driverB) =>
        set((state) => ({
          driverB,
          driverA: state.driverA === driverB ? state.driverB : state.driverA,
        })),
      swapDrivers: () =>
        set((state) => ({ driverA: state.driverB, driverB: state.driverA })),
      setConditions: (patch) =>
        set((state) => ({ conditions: { ...state.conditions, ...patch } })),
      setSeed: (seed) => set({ seed }),
      reset: () => set(DEFAULTS),
    }),
    {
      name: "race-intelligence-session",
      // Only persist selections. Anything derived is recomputed on load, so a
      // stale cache can never desynchronise from the models.
      partialize: (state) => ({
        circuitId: state.circuitId,
        driverA: state.driverA,
        driverB: state.driverB,
        conditions: state.conditions,
        seed: state.seed,
      }),
    },
  ),
);
