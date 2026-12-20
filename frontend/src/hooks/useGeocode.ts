import { useEffect, useRef, useState } from "react";
import { geocode } from "../api/client";
import type { GeocodeResult } from "../types/api";

const DEBOUNCE_MS = 300;

export interface UseGeocodeState {
  results: GeocodeResult[];
  loading: boolean;
}

export function useGeocode(query: string): UseGeocodeState {
  const [results, setResults] = useState<GeocodeResult[]>([]);
  const [loading, setLoading] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const trimmed = query.trim();
    controllerRef.current?.abort();
    controllerRef.current = null;

    if (trimmed.length < 3) {
      setResults([]);
      setLoading(false);
      return;
    }

    setLoading(true);
    const controller = new AbortController();
    controllerRef.current = controller;

    const timerId = window.setTimeout(async () => {
      try {
        const items = await geocode(trimmed, controller.signal);
        if (!controller.signal.aborted) {
          setResults(items);
          setLoading(false);
        }
      } catch (err: unknown) {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        setResults([]);
        setLoading(false);
      }
    }, DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timerId);
      controller.abort();
    };
  }, [query]);

  return { results, loading };
}
