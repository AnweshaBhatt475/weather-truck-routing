import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, analyzeTrip } from "../api/client";
import type { AnalyzeRequest, AnalyzeResponse } from "../types/api";

export interface UseAnalyzeState {
  data: AnalyzeResponse | null;
  loading: boolean;
  error: ApiError | null;
  run: (body: AnalyzeRequest) => Promise<void>;
  reset: () => void;
}

export function useAnalyze(): UseAnalyzeState {
  const [data, setData] = useState<AnalyzeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      controllerRef.current?.abort();
    };
  }, []);

  const run = useCallback(async (body: AnalyzeRequest): Promise<void> => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const response = await analyzeTrip(body, controller.signal);
      if (controller.signal.aborted || controllerRef.current !== controller) {
        return;
      }
      setData(response);
      setLoading(false);
    } catch (err: unknown) {
      if (controller.signal.aborted || controllerRef.current !== controller) {
        return;
      }
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setError(
        err instanceof ApiError
          ? err
          : new ApiError("Unexpected error occurred.", 0, { retryable: true }),
      );
      setLoading(false);
    }
  }, []);

  const reset = useCallback((): void => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setData(null);
    setError(null);
    setLoading(false);
  }, []);

  return { data, loading, error, run, reset };
}
