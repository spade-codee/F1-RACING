/**
 * API types.
 *
 * Hand-written to mirror the FastAPI Pydantic schemas. Kept in one file so a
 * backend schema change has exactly one place to land on the client.
 *
 * `Provenance` is on almost everything by design: the platform's rule is that
 * no number is displayed without its origin being available.
 */

export type Provenance = "PUBLIC" | "SIMULATED" | "ESTIMATED" | "MODEL_OUTPUT";

export type Compound = "SOFT" | "MEDIUM" | "HARD" | "INTERMEDIATE" | "WET";

export type CornerKind = "SLOW" | "MEDIUM" | "FAST" | "KINK";

export interface ModelAssumptions {
  model_name: string;
  provenance: Provenance;
  assumptions: string[];
  limitations: string[];
  parameters?: Record<string, unknown>;
}

export interface ApiError {
  code: string;
  message: string;
  resource?: string | null;
  hint?: string | null;
}

/* -------------------------------------------------------------------------- */
/* Circuits                                                                    */
/* -------------------------------------------------------------------------- */

export interface CircuitCharacteristics {
  full_throttle_fraction: number;
  high_speed_fraction: number;
  braking_energy_index: number;
  tyre_energy_index: number;
  downforce_demand: number;
  overtaking_index: number;
  corner_count: number;
  slow_corners: number;
  medium_corners: number;
  fast_corners: number;
  elevation_range_m: number;
}

export interface CircuitSummary {
  id: string;
  name: string;
  short_name: string;
  country: string;
  country_code: string;
  locality: string;
  length_m: number;
  corner_count: number;
  race_laps: number;
  direction: string;
  downforce_level: number;
  lap_record_s: number | null;
  lap_record_holder: string | null;
  lap_record_year: number | null;
  modelled_qualifying_lap_s: number;
  characteristics: CircuitCharacteristics;
  safety_car_probability: number;
  pit_lane_loss_s: number;
  overtaking_difficulty: number;
}

export interface Corner {
  number: number;
  name: string;
  entry_distance_m: number;
  apex_distance_m: number;
  exit_distance_m: number;
  radius_m: number;
  angle_deg: number;
  direction: "LEFT" | "RIGHT";
  kind: CornerKind;
  apex_speed_kph: number;
  entry_speed_kph: number;
  exit_speed_kph: number;
  sector: number;
}

export interface DrsZone {
  name: string;
  start_m: number;
  end_m: number;
  detection_m: number | null;
  length_m: number;
}

export interface TrackPoint {
  d: number;
  x: number;
  y: number;
  speed: number;
  throttle: number;
  brake: number;
  lateral_g: number;
  curvature: number;
  elevation: number;
  sector: number;
  drs: number;
}

export interface CircuitDetail extends CircuitSummary {
  altitude_m: number;
  sector_boundaries_m: [number, number];
  pit_entry_m: number;
  pit_exit_m: number;
  pit_lane_length_m: number;
  corners: Corner[];
  drs_zones: DrsZone[];
  track: TrackPoint[];
  bounds: [number, number, number, number];
  grip_sensitivity_s_per_grip: number;
  fuel_effect_s_per_kg: number;
  reference_lap_time_s: number;
  reference_sector_times_s: [number, number, number];
  top_speed_kph: number;
  min_speed_kph: number;
  average_speed_kph: number;
  notes: string;
  assumptions: ModelAssumptions;
}

export interface ValidationRow {
  circuit_id: string;
  circuit_name: string;
  modelled_qualifying_s: number;
  published_lap_record_s: number | null;
  lap_record_holder: string | null;
  lap_record_year: number | null;
  relative_error: number | null;
  note: string;
}

export interface ValidationReport {
  rows: ValidationRow[];
  rms_relative_error: number;
  mean_bias: number;
  grip_calibration: number;
  method: string;
}

export interface ElevationPoint {
  distance_m: number;
  elevation_m: number;
  gradient_pct: number;
}

/* -------------------------------------------------------------------------- */
/* Drivers                                                                     */
/* -------------------------------------------------------------------------- */

export interface DriverCoefficients {
  pace_scale: number;
  consistency_sigma_s: number;
  tyre_management: number;
  qualifying_delta_s: number;
  wet_skill: number;
  racecraft: number;
  start_delta_s: number;
}

export interface DriverSummary {
  id: string;
  code: string;
  number: number;
  first_name: string;
  last_name: string;
  name: string;
  nationality: string;
  country_code: string;
  team_id: string;
  team_name: string;
  colour: string;
  experience_races: number;
  coefficients: DriverCoefficients;
}

export interface Team {
  id: string;
  name: string;
  short_name: string;
  colour: string;
  accent: string;
  base_colour_dark: string;
  power_scale: number;
  downforce_scale: number;
  drag_scale: number;
  pit_crew_mean_s: number;
  pit_crew_sigma_s: number;
  reliability: number;
}

export interface DriverDetail extends DriverSummary {
  teammate_id: string | null;
  teammate_name: string | null;
  team: Team;
  assumptions: ModelAssumptions;
}

export interface CircuitPace {
  circuit_id: string;
  circuit_name: string;
  modelled_lap_time_s: number;
  delta_to_fastest_s: number;
  rank: number;
  field_size: number;
}

export interface DriverAnalytics {
  driver_id: string;
  circuit_pace: CircuitPace[];
  teammate: {
    teammate_id: string;
    teammate_name: string;
    teammate_code: string;
    circuit_id: string;
    driver_lap_s: number;
    teammate_lap_s: number;
    delta_s: number;
    verdict: string;
  } | null;
  average_rank: number;
  best_circuit_id: string;
  worst_circuit_id: string;
  consistency_sigma_s: number;
  expected_lap_range_s: number;
  tyre_life_delta_pct: number;
  wet_advantage_s: number;
  assumptions: ModelAssumptions;
}

/* -------------------------------------------------------------------------- */
/* Telemetry                                                                   */
/* -------------------------------------------------------------------------- */

export interface TelemetryLap {
  driver_id: string;
  driver_code: string;
  circuit_id: string;
  lap_number: number;
  compound: string;
  tyre_age_laps: number;
  lap_time_s: number;
  sector_times_s: [number, number, number];
  distance_m: number[];
  time_s: number[];
  speed_kph: number[];
  throttle_pct: number[];
  brake_pct: number[];
  gear: number[];
  rpm: number[];
  drs: number[];
  steering_deg: number[];
  lateral_g: number[];
  longitudinal_g: number[];
  top_speed_kph: number;
  min_speed_kph: number;
  average_speed_kph: number;
  full_throttle_pct: number;
  braking_pct: number;
  assumptions: ModelAssumptions;
}

export interface SectorComparison {
  sector: number;
  driver_a_s: number;
  driver_b_s: number;
  delta_s: number;
}

export interface DeltaTrace {
  driver_a_id: string;
  driver_b_id: string;
  circuit_id: string;
  distance_m: number[];
  delta_s: number[];
  gain_rate_s_per_km: number[];
  total_delta_s: number;
  sectors: SectorComparison[];
  biggest_gain_m: number;
  biggest_loss_m: number;
  biggest_gain_corner: string | null;
  biggest_loss_corner: string | null;
}

export interface TelemetryComparison {
  lap_a: TelemetryLap;
  lap_b: TelemetryLap;
  delta: DeltaTrace;
}

/* -------------------------------------------------------------------------- */
/* Simulation                                                                  */
/* -------------------------------------------------------------------------- */

export interface Conditions {
  track_temp_c: number;
  air_temp_c: number;
  rain_probability: number;
  humidity_pct: number;
  wind_kph: number;
  is_wet: boolean;
}

export interface Stint {
  compound: string;
  start_lap: number;
  end_lap: number | null;
  laps: number;
  average_lap_time_s: number;
  tyre_age_at_end: number;
}

export interface PitStop {
  lap: number;
  from_compound: string;
  to_compound: string;
  stationary_s: number;
  total_loss_s: number;
  under_safety_car: boolean;
  tyre_age_at_stop: number;
}

export interface DriverResult {
  driver_id: string;
  code: string;
  team_id: string;
  finishing_position: number;
  grid_position: number;
  positions_gained: number;
  total_time_s: number;
  gap_to_winner_s: number;
  best_lap_s: number;
  best_lap_number: number;
  average_lap_s: number;
  laps_completed: number;
  status: string;
  stints: Stint[];
  pit_stops: PitStop[];
}

export interface LapRecord {
  lap: number;
  driver_id: string;
  position: number;
  lap_time_s: number;
  cumulative_time_s: number;
  gap_to_leader_s: number;
  gap_to_ahead_s: number;
  compound: string;
  tyre_age: number;
  tyre_grip_fraction: number;
  fuel_kg: number;
  in_pit: boolean;
  status: string;
  under_safety_car: boolean;
}

export interface RaceEvent {
  lap: number;
  kind: string;
  driver_id: string | null;
  description: string;
  detail: Record<string, unknown>;
}

export interface SafetyCarPeriod {
  start_lap: number;
  end_lap: number;
  kind: string;
}

export interface ModelSummary {
  circuit_id: string;
  race_laps: number;
  lap_distance_m: number;
  grip_sensitivity_s_per_grip: number;
  fuel_effect_s_per_kg: number;
  fuel_per_lap_kg: number;
  starting_fuel_kg: number;
  tyre_severity_index: number;
  pit_loss_s: number;
  overtaking_difficulty: number;
}

export interface RaceResult {
  circuit_id: string;
  race_laps: number;
  seed: number;
  results: DriverResult[];
  lap_records: LapRecord[];
  events: RaceEvent[];
  safety_car_periods: SafetyCarPeriod[];
  fastest_lap: { driver_id: string; time_s: number; lap: number };
  model_summary: ModelSummary;
}

/** A race run from the pit wall, with what a stop is expected to cost. */
export interface PitWallRace extends RaceResult {
  pit_loss_s: number;
  safety_car_pit_loss_s: number;
}

export interface PlannedStop {
  lap: number;
  compound: string;
}

export interface PitWallOutcome {
  stops: PlannedStop[];
  position: number;
  total_time_s: number;
  finished: boolean;
}

export interface PitWallDebrief {
  yours: PitWallOutcome;
  used_two_compounds: boolean;
  default_plan: PitWallOutcome;
  best_one_stop: PitWallOutcome;
  alternatives: PitWallOutcome[];
}

export interface SeasonEntry {
  title_probability: number;
  expected_points: number;
  points_p10: number;
  points_p90: number;
  expected_wins: number;
  position_distribution: number[];
}

export interface SeasonResult {
  n_seasons: number;
  seed: number;
  uncertainty: number;
  calendar: string[];
  drivers: Record<string, SeasonEntry>;
  teams: Record<string, SeasonEntry>;
  rounds: Array<{
    circuit_id: string;
    circuit_name: string;
    win_probability: Record<string, number>;
    decided_probability: number;
    expected_points: Record<string, number>;
  }>;
  final_round_deciders: number;
  average_margin: number;
  closest_season: {
    champion_id: string;
    runner_up_id: string;
    margin: number;
    champion_points: number[];
    runner_up_points: number[];
  };
}

export interface JobProgress {
  job_id: string;
  status: "QUEUED" | "RUNNING" | "COMPLETE" | "FAILED" | "CANCELLED";
  progress: number;
  completed: number;
  total: number;
  message: string | null;
  error: ApiError | null;
  started_at: number | null;
  finished_at: number | null;
  elapsed_s: number | null;
}

export type ProbabilityMap = Record<string, number>;

export interface MonteCarloResult {
  n_simulations: number;
  circuit_id: string;
  race_laps: number;
  seed: number;
  driver_ids: string[];
  win_probability: ProbabilityMap;
  podium_probability: ProbabilityMap;
  top5_probability: ProbabilityMap;
  top10_probability: ProbabilityMap;
  points_probability: ProbabilityMap;
  expected_position: ProbabilityMap;
  position_std: ProbabilityMap;
  median_position: Record<string, number>;
  expected_race_time_s: ProbabilityMap;
  race_time_p10_s: ProbabilityMap;
  race_time_p90_s: ProbabilityMap;
  dnf_probability: ProbabilityMap;
  position_distribution: Record<string, number[]>;
  safety_car_rate: number;
  mean_safety_car_laps: number;
  model_summary: ModelSummary;
  focus_driver_id?: string;
}

/* -------------------------------------------------------------------------- */
/* Strategy                                                                    */
/* -------------------------------------------------------------------------- */

export interface StintPlan {
  compound: string;
  start_lap: number;
  end_lap: number;
  laps: number;
  tyre_cost_s: number;
  end_grip_fraction: number;
  end_condition: string;
}

export interface Strategy {
  strategy_id: string;
  label: string;
  compounds: string[];
  stints: StintPlan[];
  stop_laps: number[];
  n_stops: number;
  tyre_cost_s: number;
  pit_cost_s: number;
  relative_cost_s: number;
  expected_race_time_s: number;
  best_case_s: number;
  worst_case_s: number;
  risk_index: number;
  max_stint_grip_loss: number;
  feasible: boolean;
  notes: string[];
  delta_to_best_s: number;
}

export interface StrategyAnalysis {
  circuit_id: string;
  driver_id: string;
  race_laps: number;
  strategies: Strategy[];
  best_strategy_id: string | null;
  pit_loss_s: number;
  tyre_severity_index: number;
  grip_sensitivity_s_per_grip: number;
  assumptions: ModelAssumptions;
}

export interface ScenarioOutcome {
  scenario_name: string;
  description: string[];
  best_strategy_id: string;
  best_strategy_label: string;
  expected_race_time_s: number;
  win_probability: number;
  podium_probability: number;
  points_probability: number;
  expected_position: number;
  delta_vs_baseline_s: number | null;
  podium_delta_vs_baseline: number | null;
  strategies: Strategy[];
}

export interface WhatIfResponse {
  circuit_id: string;
  driver_id: string;
  race_laps: number;
  baseline: ScenarioOutcome;
  scenarios: ScenarioOutcome[];
  assumptions: ModelAssumptions;
}

export interface TyreProjection {
  compound: string;
  circuit_id: string;
  current_age_laps: number;
  projected_age_laps: number;
  current_grip_fraction: number;
  projected_grip_fraction: number;
  current_deficit_s: number;
  projected_deficit_s: number;
  additional_loss_s: number;
  degradation_rate_s_per_lap: number;
  usable_life_laps: number;
  condition: string;
  confidence: number;
  breakdown: Record<string, number>;
  assumptions: ModelAssumptions;
}

/* -------------------------------------------------------------------------- */
/* Race engineer                                                               */
/* -------------------------------------------------------------------------- */

export interface Citation {
  label: string;
  value: string;
  source: string;
}

export interface EngineerAnswer {
  question: string;
  intent: string;
  answer: string;
  citations: Citation[];
  confidence: number;
  mode: "DETERMINISTIC" | "ASSISTED";
  recommendation: string | null;
  context: Record<string, any>;
}

export interface EngineerStatus {
  enabled: boolean;
  mode: string;
  model: string | null;
  note: string;
}

/* -------------------------------------------------------------------------- */
/* System                                                                      */
/* -------------------------------------------------------------------------- */

export interface HealthResponse {
  status: string;
  version: string;
  circuits: number;
  drivers: number;
  teams: number;
  provider: string;
  max_simulations: number;
}

export interface ProviderInfo {
  name: string;
  provenance: string;
  capabilities: Record<string, boolean>;
}

export interface ModelInfo {
  vehicle: Record<string, number | string>;
  tyres: {
    minimum_grip_fraction: number;
    severity_exponent: number;
    fuel_wear_coupling: number;
    compounds: Record<string, Record<string, number | string>>;
  };
  race: Record<string, number>;
  provenance_note: string;
}
