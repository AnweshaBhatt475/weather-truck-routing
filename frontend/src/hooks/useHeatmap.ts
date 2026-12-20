import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, fetchHeatmap } from "../api/client";
import type { AnalyzeRequest, HeatmapResponse, RouteDto } from "../types/api";

export interface UseHeatmapState {
  data: HeatmapResponse | null;
  loading: boolean;
  error: ApiError | null;
  reload: () => void;
}

export function useHeatmap(
  routes: RouteDto[],
  request: AnalyzeRequest | null,
): UseHeatmapState {
  const [data, setData] = useState<HeatmapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadCount, setReloadCount] = useState(0);

  const controllerRef = useRef<AbortController | null>(null);

  const geometriesKey = useMemo(
    () => routes.map((route) => route.geometry).join("|"),
    [routes],
  );

  const requestKey = useMemo(() => {
    if (routes.length === 0 || !request) {
      return null;
    }
    return `${geometriesKey}::${request.load_lbs}::${request.departure_time}`;
  }, [routes.length, geometriesKey, request]);

  const reload = useCallback((): void => {
    setReloadCount((prev) => prev + 1);
  }, []);

  useEffect(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;

    if (!requestKey || !request || routes.length === 0) {
      setData(null);
      setError(null);
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;
    setLoading(true);
    setError(null);

    const geometries = geometriesKey.split("|");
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
        setData(response);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted || controllerRef.current !== controller) {
          return;
        }
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setError(
          err instanceof ApiError
            ? err
            : new ApiError("Failed to load weather heatmap.", 0, {
                retryable: true,
              }),
        );
        setLoading(false);
      });

    return () => {
      controller.abort();
    };
    // Depend on requestKey so route selection or object identity changes do not refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey, reloadCount]);

  return { data, loading, error, reload };
}
