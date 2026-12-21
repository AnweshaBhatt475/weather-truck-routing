import { useEffect, useRef, useState } from "react";
import { geocode } from "../api/client";
import type { GeocodeResult } from "../types/api";

const DEBOUNCE_MS = 300;
const EMPTY_RESULTS: GeocodeResult[] = [];

export interface UseGeocodeState {
  results: GeocodeResult[];
  loading: boolean;
}

export function useGeocode(query: string): UseGeocodeState {
  const [resolved, setResolved] = useState<{
    query: string;
    results: GeocodeResult[];
  } | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const trimmed = query.trim();

  useEffect(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;

    if (trimmed.length < 3) {
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;

    const timerId = window.setTimeout(async () => {
      try {
        const items = await geocode(trimmed, controller.signal);
        if (!controller.signal.aborted) {
          setResolved({ query: trimmed, results: items });
        }
      } catch (err: unknown) {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        setResolved({ query: trimmed, results: EMPTY_RESULTS });
      }
    }, DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timerId);
      controller.abort();
    };
  }, [trimmed]);

  if (trimmed.length < 3) {
    return { results: EMPTY_RESULTS, loading: false };
  }

  const isResolved = resolved?.query === trimmed;
  return {
    results: isResolved ? resolved.results : EMPTY_RESULTS,
    loading: !isResolved,
  };
}
