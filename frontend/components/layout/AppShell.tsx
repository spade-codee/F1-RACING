"use client";

/**
 * Application chrome.
 *
 * A fixed left rail and a status strip. The rail is narrow and icon-free:
 * this is a tool for someone who will use it daily, and word marks are faster
 * to scan than icons once you know the tool. On narrow viewports it collapses
 * to a horizontal scroller rather than a hamburger, because hiding navigation
 * behind a tap is the wrong trade for a workspace.
 */

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { useAsync } from "@/lib/hooks/useApi";
import { StatusDot } from "@/components/ui/primitives";

const NAV: Array<{ href: string; label: string; group: string }> = [
  { href: "/dashboard", label: "Dashboard", group: "Operate" },
  { href: "/race", label: "Race", group: "Operate" },
  { href: "/pit-wall", label: "Pit wall", group: "Operate" },
  { href: "/replay", label: "Replay", group: "Operate" },
  { href: "/simulator", label: "Simulator", group: "Model" },
  { href: "/championship", label: "Championship", group: "Model" },
  { href: "/strategy", label: "Strategy", group: "Model" },
  { href: "/telemetry", label: "Telemetry", group: "Analyse" },
  { href: "/circuits", label: "Circuits", group: "Analyse" },
  { href: "/drivers", label: "Drivers", group: "Analyse" },
  { href: "/settings", label: "Settings", group: "System" },
];

const GROUPS = ["Operate", "Model", "Analyse", "System"];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { data: health, error } = useAsync(() => api.health(), [], {
    cacheKey: "health",
  });

  return (
    <div className="flex min-h-screen flex-col bg-void lg:flex-row">
      {/* --- Rail --------------------------------------------------------- */}
      <nav
        aria-label="Primary"
        className={cn(
          "z-30 shrink-0 border-rule bg-panel",
          "border-b lg:sticky lg:top-0 lg:h-screen lg:w-[186px] lg:border-b-0 lg:border-r",
        )}
      >
        <div className="flex h-full flex-col">
          {/* Wordmark */}
          <Link
            href="/"
            className="group flex items-center gap-2.5 border-b border-rule px-3.5 py-3 transition-colors hover:bg-raised"
          >
            <span className="relative flex h-6 w-6 shrink-0 items-center justify-center border border-signal/50">
              <span className="h-2 w-2 bg-signal transition-transform duration-300 group-hover:rotate-45" />
            </span>
            <span className="min-w-0">
              <span className="block font-display text-xs uppercase leading-none tracking-[0.16em] text-ink">
                Race
              </span>
              <span className="block font-display text-xs uppercase leading-none tracking-[0.16em] text-ink-faint">
                Intelligence
              </span>
            </span>
          </Link>

          {/* Links */}
          <div className="flex-1 overflow-x-auto lg:overflow-y-auto">
            <div className="flex gap-0 px-2 py-2 lg:block lg:px-0 lg:py-3">
              {GROUPS.map((group) => {
                const items = NAV.filter((item) => item.group === group);
                return (
                  <div key={group} className="lg:mb-4">
                    <div className="label-micro hidden px-3.5 pb-1.5 lg:block">
                      {group}
                    </div>
                    <div className="flex lg:block">
                      {items.map((item) => {
                        const active =
                          pathname === item.href ||
                          (item.href !== "/" && pathname.startsWith(`${item.href}/`));
                        return (
                          <Link
                            key={item.href}
                            href={item.href}
                            aria-current={active ? "page" : undefined}
                            className={cn(
                              "relative block whitespace-nowrap px-3.5 py-1.5",
                              "font-display text-xs uppercase tracking-[0.1em]",
                              "transition-colors duration-150 ease-instrument",
                              active
                                ? "text-signal"
                                : "text-ink-faint hover:bg-raised hover:text-ink",
                            )}
                          >
                            {active ? (
                              <span className="absolute left-0 top-1/2 hidden h-3.5 w-0.5 -translate-y-1/2 bg-signal lg:block" />
                            ) : null}
                            {item.label}
                          </Link>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Status foot */}
          <div className="hidden border-t border-rule px-3.5 py-2.5 lg:block">
            <div className="flex items-center gap-1.5">
              <StatusDot tone={error ? "alert" : health ? "ok" : "idle"} live={!!health} />
              <span className="label-micro">
                {error ? "API offline" : health ? "API online" : "Connecting"}
              </span>
            </div>
            {health ? (
              <div className="mt-1.5 space-y-0.5 font-mono text-micro text-ink-ghost">
                <div>v{health.version}</div>
                <div>
                  {health.circuits} circuits · {health.drivers} drivers
                </div>
                <div className="uppercase">{health.provider} data</div>
              </div>
            ) : null}
          </div>
        </div>
      </nav>

      {/* --- Content ------------------------------------------------------ */}
      <main className="min-w-0 flex-1">{children}</main>
    </div>
  );
}

/**
 * Page header used by every view.
 *
 * Title, a one-line technical description, and a slot for the controls that
 * belong to this page. Keeping the description present everywhere is a small
 * thing that makes an information-dense tool learnable.
 */
export function PageHeader({
  title,
  description,
  children,
  className,
}: {
  title: string;
  description?: string;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <header
      className={cn(
        "sticky top-0 z-20 border-b border-rule bg-void/95 backdrop-blur-sm",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-2.5">
        <div className="min-w-0">
          <h1 className="font-display text-md uppercase leading-none tracking-[0.13em] text-ink">
            {title}
          </h1>
          {description ? (
            <p className="mt-1 max-w-2xl text-micro leading-tight text-ink-faint">
              {description}
            </p>
          ) : null}
        </div>
        {children ? (
          <div className="flex flex-wrap items-center gap-2">{children}</div>
        ) : null}
      </div>
    </header>
  );
}
