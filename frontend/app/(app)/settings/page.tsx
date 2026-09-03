"use client";

/**
 * Settings and model inspection.
 *
 * Every constant the platform runs on is exposed here. That is a deliberate
 * choice rather than a debug screen: the project's central claim is that its
 * numbers are traceable, and a user who cannot see the parameters has to take
 * that on faith.
 */

import * as React from "react";
import { api } from "@/lib/api";
import { cn, num, pct } from "@/lib/format";
import { useAsync, clearCache } from "@/lib/hooks/useApi";
import { useSession } from "@/store/session";
import { PageHeader } from "@/components/layout/AppShell";
import {
  Button,
  ErrorState,
  Label,
  LoadingPanel,
  Panel,
  PanelHeader,
  ProvenanceTag,
  Select,
  Slider,
  Stat,
  StatusDot,
  Toggle,
} from "@/components/ui/primitives";

function ParameterRow({
  label,
  value,
  note,
}: {
  label: string;
  value: React.ReactNode;
  note?: string;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-rule/60 px-3 py-1.5 last:border-b-0">
      <span className="min-w-0">
        <span className="block font-display text-tiny uppercase tracking-[0.09em] text-ink-dim">
          {label}
        </span>
        {note ? (
          <span className="block text-micro leading-tight text-ink-ghost">{note}</span>
        ) : null}
      </span>
      <span className="readout shrink-0 text-xs text-ink">{value}</span>
    </div>
  );
}

export default function SettingsPage() {
  const { conditions, setConditions, seed, setSeed, reset } = useSession();

  const { data: health } = useAsync(() => api.health(), [], { cacheKey: "health" });
  const { data: providers } = useAsync(() => api.providers(), [], {
    cacheKey: "providers",
  });
  const { data: engineer } = useAsync(() => api.engineerStatus(), [], {
    cacheKey: "engineer-status",
  });
  const { data: model, error, loading } = useAsync(() => api.modelInfo(), [], {
    cacheKey: "model-info",
  });

  return (
    <>
      <PageHeader
        title="Settings"
        description="Session defaults, data providers and every constant the models run on."
      >
        <Button
          size="md"
          onClick={() => {
            clearCache();
            window.location.reload();
          }}
        >
          Clear cache
        </Button>
        <Button size="md" variant="danger" onClick={reset}>
          Reset session
        </Button>
      </PageHeader>

      {error ? (
        <div className="p-4">
          <ErrorState message={error.message} code={error.code} hint={error.hint} />
        </div>
      ) : null}
      {loading ? <LoadingPanel label="Loading model constants" className="py-20" /> : null}

      <div className="grid grid-cols-1 gap-3 p-4 xl:grid-cols-3">
        {/* ---- Session defaults ----------------------------------------- */}
        <Panel>
          <PanelHeader title="Session defaults" meta="Applied across every view" />
          <div className="space-y-3.5 p-3">
            <Slider
              label="Track temperature"
              value={conditions.track_temp_c}
              min={10}
              max={58}
              onChange={(value) => setConditions({ track_temp_c: value })}
              unit="°C"
            />
            <Slider
              label="Air temperature"
              value={conditions.air_temp_c}
              min={2}
              max={42}
              onChange={(value) => setConditions({ air_temp_c: value })}
              unit="°C"
            />
            <Slider
              label="Rain probability"
              value={Math.round(conditions.rain_probability * 100)}
              min={0}
              max={100}
              onChange={(value) => setConditions({ rain_probability: value / 100 })}
              unit="%"
            />
            <Slider
              label="Humidity"
              value={conditions.humidity_pct}
              min={0}
              max={100}
              onChange={(value) => setConditions({ humidity_pct: value })}
              unit="%"
            />
            <Slider
              label="Wind"
              value={conditions.wind_kph}
              min={0}
              max={60}
              onChange={(value) => setConditions({ wind_kph: value })}
              unit="kph"
            />
            <Slider
              label="Random seed"
              value={seed}
              min={1}
              max={999}
              onChange={setSeed}
              format={(value) => String(value)}
            />
            <div className="border-t border-rule pt-2.5">
              <Toggle
                label="Wet conditions"
                checked={conditions.is_wet}
                onChange={(value) => setConditions({ is_wet: value })}
                description="Switches the compound set to intermediates and wets"
              />
            </div>
          </div>
        </Panel>

        {/* ---- System --------------------------------------------------- */}
        <Panel>
          <PanelHeader
            title="System"
            actions={<StatusDot tone={health ? "ok" : "alert"} live={!!health} />}
          />
          <div>
            <ParameterRow label="API status" value={health ? "Online" : "Offline"} />
            <ParameterRow label="Version" value={health?.version ?? "—"} />
            <ParameterRow label="Circuits" value={health?.circuits ?? "—"} />
            <ParameterRow label="Drivers" value={health?.drivers ?? "—"} />
            <ParameterRow label="Teams" value={health?.teams ?? "—"} />
            <ParameterRow
              label="Max simulations"
              value={health?.max_simulations?.toLocaleString() ?? "—"}
              note="Per Monte Carlo request"
            />
          </div>

          <PanelHeader title="Race engineer" className="border-t" />
          <div>
            <ParameterRow label="Mode" value={engineer?.mode ?? "—"} />
            <ParameterRow label="Model" value={engineer?.model ?? "None"} />
          </div>
          {engineer ? (
            <p className="border-t border-rule px-3 py-2 text-micro leading-relaxed text-ink-ghost">
              {engineer.note}
            </p>
          ) : null}
        </Panel>

        {/* ---- Data providers -------------------------------------------- */}
        <Panel>
          <PanelHeader
            title="Data providers"
            meta={providers ? `Active: ${providers.active}` : undefined}
          />
          <div className="divide-y divide-rule/60">
            {(providers?.providers ?? []).map((provider) => (
              <div key={provider.name} className="px-3 py-2.5">
                <div className="mb-1.5 flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5">
                    <StatusDot
                      tone={provider.name === providers?.active ? "ok" : "idle"}
                    />
                    <span className="font-display text-tiny uppercase tracking-[0.1em] text-ink">
                      {provider.name}
                    </span>
                  </span>
                  <ProvenanceTag provenance={provider.provenance as any} />
                </div>
                <div className="flex flex-wrap gap-1">
                  {Object.entries(provider.capabilities).map(([capability, enabled]) => (
                    <span
                      key={capability}
                      className={cn(
                        "border px-1 py-px font-display text-[8px] uppercase tracking-[0.09em]",
                        enabled
                          ? "border-ok/40 text-ok"
                          : "border-rule text-ink-ghost line-through",
                      )}
                    >
                      {capability.replace(/_/g, " ")}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <p className="border-t border-rule px-3 py-2 text-micro leading-relaxed text-ink-ghost">
            Providers implement one interface, so a public dataset can replace the
            synthetic one without touching the simulation engines or the frontend.
            A provider that cannot serve a request raises rather than inventing an
            answer.
          </p>
        </Panel>
      </div>

      {/* ---- Model constants -------------------------------------------- */}
      {model ? (
        <div className="grid grid-cols-1 gap-3 px-4 pb-4 xl:grid-cols-3">
          <Panel>
            <PanelHeader
              title="Vehicle model"
              meta={String(model.vehicle.name ?? "")}
              actions={<ProvenanceTag provenance="ESTIMATED" />}
            />
            <div>
              <ParameterRow
                label="Chassis mass"
                value={`${model.vehicle.chassis_mass_kg} kg`}
                note="Car plus driver, no fuel"
              />
              <ParameterRow label="Fuel capacity" value={`${model.vehicle.fuel_capacity_kg} kg`} />
              <ParameterRow
                label="Peak power"
                value={`${model.vehicle.peak_power_hp} hp`}
                note="Combined internal combustion and electrical"
              />
              <ParameterRow
                label="Drag area"
                value={`${model.vehicle.drag_area_m2} m²`}
                note="C_d × A at reference trim"
              />
              <ParameterRow
                label="Downforce area"
                value={`${model.vehicle.downforce_area_m2} m²`}
                note="C_l × A at reference trim"
              />
              <ParameterRow label="Lateral friction" value={String(model.vehicle.friction_lateral)} />
              <ParameterRow
                label="Longitudinal friction"
                value={String(model.vehicle.friction_longitudinal)}
              />
              <ParameterRow
                label="Ellipse exponent"
                value={String(model.vehicle.friction_ellipse_exponent)}
                note="2.0 would be a friction circle; real tyres are tighter"
              />
              <ParameterRow
                label="Transient constant"
                value={`${model.vehicle.transient_time_constant_s} s`}
                note="Load-build delay applied to the cornering ceiling"
              />
              <ParameterRow
                label="Grip calibration"
                value={String(model.vehicle.grip_calibration)}
                note="One global scalar fitted across the whole circuit library"
              />
            </div>
          </Panel>

          <Panel>
            <PanelHeader
              title="Tyre model"
              actions={<ProvenanceTag provenance="ESTIMATED" />}
            />
            <div>
              <ParameterRow
                label="Minimum grip"
                value={pct(model.tyres.minimum_grip_fraction, 0)}
                note="Floor below which the model stops extrapolating"
              />
              <ParameterRow
                label="Severity exponent"
                value={String(model.tyres.severity_exponent)}
                note="How strongly circuit energy scales wear"
              />
              <ParameterRow
                label="Fuel-wear coupling"
                value={model.tyres.fuel_wear_coupling.toExponential(1)}
                note="Extra fractional wear per lap per kg"
              />
            </div>
            <div className="border-t border-rule">
              <div className="grid grid-cols-[1fr_repeat(4,minmax(0,54px))] gap-1 border-b border-rule px-3 py-1.5">
                <Label>Compound</Label>
                <Label className="text-right">Grip</Label>
                <Label className="text-right">Wear</Label>
                <Label className="text-right">Cliff</Label>
                <Label className="text-right">Life</Label>
              </div>
              {Object.entries(model.tyres.compounds).map(([key, compound]) => (
                <div
                  key={key}
                  className="grid grid-cols-[1fr_repeat(4,minmax(0,54px))] gap-1 border-b border-rule/60 px-3 py-1.5 last:border-b-0"
                >
                  <span className="text-xs text-ink">{String(compound.label)}</span>
                  <span className="readout text-right text-micro text-ink-dim">
                    {Number(compound.peak_grip_scale).toFixed(3)}
                  </span>
                  <span className="readout text-right text-micro text-ink-dim">
                    {Number(compound.wear_rate_per_lap).toFixed(5)}
                  </span>
                  <span className="readout text-right text-micro text-ink-dim">
                    {Number(compound.cliff_onset_laps).toFixed(0)}L
                  </span>
                  <span className="readout text-right text-micro text-ink-faint">
                    {Number(compound.nominal_life_laps).toFixed(0)}L
                  </span>
                </div>
              ))}
            </div>
          </Panel>

          <Panel>
            <PanelHeader
              title="Race model"
              actions={<ProvenanceTag provenance="ESTIMATED" />}
            />
            <div>
              <ParameterRow
                label="Fuel burn"
                value={`${model.race.fuel_burn_kg_per_lap_reference} kg/lap`}
                note="Reference rate over 5.5 km"
              />
              <ParameterRow
                label="Pit stationary"
                value={`${model.race.stationary_time_mean_s} s`}
                note="Mean across the field"
              />
              <ParameterRow
                label="Dirty air loss"
                value={`${model.race.dirty_air_max_loss_s} s`}
                note="At zero gap to the car ahead"
              />
              <ParameterRow
                label="DRS benefit"
                value={`${model.race.drs_benefit_s} s`}
                note="Inside one second"
              />
              <ParameterRow
                label="Safety car pace"
                value={`×${model.race.safety_car_lap_time_multiplier}`}
              />
              <ParameterRow
                label="Base DNF rate"
                value={pct(model.race.base_dnf_probability_per_race, 1)}
                note="Per race, scaled by team reliability"
              />
              <ParameterRow
                label="Track evolution"
                value={`${model.race.track_evolution_total_s} s`}
                note="Grip gained from lap one to the flag"
              />
            </div>
            <p className="border-t border-rule px-3 py-2 text-micro leading-relaxed text-ink-ghost">
              {model.provenance_note}
            </p>
          </Panel>
        </div>
      ) : null}

      {/* ---- Honesty ------------------------------------------------------ */}
      <div className="px-4 pb-6">
        <Panel className="p-4">
          <Label className="mb-2">Data honesty</Label>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              {
                provenance: "PUBLIC" as const,
                text: "Sourced from publicly published reference material: lap distances, corner counts, lap records, safety car base rates.",
              },
              {
                provenance: "MODEL_OUTPUT" as const,
                text: "Computed by the deterministic physical models: corner speeds, lap times, sector times, circuit characteristics, strategy costs.",
              },
              {
                provenance: "SIMULATED" as const,
                text: "Produced by the stochastic simulation: race results, telemetry, probabilities, distributions.",
              },
              {
                provenance: "ESTIMATED" as const,
                text: "Hand-authored parameters that were not measured: tyre coefficients, driver coefficients, circuit geometry, elevation.",
              },
            ].map((item) => (
              <div key={item.provenance}>
                <ProvenanceTag provenance={item.provenance} className="mb-1.5" />
                <p className="text-micro leading-relaxed text-ink-faint">{item.text}</p>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </>
  );
}
