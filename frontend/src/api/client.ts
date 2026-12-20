import type {
  AnalyzeRequest,
  AnalyzeResponse,
  ApiErrorBody,
  GeocodeResult,
  HeatmapRequest,
  HeatmapResponse,
} from "../types/api";

const REQUEST_TIMEOUT_MS = 60_000;

export class ApiError extends Error {
  status: number;
  details?: Record<string, string[]>;
  retryable: boolean;

  constructor(
    message: string,
    status: number,
    options?: { details?: Record<string, string[]>; retryable?: boolean },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = options?.details;
    this.retryable = options?.retryable ?? false;
  }
}

function getBaseUrl(): string {
  const raw = import.meta.env.VITE_API_URL ?? "";
  return raw.replace(/\/+$/, "");
}

function extractFirstDetail(details?: Record<string, string[]>): string | undefined {
  if (!details) {
    return undefined;
  }
  for (const value of Object.values(details)) {
    if (Array.isArray(value) && typeof value[0] === "string" && value[0].length > 0) {
      return value[0];
    }
  }
  return undefined;
}

function isErrorBody(value: unknown): value is ApiErrorBody {
  return (
    typeof value === "object" &&
    value !== null &&
    "error" in value &&
    typeof (value as { error: unknown }).error === "string"
  );
}

async function request<T>(
  path: string,
  init: RequestInit,
  signal?: AbortSignal,
): Promise<T> {
  const controller = new AbortController();
  let timedOut = false;

  const timeoutId = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, REQUEST_TIMEOUT_MS);

  const onExternalAbort = (): void => {
    controller.abort(signal?.reason);
  };

  if (signal) {
    if (signal.aborted) {
      window.clearTimeout(timeoutId);
      controller.abort(signal.reason);
    } else {
      signal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  let response: Response;
  try {
    response = await fetch(`${getBaseUrl()}${path}`, {
      ...init,
      signal: controller.signal,
    });
  } catch (err: unknown) {
    if (signal?.aborted) {
      throw err;
    }
    if (timedOut) {
      throw new ApiError("Request timed out. Please try again.", 0, {
        retryable: true,
      });
    }
    throw new ApiError(
      "Cannot reach the server. Check your connection and try again.",
      0,
      { retryable: true },
    );
  } finally {
    window.clearTimeout(timeoutId);
    signal?.removeEventListener("abort", onExternalAbort);
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const body = isErrorBody(payload) ? payload : undefined;
    const firstDetail =
      response.status === 400 ? extractFirstDetail(body?.details) : undefined;
    const message =
      firstDetail ?? body?.error ?? `Request failed (${response.status})`;
    const retryable = Boolean(body?.retryable ?? response.status >= 500);

    throw new ApiError(message, response.status, {
      details: body?.details,
      retryable,
    });
  }

  if (payload === null) {
    throw new ApiError("Invalid response from server.", response.status);
  }

  return payload as T;
}

export async function geocode(
  q: string,
  signal?: AbortSignal,
): Promise<GeocodeResult[]> {
  const data = await request<{ results: GeocodeResult[] }>(
    `/api/geocode/?q=${encodeURIComponent(q)}`,
    { method: "GET" },
    signal,
  );
  return data.results;
}

export function analyzeTrip(
  body: AnalyzeRequest,
  signal?: AbortSignal,
): Promise<AnalyzeResponse> {
  return request<AnalyzeResponse>(
    "/api/analyze/",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
    signal,
  );
}

export function fetchHeatmap(
  body: HeatmapRequest,
  signal?: AbortSignal,
): Promise<HeatmapResponse> {
  return request<HeatmapResponse>(
    "/api/heatmap/",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
    signal,
  );
}
