"use client";

/**
 * Data-fetching hooks.
 *
 * A small purpose-built fetch hook rather than a data library: the platform's
 * requests are either cheap and cacheable (circuits, drivers -- which never
 * change at runtime) or expensive and explicitly triggered (simulations). That
 * does not need a cache invalidation story, it needs a module-level cache and
 * an abort on unmount.
 */

import * as React from "react";
import { RaceIntelligenceError } from "@/lib/api";

/**
 * Process-lifetime cache for immutable resources.
 *
 * Circuit geometry and the driver list are computed from fixed definitions on
 * the server and cannot change while the page is open, so re-fetching them on
 * every navigation is pure waste. Promises are cached, not just results, so
 * two components mounting simultaneously share one request.
 */
const cache = new Map<string, Promise<unknown>>();

export function cachedFetch<T>(key: string, loader: () => Promise<T>): Promise<T> {
  const existing = cache.get(key);
  if (existing) return existing as Promise<T>;
  const promise = loader().catch((error) => {
    // A failed request must not poison the cache, or a transient backend
    // restart would leave the page permanently broken.
    cache.delete(key);
    throw error;
  });
  cache.set(key, promise);
  return promise;
}

export function clearCache(prefix?: string) {
  if (!prefix) {
    cache.clear();
    return;
  }
  for (const key of Array.from(cache.keys())) {
    if (key.startsWith(prefix)) cache.delete(key);
  }
}

export interface AsyncState<T> {
  data: T | null;
  error: RaceIntelligenceError | null;
  loading: boolean;
  reload: () => void;
}

export function useAsync<T>(
  loader: () => Promise<T>,
  deps: React.DependencyList,
  { cacheKey, enabled = true }: { cacheKey?: string; enabled?: boolean } = {},
): AsyncState<T> {
  const [data, setData] = React.useState<T | null>(null);
  const [error, setError] = React.useState<RaceIntelligenceError | null>(null);
  const [loading, setLoading] = React.useState(enabled);
  const [nonce, setNonce] = React.useState(0);

  React.useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);

    const run = cacheKey && nonce === 0 ? cachedFetch(cacheKey, loader) : loader();

    run
      .then((result) => {
        if (!cancelled) {
          setData(result);
          setLoading(false);
        }
      })
      .catch((cause) => {
        if (cancelled) return;
        setError(
          cause instanceof RaceIntelligenceError
            ? cause
            : new RaceIntelligenceError(String(cause), "UNKNOWN", 0),
        );
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce, enabled]);

  const reload = React.useCallback(() => {
    if (cacheKey) clearCache(cacheKey);
    setNonce((value) => value + 1);
  }, [cacheKey]);

  return { data, error, loading, reload };
}

/** Debounce a rapidly-changing value -- used for slider-driven refetches. */
export function useDebounced<T>(value: T, delayMs = 220): T {
  const [debounced, setDebounced] = React.useState(value);
  React.useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

/**
 * Register a keyboard shortcut.
 *
 * Ignores keystrokes aimed at form controls so typing "p" in a text field does
 * not toggle playback.
 */
export function useHotkey(
  key: string,
  handler: (event: KeyboardEvent) => void,
  deps: React.DependencyList = [],
) {
  React.useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.key.toLowerCase() === key.toLowerCase()) handler(event);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}
