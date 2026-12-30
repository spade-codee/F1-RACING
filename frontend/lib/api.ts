/**
 * Typed API client.
 *
 * One `request` function does the fetching, error normalisation and typing.
 * Everything else is a thin, named wrapper so a call site reads as the thing
 * it is asking for rather than a URL.
 *
 * Errors are normalised into `RaceIntelligenceError`, which always carries the
 * backend's structured {code, message, resource, hint}. The UI's single error
 * component renders that shape, so no view has to interpret a raw HTTP status.
 */

import type {
  CircuitDetail,
  CircuitSummary,
  Conditions,
  DriverAnalytics,
  DriverDetail,
  DriverSummary,
  ElevationPoint,
  EngineerAnswer,
  EngineerStatus,
  HealthResponse,
  JobProgress,
  ModelInfo,
  MonteCarloResult,
  PitWallDebrief,
  PitWallRace,
  PlannedStop,
  ProviderInfo,
  RaceResult,
  SeasonResult,
  Strategy,
  StrategyAnalysis,
  Team,
  TelemetryComparison,
  TelemetryLap,
  TyreProjection,
  ValidationReport,
  WhatIfResponse,
} from "./types";

const BASE = "/api";

export class RaceIntelligenceError extends Error {
  code: string;
  resource?: string | null;
  hint?: string | null;
  status: number;

  constructor(
    message: string,
    code: string,
    status: number,
    resource?: string | null,
    hint?: string | null,
  ) {
    super(message);
    this.name = "RaceIntelligenceError";
    this.code = code;
    this.status = status;
    this.resource = resource;
    this.hint = hint;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch (cause) {
    // A network-level failure is almost always "the backend is not running",
    // which deserves a far more useful message than "Failed to fetch".
    throw new RaceIntelligenceError(
      "Cannot reach the Race Intelligence API.",
      "API_UNREACHABLE",
      0,
      path,
      "Start the backend with: uvicorn app.main:app --port 8000",
    );
  }

  if (!response.ok) {
    let detail: any = null;
    try {
      const body = await response.json();
      detail = body?.detail ?? body;
    } catch {
      /* body was not JSON; fall through to the status-based message */
    }
    if (detail && typeof detail === "object") {
      throw new RaceIntelligenceError(
        detail.message ?? `Request failed (${response.status})`,
        detail.code ?? "REQUEST_FAILED",
        response.status,
        detail.resource ?? path,
        detail.hint,
      );
    }
    throw new RaceIntelligenceError(
      typeof detail === "string" ? detail : `Request failed (${response.status})`,
      "REQUEST_FAILED",
      response.status,
      path,
    );
  }

  return (await response.json()) as T;
}

function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: "POST", body: JSON.stringify(body) });
}

export interface PitWallBody {
  circuit_id: string;
  driver_id: string;
  race_laps: number | null;
  grid_position: number;
  starting_compound: string;
  stops: PlannedStop[];
  seed: number;
}

/* -------------------------------------------------------------------------- */

export const api = {
  health: () => request<HealthResponse>("/health"),
  providers: () =>
    request<{ active: string; providers: ProviderInfo[] }>("/providers"),
  modelInfo: () => request<ModelInfo>("/model-info"),

  circuits: () => request<CircuitSummary[]>("/circuits"),
  circuit: (id: string, stride = 2) =>
    request<CircuitDetail>(`/circuits/${id}?stride=${stride}`),
  circuitValidation: () => request<ValidationReport>("/circuits/validation"),
  circuitElevation: (id: string, stride = 4) =>
    request<ElevationPoint[]>(`/circuits/${id}/elevation?stride=${stride}`),

  drivers: () => request<DriverSummary[]>("/drivers"),
  teams: () => request<Team[]>("/drivers/teams"),
  driver: (id: string) => request<DriverDetail>(`/drivers/${id}`),
  driverAnalytics: (id: string, circuitId?: string) =>
    request<DriverAnalytics>(
      `/drivers/${id}/analytics${circuitId ? `?circuit_id=${circuitId}` : ""}`,
    ),

  telemetry: (
    circuitId: string,
    driverId: string,
    lap: number,
    options: { compound?: string; tyreAge?: number; fuelKg?: number } = {},
  ) => {
    const params = new URLSearchParams({
      compound: options.compound ?? "SOFT",
      tyre_age: String(options.tyreAge ?? 0),
      fuel_kg: String(options.fuelKg ?? 20),
    });
    return request<TelemetryLap>(
      `/telemetry/${circuitId}/${driverId}/${lap}?${params}`,
    );
  },

  telemetryCompare: (
    circuitId: string,
    driverA: string,
    driverB: string,
    options: {
      lap?: number;
      compoundA?: string;
      compoundB?: string;
      tyreAgeA?: number;
      tyreAgeB?: number;
      fuelKg?: number;
    } = {},
  ) => {
    const params = new URLSearchParams({
      driver_a: driverA,
      driver_b: driverB,
      lap: String(options.lap ?? 1),
      compound_a: options.compoundA ?? "SOFT",
      compound_b: options.compoundB ?? "SOFT",
      tyre_age_a: String(options.tyreAgeA ?? 0),
      tyre_age_b: String(options.tyreAgeB ?? 0),
      fuel_kg: String(options.fuelKg ?? 20),
    });
    return request<TelemetryComparison>(
      `/telemetry/${circuitId}/compare?${params}`,
    );
  },

  simulateRace: (body: {
    circuit_id: string;
    race_laps?: number | null;
    entries?: unknown[];
    conditions?: Partial<Conditions>;
    seed?: number;
    safety_car_probability?: number | null;
    pit_loss_s?: number | null;
    enable_safety_car?: boolean;
    enable_reliability?: boolean;
  }) => post<RaceResult>("/simulations/race", body),

  startMonteCarlo: (body: {
    circuit_id: string;
    race_laps?: number | null;
    entries?: unknown[];
    conditions?: Partial<Conditions>;
    n_simulations: number;
    seed?: number;
    safety_car_probability?: number | null;
    pit_loss_s?: number | null;
    stop_window_laps?: number;
    focus_driver_id?: string | null;
  }) => post<JobProgress>("/simulations/monte-carlo", body),

  pitWall: (body: PitWallBody) => post<PitWallRace>("/simulations/pit-wall", body),
  pitWallDebrief: (body: PitWallBody) =>
    post<PitWallDebrief>("/simulations/pit-wall/debrief", body),

  startSeason: (body: {
    calendar: string[];
    n_seasons: number;
    seed: number;
    uncertainty: number;
  }) => post<JobProgress>("/simulations/season", body),

  job: (jobId: string) => request<JobProgress>(`/simulations/jobs/${jobId}`),
  jobResult: <T = MonteCarloResult>(jobId: string) =>
    request<T>(`/simulations/jobs/${jobId}/result`),
  cancelJob: (jobId: string) =>
    request<JobProgress>(`/simulations/jobs/${jobId}`, { method: "DELETE" }),

  analyseStrategy: (body: {
    circuit_id: string;
    driver_id: string;
    race_laps?: number | null;
    conditions?: Partial<Conditions>;
    constraints?: Record<string, unknown>;
    pit_loss_s?: number | null;
    tyre_degradation_scale?: number;
  }) => post<StrategyAnalysis>("/strategies/analyze", body),

  evaluateStrategy: (body: {
    circuit_id: string;
    driver_id: string;
    compounds: string[];
    stop_laps?: number[] | null;
    race_laps?: number | null;
    conditions?: Partial<Conditions>;
  }) => post<Strategy>("/strategies/evaluate", body),

  whatIf: (body: {
    circuit_id: string;
    driver_id: string;
    race_laps?: number | null;
    conditions?: Partial<Conditions>;
    constraints?: Record<string, unknown>;
    scenarios: Array<Record<string, unknown>>;
    n_simulations?: number;
    seed?: number;
  }) => post<WhatIfResponse>("/strategies/what-if", body),

  tyreProjection: (body: {
    circuit_id: string;
    driver_id?: string | null;
    compound: string;
    current_age_laps: number;
    laps_ahead: number;
    track_temp_c?: number;
    fuel_kg?: number;
  }) => post<TyreProjection>("/strategies/tyre-projection", body),

  engineerStatus: () => request<EngineerStatus>("/engineer/status"),
  engineerSuggestions: () =>
    request<{ questions: Array<{ text: string; intent: string }> }>(
      "/engineer/suggested-questions",
    ),
  askEngineer: (body: {
    circuit_id: string;
    question: string;
    situation: Record<string, unknown>;
    race_laps?: number | null;
    conditions?: Partial<Conditions>;
  }) => post<EngineerAnswer>("/engineer/ask", body),
};

/**
 * Poll a simulation job to completion.
 *
 * Polls rather than streams because the job registry lives in-process and a
 * 250 ms poll is indistinguishable from a stream at these durations, without
 * needing a websocket or SSE endpoint. `onProgress` fires on every tick so the
 * progress bar advances smoothly.
 */
export async function pollJob<T = MonteCarloResult>(
  jobId: string,
  onProgress: (progress: JobProgress) => void,
  { intervalMs = 250, timeoutMs = 180_000 }: { intervalMs?: number; timeoutMs?: number } = {},
): Promise<T> {
  const deadline = Date.now() + timeoutMs;

  for (;;) {
    const progress = await api.job(jobId);
    onProgress(progress);

    if (progress.status === "COMPLETE") return api.jobResult<T>(jobId);

    if (progress.status === "FAILED") {
      throw new RaceIntelligenceError(
        progress.error?.message ?? "The simulation failed",
        progress.error?.code ?? "SIMULATION_FAILED",
        500,
        `simulations/jobs/${jobId}`,
        progress.error?.hint,
      );
    }
    if (progress.status === "CANCELLED") {
      throw new RaceIntelligenceError(
        "Simulation cancelled",
        "JOB_CANCELLED",
        499,
        `simulations/jobs/${jobId}`,
      );
    }
    if (Date.now() > deadline) {
      throw new RaceIntelligenceError(
        "Simulation timed out",
        "JOB_TIMEOUT",
        504,
        `simulations/jobs/${jobId}`,
        "Try a smaller number of simulations.",
      );
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
}
