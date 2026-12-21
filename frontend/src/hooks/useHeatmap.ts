import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, fetchHeatmap } from "../api/client";
import type { AnalyzeRequest, HeatmapResponse, RouteDto } from "../types/api";

export interface UseHeatmapState {
  data: HeatmapResponse | null;
  loading: boolean;
  error: ApiError | null;
  reload: () => void;
}

interface HeatmapFetchState {
  key: string;
  data: HeatmapResponse | null;
  error: ApiError | null;
}

export function useHeatmap(
  routes: RouteDto[],
  request: AnalyzeRequest | null,
): UseHeatmapState {
  const [fetchState, setFetchState] = useState<HeatmapFetchState | null>(null);
  const [reloadCount, setReloadCount] = useState(0);

  const controllerRef = useRef<AbortController | null>(null);

  const geometriesKey = useMemo(
    () => JSON.stringify(routes.map((route) => route.geometry)),
    [routes],
  );

  const requestKey = useMemo(() => {
    if (routes.length === 0 || !request) {
      return null;
    }
    return `${geometriesKey}::${request.load_lbs}::${request.departure_time}`;
  }, [routes.length, geometriesKey, request]);

  const effectiveKey = requestKey ? `${requestKey}#${reloadCount}` : null;

  const reload = useCallback((): void => {
    setReloadCount((prev) => prev + 1);
  }, []);

  useEffect(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;

    if (!effectiveKey || !request || routes.length === 0) {
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;

    const geometries = JSON.parse(geometriesKey) as string[];
    const loadLbs = request.load_lbs;
    const departureTime = request.departure_time;

    void fetchHeatmap(
      {
        geometries,
        load_lbs: loadLbs,
        start_time: departureTime,
      },
      controller.signal,
    )
      .then((response) => {
        if (controller.signal.aborted || controllerRef.current !== controller) {
          return;
        }
        setFetchState({ key: effectiveKey, data: response, error: null });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted || controllerRef.current !== controller) {
          return;
        }
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setFetchState({
          key: effectiveKey,
          data: null,
          error:
            err instanceof ApiError
              ? err
              : new ApiError("Failed to load weather heatmap.", 0, {
                  retryable: true,
                }),
        });
      });

    return () => {
      controller.abort();
    };
    // Depend on effectiveKey so route selection or object identity changes do not refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [effectiveKey]);

  if (!effectiveKey) {
    return { data: null, loading: false, error: null, reload };
  }

  const isCurrent = fetchState?.key === effectiveKey;
  return {
    data: isCurrent ? fetchState.data : null,
    loading: !isCurrent,
    error: isCurrent ? fetchState.error : null,
    reload,
  };
}
