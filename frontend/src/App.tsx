import { useCallback, useDeferredValue, useMemo, useState } from "react";
import { ErrorBanner } from "./components/ErrorBanner/ErrorBanner";
import { RouteMap } from "./components/Map/RouteMap";
import { RouteList } from "./components/RouteList/RouteList";
import { TimeSlider } from "./components/TimeSlider/TimeSlider";
import { TripForm } from "./components/TripForm/TripForm";
import { useAnalyze } from "./hooks/useAnalyze";
import { useHeatmap } from "./hooks/useHeatmap";
import type { AnalyzeRequest, AnalyzeResponse, RouteDto } from "./types/api";
import "./App.css";

const EMPTY_ROUTES: RouteDto[] = [];
const HEATMAP_HOURS = 48;

function App() {
  const { data, loading, error, run, reset } = useAnalyze();
  const [userSelection, setUserSelection] = useState<{
    forData: AnalyzeResponse;
    routeId: string;
  } | null>(null);
  const [lastRequest, setLastRequest] = useState<AnalyzeRequest | null>(null);
  const [heatmapHour, setHeatmapHour] = useState(0);
  const [showHeatmap, setShowHeatmap] = useState(true);
  const deferredHeatmapHour = useDeferredValue(heatmapHour);

  const selectedRouteId =
    data === null
      ? null
      : userSelection && userSelection.forData === data
        ? userSelection.routeId
        : data.recommended_route_id;

  const handleSelectRoute = useCallback(
    (routeId: string): void => {
      if (data) {
        setUserSelection({ forData: data, routeId });
      }
    },
    [data],
  );

  const routes = data?.routes ?? EMPTY_ROUTES;
  const {
    data: heatmapData,
    loading: heatmapLoading,
    error: heatmapError,
    reload: reloadHeatmap,
  } = useHeatmap(routes, lastRequest);

  const unavailableFromHour = useMemo<number | null>(() => {
    if (!heatmapData || heatmapData.features.length === 0) {
      return null;
    }
    const unavailable = heatmapData.meta.unavailable_value;
    for (let h = 0; h < HEATMAP_HOURS; h += 1) {
      const key = `h${h}`;
      const allUnavailable = heatmapData.features.every(
        (feature) => feature.properties[key] === unavailable,
      );
      if (allUnavailable) {
        return h;
      }
    }
    return null;
  }, [heatmapData]);

  const handleSubmit = (req: AnalyzeRequest): void => {
    setLastRequest(req);
    setHeatmapHour(0);
    void run(req);
  };

  const handleRetry = (): void => {
    if (lastRequest) {
      setHeatmapHour(0);
      void run(lastRequest);
    }
  };

  return (
    <div className="app-layout">
      <aside className="app-sidebar">
        <h1 className="app-title">Weather-Aware Truck Routing</h1>

        <TripForm loading={loading} onSubmit={handleSubmit} />

        {error && (
          <ErrorBanner
            message={error.message}
            onRetry={error.retryable && lastRequest ? handleRetry : undefined}
            onDismiss={reset}
          />
        )}

        {loading && (
          <div className="skeleton-list" aria-busy="true" aria-label="Loading routes">
            <div className="skeleton-block" />
            <div className="skeleton-block" />
            <div className="skeleton-block" />
          </div>
        )}

        {!loading && data && (
          <div className="results-section">
            {data.warnings.length > 0 && (
              <ul className="warnings-list">
                {data.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            )}

            <div className="explanation-box">{data.explanation}</div>

            <RouteList
              routes={routes}
              selectedRouteId={selectedRouteId}
              recommendedRouteId={data.recommended_route_id}
              onSelect={handleSelectRoute}
            />
          </div>
        )}
      </aside>

      <main className="app-map-pane">
        <div className="map-wrapper">
          <RouteMap
            routes={routes}
            selectedRouteId={selectedRouteId}
            recommendedRouteId={data?.recommended_route_id ?? null}
            onSelectRoute={handleSelectRoute}
            heatmap={heatmapData}
            heatmapHour={deferredHeatmapHour}
            showHeatmap={showHeatmap}
          />
          {routes.length > 0 && (
            <div className="time-slider-overlay">
              <TimeSlider
                hour={heatmapHour}
                onChange={setHeatmapHour}
                startHourUtc={heatmapData?.meta.start_hour_utc ?? null}
                visible={showHeatmap}
                onToggleVisible={setShowHeatmap}
                loading={heatmapLoading}
                error={heatmapError?.message ?? null}
                onRetry={reloadHeatmap}
                unavailableFromHour={unavailableFromHour}
              />
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

export default App;
