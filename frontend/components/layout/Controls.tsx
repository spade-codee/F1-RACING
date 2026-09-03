"use client";

/**
 * Shared selection controls.
 *
 * Circuit and driver pickers appear on most pages and always write to the
 * session store, so a selection made anywhere follows the user everywhere.
 */

import * as React from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { useSession } from "@/store/session";
import { Select } from "@/components/ui/primitives";
import type { CircuitSummary, DriverSummary } from "@/lib/types";

export function useCircuits() {
  return useAsync<CircuitSummary[]>(() => api.circuits(), [], {
    cacheKey: "circuits",
  });
}

export function useDrivers() {
  return useAsync<DriverSummary[]>(() => api.drivers(), [], {
    cacheKey: "drivers",
  });
}

export function CircuitPicker({ className }: { className?: string }) {
  const { circuitId, setCircuit } = useSession();
  const { data } = useCircuits();

  return (
    <Select
      label="Circuit"
      value={circuitId}
      onChange={setCircuit}
      className={cn("w-[168px]", className)}
      options={(data ?? []).map((circuit) => ({
        value: circuit.id,
        label: circuit.short_name,
      }))}
    />
  );
}

export function DriverPicker({
  slot,
  label,
  className,
}: {
  slot: "A" | "B";
  label?: string;
  className?: string;
}) {
  const { driverA, driverB, setDriverA, setDriverB } = useSession();
  const { data } = useDrivers();
  const value = slot === "A" ? driverA : driverB;
  const setter = slot === "A" ? setDriverA : setDriverB;

  return (
    <Select
      label={label ?? `Driver ${slot}`}
      value={value}
      onChange={setter}
      className={cn("w-[164px]", className)}
      options={(data ?? []).map((driver) => ({
        value: driver.id,
        label: `${driver.code} · ${driver.last_name}`,
      }))}
    />
  );
}

/** Swatch + code, used wherever a driver is referenced inline. */
export function DriverChip({
  driver,
  className,
  showTeam,
}: {
  driver: DriverSummary | undefined;
  className?: string;
  showTeam?: boolean;
}) {
  if (!driver) return <span className={cn("text-ink-ghost", className)}>—</span>;
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-1.5", className)}>
      <span
        className="h-3 w-0.5 shrink-0"
        style={{ backgroundColor: driver.colour }}
        aria-hidden
      />
      <span className="font-display text-tiny uppercase tracking-[0.1em] text-ink">
        {driver.code}
      </span>
      {showTeam ? (
        <span className="truncate text-micro text-ink-ghost">{driver.team_name}</span>
      ) : null}
    </span>
  );
}
