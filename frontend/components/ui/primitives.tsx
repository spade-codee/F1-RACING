"use client";

/**
 * Interface primitives.
 *
 * The whole application is assembled from these. They are deliberately small
 * and unopinionated about layout: density comes from how they are composed,
 * not from padding baked into each one.
 */

import * as React from "react";
import { cn } from "@/lib/format";
import type { Provenance } from "@/lib/types";

/* -------------------------------------------------------------------------- */
/* Labels                                                                      */
/* -------------------------------------------------------------------------- */

export function Label({
  children,
  className,
  as: Tag = "div",
}: {
  children: React.ReactNode;
  className?: string;
  as?: React.ElementType;
}) {
  return <Tag className={cn("label-micro", className)}>{children}</Tag>;
}

/* -------------------------------------------------------------------------- */
/* Panel                                                                       */
/* -------------------------------------------------------------------------- */

export function Panel({
  children,
  className,
  raised,
  ...rest
}: React.HTMLAttributes<HTMLDivElement> & { raised?: boolean }) {
  return (
    <div
      className={cn(
        "border border-rule",
        raised ? "bg-raised" : "bg-panel",
        className,
      )}
      {...rest}
    >
      {children}
    </div>
  );
}

export function PanelHeader({
  title,
  meta,
  actions,
  className,
}: {
  title: React.ReactNode;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex min-h-[34px] items-center justify-between gap-3 border-b border-rule px-3",
        className,
      )}
    >
      <div className="flex min-w-0 items-baseline gap-2.5 overflow-hidden">
        <span className="label-micro whitespace-nowrap text-ink-dim">{title}</span>
        {meta ? (
          <span className="truncate font-mono text-micro text-ink-ghost">{meta}</span>
        ) : null}
      </div>
      {actions ? (
        // Actions scroll rather than overflow. A mode switcher plus a
        // provenance tag exceeds the available width on a tablet, and pushing
        // the tag off-screen would hide exactly the label the platform insists
        // on showing.
        <div className="flex shrink-0 items-center gap-1 overflow-x-auto">
          {actions}
        </div>
      ) : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Stat readout                                                                */
/* -------------------------------------------------------------------------- */

export function Stat({
  label,
  value,
  unit,
  sub,
  tone = "default",
  size = "md",
  className,
  title,
}: {
  label: string;
  value: React.ReactNode;
  unit?: string;
  sub?: React.ReactNode;
  tone?: "default" | "ok" | "warn" | "alert" | "signal" | "dim";
  size?: "sm" | "md" | "lg";
  className?: string;
  title?: string;
}) {
  const toneClass = {
    default: "text-ink",
    ok: "text-ok",
    warn: "text-warn",
    alert: "text-alert",
    signal: "text-signal",
    dim: "text-ink-dim",
  }[tone];

  const sizeClass = { sm: "text-sm", md: "text-md", lg: "text-xl" }[size];

  return (
    <div className={cn("min-w-0", className)} title={title}>
      <Label className="mb-1 truncate">{label}</Label>
      <div className="flex items-baseline gap-1">
        <span className={cn("readout truncate", sizeClass, toneClass)}>{value}</span>
        {unit ? <span className="text-tiny text-ink-ghost">{unit}</span> : null}
      </div>
      {sub ? <div className="mt-0.5 text-micro text-ink-ghost">{sub}</div> : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Provenance tag -- the platform's data-honesty rule, made visible            */
/* -------------------------------------------------------------------------- */

const PROVENANCE_STYLE: Record<Provenance, { cls: string; text: string }> = {
  MODEL_OUTPUT: { cls: "border-info/40 text-info", text: "MODEL OUTPUT" },
  SIMULATED: { cls: "border-signal/40 text-signal-dim", text: "SIMULATED" },
  ESTIMATED: { cls: "border-warn/40 text-warn", text: "ESTIMATED" },
  PUBLIC: { cls: "border-ok/40 text-ok", text: "PUBLIC DATA" },
};

export function ProvenanceTag({
  provenance,
  className,
  title,
}: {
  provenance: Provenance;
  className?: string;
  title?: string;
}) {
  const style = PROVENANCE_STYLE[provenance] ?? PROVENANCE_STYLE.ESTIMATED;
  return (
    <span
      title={title ?? `Provenance: ${style.text}`}
      className={cn(
        "inline-flex shrink-0 items-center border px-1 py-px font-display text-micro uppercase tracking-[0.12em]",
        style.cls,
        className,
      )}
    >
      {style.text}
    </span>
  );
}

/* -------------------------------------------------------------------------- */
/* Buttons                                                                     */
/* -------------------------------------------------------------------------- */

export const Button = React.forwardRef<
  HTMLButtonElement,
  React.ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: "primary" | "default" | "ghost" | "danger";
    size?: "sm" | "md" | "lg";
  }
>(function Button(
  { className, variant = "default", size = "md", children, ...rest },
  ref,
) {
  const variants = {
    primary:
      "bg-signal text-void border-signal hover:bg-signal-dim hover:border-signal-dim font-medium",
    default:
      "bg-raised text-ink border-rule-strong hover:border-ink-ghost hover:bg-elevated",
    ghost:
      "bg-transparent text-ink-dim border-transparent hover:text-ink hover:bg-raised",
    danger:
      "bg-transparent text-alert border-alert/40 hover:bg-alert/10 hover:border-alert",
  }[variant];

  const sizes = {
    sm: "h-6 px-2 text-micro",
    md: "h-7 px-2.5 text-tiny",
    lg: "h-9 px-4 text-xs",
  }[size];

  return (
    <button
      ref={ref}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 border font-display uppercase tracking-[0.1em]",
        "transition-colors duration-150 ease-instrument",
        "disabled:pointer-events-none disabled:opacity-40",
        variants,
        sizes,
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
});

/* -------------------------------------------------------------------------- */
/* Segmented control -- the primary mode switcher throughout the app           */
/* -------------------------------------------------------------------------- */

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  className,
  size = "md",
  ariaLabel,
}: {
  options: Array<{ value: T; label: string; title?: string }>;
  value: T;
  onChange: (value: T) => void;
  className?: string;
  size?: "sm" | "md";
  ariaLabel?: string;
}) {
  const pad = size === "sm" ? "h-6 px-2 text-micro" : "h-7 px-2.5 text-tiny";
  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className={cn("flex border border-rule bg-panel", className)}
    >
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            role="radio"
            aria-checked={active}
            title={option.title}
            onClick={() => onChange(option.value)}
            className={cn(
              "border-r border-rule font-display uppercase tracking-[0.1em] last:border-r-0",
              "transition-colors duration-150 ease-instrument",
              pad,
              active
                ? "bg-signal text-void"
                : "text-ink-faint hover:bg-raised hover:text-ink",
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Select                                                                      */
/* -------------------------------------------------------------------------- */

export function Select<T extends string>({
  value,
  onChange,
  options,
  className,
  label,
  id,
}: {
  value: T;
  onChange: (value: T) => void;
  options: Array<{ value: T; label: string }>;
  className?: string;
  label?: string;
  id?: string;
}) {
  const autoId = React.useId();
  const selectId = id ?? autoId;
  return (
    <div className={cn("min-w-0", className)}>
      {label ? (
        <label htmlFor={selectId} className="label-micro mb-1 block">
          {label}
        </label>
      ) : null}
      <div className="relative">
        <select
          id={selectId}
          value={value}
          onChange={(event) => onChange(event.target.value as T)}
          className={cn(
            "h-7 w-full appearance-none border border-rule bg-raised pl-2 pr-6",
            "font-mono text-xs text-ink",
            "transition-colors duration-150 hover:border-rule-strong",
          )}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value} className="bg-raised">
              {option.label}
            </option>
          ))}
        </select>
        <svg
          aria-hidden
          viewBox="0 0 10 6"
          className="pointer-events-none absolute right-2 top-1/2 h-1.5 w-2.5 -translate-y-1/2 fill-none stroke-ink-faint"
          strokeWidth="1.4"
        >
          <path d="M1 1l4 4 4-4" />
        </svg>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Slider                                                                      */
/* -------------------------------------------------------------------------- */

export function Slider({
  label,
  value,
  min,
  max,
  step = 1,
  onChange,
  format,
  unit,
  className,
  id,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  onChange: (value: number) => void;
  format?: (value: number) => string;
  unit?: string;
  className?: string;
  id?: string;
}) {
  const autoId = React.useId();
  const sliderId = id ?? autoId;
  const fraction = ((value - min) / (max - min)) * 100;

  return (
    <div className={cn("min-w-0", className)}>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <label htmlFor={sliderId} className="label-micro truncate">
          {label}
        </label>
        <span className="readout shrink-0 text-xs text-ink">
          {format ? format(value) : value}
          {unit ? <span className="ml-0.5 text-ink-ghost">{unit}</span> : null}
        </span>
      </div>
      <div className="relative h-4">
        {/* Track */}
        <div className="absolute left-0 right-0 top-1/2 h-px -translate-y-1/2 bg-rule-strong" />
        {/* Fill */}
        <div
          className="absolute left-0 top-1/2 h-px -translate-y-1/2 bg-signal"
          style={{ width: `${fraction}%` }}
        />
        <input
          id={sliderId}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(event) => onChange(Number(event.target.value))}
          className={cn(
            "absolute inset-0 w-full cursor-pointer appearance-none bg-transparent",
            "[&::-webkit-slider-thumb]:h-3 [&::-webkit-slider-thumb]:w-1",
            "[&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:bg-signal",
            "[&::-webkit-slider-thumb]:cursor-grab [&::-webkit-slider-thumb]:active:cursor-grabbing",
            "[&::-moz-range-thumb]:h-3 [&::-moz-range-thumb]:w-1 [&::-moz-range-thumb]:border-0",
            "[&::-moz-range-thumb]:bg-signal [&::-moz-range-thumb]:rounded-none",
          )}
        />
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Toggle                                                                      */
/* -------------------------------------------------------------------------- */

export function Toggle({
  label,
  checked,
  onChange,
  className,
  description,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  className?: string;
  description?: string;
}) {
  return (
    <button
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className={cn(
        "group flex w-full items-center justify-between gap-3 py-1 text-left",
        className,
      )}
    >
      <span className="min-w-0">
        <span className="block font-display text-tiny uppercase tracking-[0.1em] text-ink-dim group-hover:text-ink">
          {label}
        </span>
        {description ? (
          <span className="mt-0.5 block text-micro leading-tight text-ink-ghost">
            {description}
          </span>
        ) : null}
      </span>
      <span
        className={cn(
          "relative h-3.5 w-7 shrink-0 border transition-colors duration-150",
          checked ? "border-signal bg-signal/20" : "border-rule-strong bg-void",
        )}
      >
        <span
          className={cn(
            "absolute top-1/2 h-2 w-2 -translate-y-1/2 transition-all duration-150 ease-instrument",
            checked ? "left-[16px] bg-signal" : "left-[2px] bg-ink-ghost",
          )}
        />
      </span>
    </button>
  );
}

/* -------------------------------------------------------------------------- */
/* Badges                                                                      */
/* -------------------------------------------------------------------------- */

export function CompoundBadge({
  compound,
  age,
  size = "md",
  className,
}: {
  compound: string;
  age?: number;
  size?: "sm" | "md";
  className?: string;
}) {
  const colours: Record<string, string> = {
    SOFT: "#FF3B3B",
    MEDIUM: "#FFD23F",
    HARD: "#EAEAEA",
    INTERMEDIATE: "#3DD68C",
    WET: "#3B8CFF",
  };
  const colour = colours[compound?.toUpperCase()] ?? "#9AA3AC";
  const dimension = size === "sm" ? "h-4 w-4 text-micro" : "h-5 w-5 text-tiny";

  return (
    <span className={cn("inline-flex items-center gap-1.5", className)}>
      <span
        className={cn(
          "inline-flex items-center justify-center rounded-full border font-mono font-medium",
          dimension,
        )}
        style={{ borderColor: colour, color: colour }}
        title={`${compound}${age != null ? `, ${age} laps` : ""}`}
      >
        {compound?.[0] ?? "?"}
      </span>
      {age != null ? (
        <span className="readout text-micro text-ink-faint">{age}L</span>
      ) : null}
    </span>
  );
}

export function StatusDot({
  tone = "ok",
  live,
  className,
}: {
  tone?: "ok" | "warn" | "alert" | "idle";
  live?: boolean;
  className?: string;
}) {
  const colour = {
    ok: "bg-ok",
    warn: "bg-warn",
    alert: "bg-alert",
    idle: "bg-ink-ghost",
  }[tone];
  return (
    <span
      className={cn(
        "inline-block h-1.5 w-1.5 rounded-full",
        colour,
        live && "animate-pulse-live",
        className,
      )}
    />
  );
}

/* -------------------------------------------------------------------------- */
/* Bar meter -- the circuit characteristic display                            */
/* -------------------------------------------------------------------------- */

export function BarMeter({
  label,
  value,
  segments = 10,
  colour = "#D9FF47",
  valueLabel,
  className,
}: {
  label: string;
  value: number; // 0..1
  segments?: number;
  colour?: string;
  valueLabel?: string;
  className?: string;
}) {
  const filled = Math.round(Math.max(0, Math.min(1, value)) * segments);
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <span className="label-micro w-[104px] shrink-0 truncate">{label}</span>
      <div className="flex flex-1 gap-px" aria-hidden>
        {Array.from({ length: segments }).map((_, index) => (
          <span
            key={index}
            className="h-2 flex-1 transition-colors duration-300"
            style={{
              backgroundColor: index < filled ? colour : "#1A1E23",
              opacity: index < filled ? 0.45 + 0.55 * (index / segments) : 1,
            }}
          />
        ))}
      </div>
      <span className="readout w-9 shrink-0 text-right text-micro text-ink-dim">
        {valueLabel ?? `${Math.round(value * 100)}`}
      </span>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Progress                                                                    */
/* -------------------------------------------------------------------------- */

export function ProgressBar({
  progress,
  label,
  detail,
  className,
}: {
  progress: number;
  label?: string;
  detail?: string;
  className?: string;
}) {
  const segments = 40;
  const filled = Math.round(Math.max(0, Math.min(1, progress)) * segments);
  return (
    <div className={cn("min-w-0", className)}>
      {label ? (
        <div className="mb-1.5 flex items-baseline justify-between gap-2">
          <span className="label-micro">{label}</span>
          <span className="readout text-xs text-signal">
            {Math.round(progress * 100)}%
          </span>
        </div>
      ) : null}
      <div
        className="flex gap-px"
        role="progressbar"
        aria-valuenow={Math.round(progress * 100)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        {Array.from({ length: segments }).map((_, index) => (
          <span
            key={index}
            className={cn(
              "h-2.5 flex-1 transition-colors duration-150",
              index < filled ? "bg-signal" : "bg-rule",
            )}
          />
        ))}
      </div>
      {detail ? (
        <div className="mt-1.5 readout text-micro text-ink-faint">{detail}</div>
      ) : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* States: error, empty, loading                                               */
/* -------------------------------------------------------------------------- */

export function ErrorState({
  title = "Something failed",
  message,
  code,
  hint,
  onRetry,
  className,
}: {
  title?: string;
  message: string;
  code?: string;
  hint?: string | null;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col items-start gap-3 border border-alert/30 bg-alert/[0.04] p-4",
        className,
      )}
    >
      <div className="flex items-center gap-2">
        <StatusDot tone="alert" />
        <span className="font-display text-tiny uppercase tracking-[0.14em] text-alert">
          {title}
        </span>
        {code ? (
          <span className="readout text-micro text-ink-ghost">{code}</span>
        ) : null}
      </div>
      <p className="max-w-prose text-sm leading-relaxed text-ink-dim">{message}</p>
      {hint ? (
        <p className="max-w-prose border-l border-rule-strong pl-2.5 text-xs leading-relaxed text-ink-faint">
          {hint}
        </p>
      ) : null}
      {onRetry ? (
        <Button onClick={onRetry} size="sm">
          Retry
        </Button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title,
  message,
  action,
  className,
}: {
  title: string;
  message: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2.5 border border-dashed border-rule p-8 text-center",
        className,
      )}
    >
      <span className="font-display text-tiny uppercase tracking-[0.14em] text-ink-faint">
        {title}
      </span>
      <p className="max-w-sm text-xs leading-relaxed text-ink-ghost">{message}</p>
      {action}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      className={cn("animate-pulse-live bg-rule", className)}
      aria-hidden
    />
  );
}

export function LoadingPanel({
  label = "Solving",
  className,
}: {
  label?: string;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex items-center justify-center gap-2.5 p-8 text-ink-faint",
        className,
      )}
    >
      <span className="flex gap-1" aria-hidden>
        {[0, 1, 2].map((index) => (
          <span
            key={index}
            className="h-2.5 w-0.5 animate-pulse-live bg-signal"
            style={{ animationDelay: `${index * 160}ms` }}
          />
        ))}
      </span>
      <span className="label-micro">{label}</span>
    </div>
  );
}
